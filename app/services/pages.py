import os
import tempfile
import uuid
from pathlib import Path

from app.database import get_connection, vector_literal
from app.embedding import generate_image_embedding

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class EmbeddingServiceError(RuntimeError):
    pass


def _storage_root() -> Path:
    configured = os.getenv("STORAGE_DIR")
    if configured:
        path = Path(configured)
        return path if path.is_absolute() else PROJECT_ROOT / path
    return PROJECT_ROOT / "storage"


def index_page(book_id: int, page_number: int, image_bytes: bytes) -> dict[str, int | str]:
    book_directory = _storage_root() / str(book_id)
    book_directory.mkdir(parents=True, exist_ok=True)
    image_path = book_directory / f"{page_number}-{uuid.uuid4().hex}.jpg"
    image_path.write_bytes(image_bytes)

    try:
        try:
            embedding = generate_image_embedding(str(image_path))
        except Exception as exc:
            raise EmbeddingServiceError("Gemini failed to generate an embedding") from exc
        vector = vector_literal(embedding)
        with get_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO book_page_embeddings
                        (book_id, page_number, image_path, embedding)
                    VALUES (%s, %s, %s, %s::vector)
                    ON CONFLICT (book_id, page_number)
                    DO UPDATE SET
                        image_path = EXCLUDED.image_path,
                        embedding = EXCLUDED.embedding,
                        updated_at = NOW()
                    RETURNING id
                    """,
                    (book_id, page_number, str(image_path), vector),
                )
                row = cursor.fetchone()
        if row is None:
            raise RuntimeError("Database did not return the indexed page id")
        return {
            "id": row[0],
            "book_id": book_id,
            "page_number": page_number,
            "image_path": str(image_path),
        }
    except Exception:
        image_path.unlink(missing_ok=True)
        raise


def search_pages(image_bytes: bytes, top_k: int) -> list[dict[str, int | float | str]]:
    with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as image_file:
        temporary_path = Path(image_file.name)
        image_file.write(image_bytes)

    try:
        try:
            embedding = generate_image_embedding(str(temporary_path))
        except Exception as exc:
            raise EmbeddingServiceError("Gemini failed to generate an embedding") from exc
    finally:
        temporary_path.unlink(missing_ok=True)

    vector = vector_literal(embedding)
    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    book_id,
                    page_number,
                    image_path,
                    embedding <=> %s::vector AS distance
                FROM book_page_embeddings
                ORDER BY embedding <=> %s::vector ASC
                LIMIT %s
                """,
                (vector, vector, top_k),
            )
            rows = cursor.fetchall()

    return [
        {
            "book_id": row[0],
            "page_number": row[1],
            "image_path": row[2],
            "distance": float(row[3]),
            "similarity_score": 1.0 - float(row[3]),
        }
        for row in rows
    ]
