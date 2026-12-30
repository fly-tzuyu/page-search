import hashlib
import json
import os
import re
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from dotenv import load_dotenv

from app.database import get_connection, vector_literal
from app.embedding import generate_image_embedding

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PAGE_FILENAME = re.compile(r"^PAGE-(\d+)\.jpg$", re.IGNORECASE)
UPSERT_SQL = """
    INSERT INTO book_page_embeddings
        (byme_code, page_number, image_path, embedding)
    VALUES (%s, %s, %s, %s::vector)
    ON CONFLICT (byme_code, page_number)
    DO UPDATE SET
        image_path = EXCLUDED.image_path,
        embedding = EXCLUDED.embedding,
        updated_at = NOW()
    RETURNING id
"""

load_dotenv(PROJECT_ROOT / ".env")


@dataclass(frozen=True)
class PageFile:
    folder_name: str
    page_number: int
    source_path: Path


@dataclass(frozen=True)
class BookConfig:
    byme_code: str
    book_name: str


@dataclass
class BatchSummary:
    total_pages: int = 0
    indexed: int = 0
    skipped: int = 0
    failed: int = 0

    @property
    def succeeded(self) -> int:
        return self.indexed + self.skipped


def load_book_config(raw_mapping: str | None = None) -> dict[str, BookConfig]:
    configured = raw_mapping if raw_mapping is not None else os.getenv("BOOK_CONFIG")
    if not configured:
        raise ValueError(
            "BOOK_CONFIG is required; set it to a JSON object mapping folder "
            "names to byme_code and book_name metadata."
        )
    try:
        mapping = json.loads(configured)
    except json.JSONDecodeError as exc:
        raise ValueError("BOOK_CONFIG must contain valid JSON") from exc

    if not isinstance(mapping, dict):
        raise ValueError("BOOK_CONFIG must be a JSON object")
    result: dict[str, BookConfig] = {}
    for folder_name, metadata in mapping.items():
        if not isinstance(folder_name, str) or not folder_name:
            raise ValueError("BOOK_CONFIG keys must be non-empty folder names")
        if not isinstance(metadata, dict):
            raise ValueError("BOOK_CONFIG entries must contain byme_code and book_name")
        code, name = metadata.get("byme_code"), metadata.get("book_name")
        if not isinstance(code, str) or not code.strip() or not isinstance(name, str) or not name.strip():
            raise ValueError("BOOK_CONFIG entries require non-empty byme_code and book_name")
        result[folder_name] = BookConfig(code.strip(), name.strip())
    if len({book.byme_code for book in result.values()}) != len(result):
        raise ValueError("BOOK_CONFIG byme_code values must be unique")
    return result


def discover_pages(books_root: Path) -> list[PageFile]:
    if not books_root.is_dir():
        raise FileNotFoundError(f"Books directory not found: {books_root}")

    pages: list[PageFile] = []
    for book_directory in sorted(
        (item for item in books_root.iterdir() if item.is_dir()),
        key=lambda item: item.name.casefold(),
    ):
        book_pages: list[PageFile] = []
        for image_path in book_directory.iterdir():
            if not image_path.is_file():
                continue
            match = PAGE_FILENAME.fullmatch(image_path.name)
            if match:
                book_pages.append(
                    PageFile(
                        folder_name=book_directory.name,
                        page_number=int(match.group(1)),
                        source_path=image_path,
                    )
                )
        pages.extend(
            sorted(
                book_pages,
                key=lambda page: (page.page_number, page.source_path.name.casefold()),
            )
        )
    return pages


def _validate_book_config(pages: list[PageFile], book_config: dict[str, BookConfig]) -> None:
    folder_names = sorted({page.folder_name for page in pages})
    missing = [name for name in folder_names if name not in book_config]
    if missing:
        raise ValueError(
            "BOOK_CONFIG has no metadata for folder(s): " + ", ".join(missing)
        )



def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _path_is_within(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
    except ValueError:
        return False
    return True


def _existing_image_path(byme_code: str, page_number: int) -> str | None:
    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT image_path
                FROM book_page_embeddings
                WHERE byme_code = %s AND page_number = %s
                """,
                (byme_code, page_number),
            )
            row = cursor.fetchone()
    return str(row[0]) if row else None


def _stored_image_matches(
    stored_path: str | None, storage_root: Path, source_digest: str
) -> bool:
    if not stored_path:
        return False
    path = Path(stored_path)
    if not path.is_file() or not _path_is_within(path, storage_root):
        return False
    digest = hashlib.sha256()
    with path.open("rb") as image_file:
        for chunk in iter(lambda: image_file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest() == source_digest


def _write_storage_image(
    image_path: Path, image_bytes: bytes, source_digest: str
) -> bool:
    if image_path.is_file() and _stored_image_matches(
        str(image_path), image_path.parent.parent, source_digest
    ):
        return False

    image_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = image_path.with_name(
        f".{image_path.name}.{uuid.uuid4().hex}.tmp"
    )
    try:
        temporary_path.write_bytes(image_bytes)
        temporary_path.replace(image_path)
    finally:
        temporary_path.unlink(missing_ok=True)
    return True


def _index_page(
    page: PageFile,
    book: BookConfig,
    storage_root: Path,
) -> str:
    image_bytes = page.source_path.read_bytes()
    source_digest = _sha256(image_bytes)
    current_path = _existing_image_path(book.byme_code, page.page_number)
    if _stored_image_matches(current_path, storage_root, source_digest):
        return "skipped"

    stored_path = (
        storage_root
        / book.byme_code
        / f"{page.source_path.stem}-{source_digest}.jpg"
    )
    created_image = _write_storage_image(stored_path, image_bytes, source_digest)
    try:
        embedding = generate_image_embedding(str(stored_path))
        vector = vector_literal(embedding)
        with get_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """INSERT INTO books (byme_code, book_name) VALUES (%s, %s)
                    ON CONFLICT (byme_code) DO UPDATE SET book_name = EXCLUDED.book_name""",
                    (book.byme_code, book.book_name),
                )
                cursor.execute(
                    UPSERT_SQL,
                    (book.byme_code, page.page_number, str(stored_path), vector),
                )
    except Exception:
        if created_image:
            stored_path.unlink(missing_ok=True)
        raise
    return "indexed"


def run_bulk_index(
    books_root: Path,
    storage_root: Path,
    book_config: dict[str, BookConfig],
    output: Callable[[str], None] = print,
) -> BatchSummary:
    pages = discover_pages(books_root)
    _validate_book_config(pages, book_config)
    summary = BatchSummary(total_pages=len(pages))

    for position, page in enumerate(pages, start=1):
        try:
            status = _index_page(
                page,
                book_config[page.folder_name],
                storage_root,
            )
            setattr(summary, status, getattr(summary, status) + 1)
            output(
                f"[{position}/{summary.total_pages}] "
                f"{page.folder_name}/{page.source_path.name}: {status}"
            )
        except Exception as exc:
            summary.failed += 1
            output(
                f"[{position}/{summary.total_pages}] "
                f"{page.folder_name}/{page.source_path.name}: "
                f"FAILED ({type(exc).__name__}: {exc})"
            )

    output(
        "Summary: "
        f"total={summary.total_pages} "
        f"indexed={summary.indexed} "
        f"skipped={summary.skipped} "
        f"failed={summary.failed} "
        f"succeeded={summary.succeeded}"
    )
    return summary


def _configured_path(variable: str, default: Path) -> Path:
    configured = os.getenv(variable)
    if not configured:
        return default
    path = Path(configured)
    return path if path.is_absolute() else PROJECT_ROOT / path


def main() -> int:
    try:
        book_config = load_book_config()
        books_root = _configured_path("BOOKS_DIR", PROJECT_ROOT / "books")
        storage_root = _configured_path("STORAGE_DIR", PROJECT_ROOT / "storage")
        summary = run_bulk_index(books_root, storage_root, book_config)
    except (FileNotFoundError, ValueError) as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2
    return 1 if summary.failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
