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
        (book_id, page_number, image_path, embedding)
    VALUES (%s, %s, %s, %s::vector)
    ON CONFLICT (book_id, page_number)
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


@dataclass
class BatchSummary:
    total_pages: int = 0
    indexed: int = 0
    skipped: int = 0
    failed: int = 0

    @property
    def succeeded(self) -> int:
        return self.indexed + self.skipped


def load_book_id_map(raw_mapping: str | None = None) -> dict[str, int]:
    configured = raw_mapping if raw_mapping is not None else os.getenv("BOOK_ID_MAP")
    if not configured:
        raise ValueError(
            "BOOK_ID_MAP is required; set it to a JSON object mapping folder "
            "names to existing book_id values."
        )
    try:
        mapping = json.loads(configured)
    except json.JSONDecodeError as exc:
        raise ValueError("BOOK_ID_MAP must contain valid JSON") from exc

    if not isinstance(mapping, dict):
        raise ValueError("BOOK_ID_MAP must be a JSON object")
    for folder_name, book_id in mapping.items():
        if not isinstance(folder_name, str) or not folder_name:
            raise ValueError("BOOK_ID_MAP keys must be non-empty folder names")
        if type(book_id) is not int or book_id <= 0:
            raise ValueError("BOOK_ID_MAP values must be positive integer book IDs")
    return mapping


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


def _validate_book_ids(pages: list[PageFile], book_id_map: dict[str, int]) -> None:
    folder_names = sorted({page.folder_name for page in pages})
    missing = [name for name in folder_names if name not in book_id_map]
    if missing:
        raise ValueError(
            "BOOK_ID_MAP has no book_id for folder(s): " + ", ".join(missing)
        )

    id_to_folder: dict[int, str] = {}
    for folder_name in folder_names:
        book_id = book_id_map[folder_name]
        previous_folder = id_to_folder.get(book_id)
        if previous_folder is not None:
            raise ValueError(
                f"Folders {previous_folder!r} and {folder_name!r} both map "
                f"to book_id {book_id}; assign distinct IDs to avoid collisions."
            )
        id_to_folder[book_id] = folder_name


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _path_is_within(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
    except ValueError:
        return False
    return True


def _existing_image_path(book_id: int, page_number: int) -> str | None:
    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT image_path
                FROM book_page_embeddings
                WHERE book_id = %s AND page_number = %s
                """,
                (book_id, page_number),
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
    book_id: int,
    storage_root: Path,
) -> str:
    image_bytes = page.source_path.read_bytes()
    source_digest = _sha256(image_bytes)
    current_path = _existing_image_path(book_id, page.page_number)
    if _stored_image_matches(current_path, storage_root, source_digest):
        return "skipped"

    stored_path = (
        storage_root
        / str(book_id)
        / f"{page.source_path.stem}-{source_digest}.jpg"
    )
    created_image = _write_storage_image(stored_path, image_bytes, source_digest)
    try:
        embedding = generate_image_embedding(str(stored_path))
        vector = vector_literal(embedding)
        with get_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    UPSERT_SQL,
                    (book_id, page.page_number, str(stored_path), vector),
                )
                if cursor.fetchone() is None:
                    raise RuntimeError("Database did not return the indexed page id")
    except Exception:
        if created_image:
            stored_path.unlink(missing_ok=True)
        raise
    return "indexed"


def run_bulk_index(
    books_root: Path,
    storage_root: Path,
    book_id_map: dict[str, int],
    output: Callable[[str], None] = print,
) -> BatchSummary:
    pages = discover_pages(books_root)
    _validate_book_ids(pages, book_id_map)
    summary = BatchSummary(total_pages=len(pages))

    for position, page in enumerate(pages, start=1):
        try:
            status = _index_page(
                page,
                book_id_map[page.folder_name],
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
        book_id_map = load_book_id_map()
        books_root = _configured_path("BOOKS_DIR", PROJECT_ROOT / "books")
        storage_root = _configured_path("STORAGE_DIR", PROJECT_ROOT / "storage")
        summary = run_bulk_index(books_root, storage_root, book_id_map)
    except (FileNotFoundError, ValueError) as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2
    return 1 if summary.failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
