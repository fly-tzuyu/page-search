import os
import re
import tempfile
import uuid
from pathlib import Path

from app.database import get_connection, vector_literal
from app.embedding import generate_image_embedding

PROJECT_ROOT = Path(__file__).resolve().parents[2]
PAGE_FILE_NAME = re.compile(r"^PAGE-(\d+)\.jpe?g$", re.IGNORECASE)


class EmbeddingServiceError(RuntimeError):
    pass


def _storage_root() -> Path:
    configured = os.getenv("STORAGE_DIR")
    if configured:
        path = Path(configured)
        return path if path.is_absolute() else PROJECT_ROOT / path
    return PROJECT_ROOT / "storage"


def index_page(byme_code: str, book_name: str, page_number: int, image_bytes: bytes) -> dict[str, int | str]:
    book_directory = _storage_root() / byme_code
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
                    INSERT INTO books (byme_code, book_name)
                    VALUES (%s, %s)
                    ON CONFLICT (byme_code) DO UPDATE SET book_name = EXCLUDED.book_name
                    """,
                    (byme_code, book_name),
                )
                cursor.execute(
                    """
                    INSERT INTO book_page_embeddings
                        (byme_code, page_number, image_path, embedding)
                    VALUES (%s, %s, %s, %s::vector)
                    ON CONFLICT (byme_code, page_number)
                    DO UPDATE SET
                        image_path = EXCLUDED.image_path,
                        embedding = EXCLUDED.embedding,
                        updated_at = NOW()
                    RETURNING id
                    """,
                    (byme_code, page_number, str(image_path), vector),
                )
                row = cursor.fetchone()
        if row is None:
            raise RuntimeError("Database did not return the indexed page id")
        return {
            "id": row[0],
            "byme_code": byme_code,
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
                    e.byme_code,
                    b.book_name,
                    e.page_number,
                    e.image_path,
                    e.embedding <=> %s::vector AS distance
                FROM book_page_embeddings e
                JOIN books b ON b.byme_code = e.byme_code
                ORDER BY e.embedding <=> %s::vector ASC
                LIMIT %s
                """,
                (vector, vector, top_k),
            )
            rows = cursor.fetchall()

    return [
        {
            "byme_code": row[0],
            "book_name": row[1],
            "page_number": row[2],
            "image_path": row[3],
            "distance": float(row[4]),
            "similarity_score": 1.0 - float(row[4]),
        }
        for row in rows
    ]


def get_dashboard_stats() -> dict[str, int]:
    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) FROM books")
            book_count = cursor.fetchone()[0]
            cursor.execute("SELECT COUNT(*) FROM book_page_embeddings")
            page_count = cursor.fetchone()[0]
    return {"total_books": int(book_count), "total_pages": int(page_count)}
