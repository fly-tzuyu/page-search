import hashlib
from pathlib import Path

import pytest

from app.database import EMBEDDING_DIMENSION
from scripts import bulk_index

BOOK = bulk_index.BookConfig("B-NAURA", "Naura")


class FakeDatabase:
    def __init__(self):
        self.rows = {}
        self.upserts = []


class FakeCursor:
    def __init__(self, state):
        self.state = state
        self.result = None

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, query, parameters):
        if query.lstrip().startswith("INSERT INTO books"):
            return
        if query.lstrip().startswith("SELECT image_path"):
            self.result = self.state.rows.get((parameters[0], parameters[1]))
        elif query.lstrip().startswith("INSERT INTO book_page_embeddings"):
            key = (parameters[0], parameters[1])
            self.state.rows[key] = (parameters[2], parameters[3])
            self.state.upserts.append(key)
            self.result = (len(self.state.upserts),)
        else:
            raise AssertionError(f"Unexpected SQL statement: {query}")

    def fetchone(self):
        return self.result


class FakeConnection:
    def __init__(self, state):
        self.state = state

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def cursor(self):
        return FakeCursor(self.state)


def _make_book(root: Path, name: str, files: dict[str, bytes]) -> None:
    book_directory = root / name
    book_directory.mkdir(parents=True)
    for file_name, contents in files.items():
        (book_directory / file_name).write_bytes(contents)


def _mock_database(monkeypatch, state):
    monkeypatch.setattr(
        bulk_index,
        "get_connection",
        lambda: FakeConnection(state),
    )


def test_discovery_ignores_covers_and_sorts_by_numeric_page(tmp_path):
    books_root = tmp_path / "books"
    books_root.mkdir()
    _make_book(
        books_root,
        "naura",
        {
            "PAGE-10.jpg": b"10",
            "PAGE-02.jpg": b"2",
            "COVER.jpg": b"cover",
            "BACK COVER.jpg": b"back",
            "not-a-page.jpg": b"other",
        },
    )

    pages = bulk_index.discover_pages(books_root)

    assert [(page.page_number, page.source_path.name) for page in pages] == [
        (2, "PAGE-02.jpg"),
        (10, "PAGE-10.jpg"),
    ]


def test_batch_indexes_then_skips_unchanged_source(monkeypatch, tmp_path):
    books_root = tmp_path / "books"
    books_root.mkdir()
    _make_book(
        books_root,
        "naura",
        {
            "PAGE-10.jpg": b"ten",
            "PAGE-02.jpg": b"two",
            "COVER.jpg": b"cover",
        },
    )
    storage_root = tmp_path / "storage"
    state = FakeDatabase()
    _mock_database(monkeypatch, state)
    embedded_paths = []
    monkeypatch.setattr(
        bulk_index,
        "generate_image_embedding",
        lambda path: embedded_paths.append(path)
        or [0.2] * EMBEDDING_DIMENSION,
    )
    progress = []

    first = bulk_index.run_bulk_index(
        books_root, storage_root, {"naura": BOOK}, progress.append
    )

    assert (first.total_pages, first.indexed, first.skipped, first.failed) == (
        2,
        2,
        0,
        0,
    )
    assert [Path(path).name.split("-")[0] for path in embedded_paths] == [
        "PAGE",
        "PAGE",
    ]
    assert [key for key in state.upserts] == [("B-NAURA", 2), ("B-NAURA", 10)]
    assert all(Path(path).is_file() for path in embedded_paths)
    assert "PAGE-02.jpg: indexed" in progress[0]
    assert progress[-1].startswith("Summary:")

    def unexpected_embedding(_path):
        raise AssertionError("Unchanged page should not be embedded again")

    monkeypatch.setattr(
        bulk_index, "generate_image_embedding", unexpected_embedding
    )
    second = bulk_index.run_bulk_index(
        books_root, storage_root, {"naura": BOOK}
    )

    assert (second.total_pages, second.indexed, second.skipped, second.failed) == (
        2,
        0,
        2,
        0,
    )
    assert len(state.upserts) == 2


def test_batch_continues_after_page_embedding_failure(monkeypatch, tmp_path):
    books_root = tmp_path / "books"
    books_root.mkdir()
    _make_book(
        books_root,
        "sofi",
        {
            "PAGE-01.jpg": b"one",
            "PAGE-02.jpg": b"two",
            "PAGE-03.jpg": b"three",
        },
    )
    storage_root = tmp_path / "storage"
    state = FakeDatabase()
    _mock_database(monkeypatch, state)
    attempted = []

    def embed(path):
        attempted.append(Path(path).name.split("-")[0:2])
        if "PAGE-02" in Path(path).name:
            raise RuntimeError("simulated embedding failure")
        return [0.3] * EMBEDDING_DIMENSION

    monkeypatch.setattr(bulk_index, "generate_image_embedding", embed)
    progress = []

    summary = bulk_index.run_bulk_index(
        books_root, storage_root, {"sofi": bulk_index.BookConfig("B-SOFI", "Sofi")}, progress.append
    )

    assert (summary.total_pages, summary.indexed, summary.skipped, summary.failed) == (
        3,
        2,
        0,
        1,
    )
    assert len(attempted) == 3
    assert state.upserts == [("B-SOFI", 1), ("B-SOFI", 3)]
    assert "PAGE-02.jpg: FAILED" in progress[1]
    assert "PAGE-03.jpg: indexed" in progress[2]


def test_mapping_requires_metadata_and_unique_codes(tmp_path):
    books_root = tmp_path / "books"
    books_root.mkdir()
    _make_book(books_root, "naura", {"PAGE-01.jpg": b"one"})
    _make_book(books_root, "sofi", {"PAGE-01.jpg": b"two"})

    with pytest.raises(ValueError, match="no metadata"):
        bulk_index.run_bulk_index(books_root, tmp_path / "storage", {})
    with pytest.raises(ValueError, match="unique"):
        bulk_index.run_bulk_index(
            books_root, tmp_path / "storage", {"naura": BOOK, "sofi": BOOK}
        )


def test_load_book_config_requires_metadata():
    assert bulk_index.load_book_config('{"naura":{"byme_code":"B42","book_name":"Naura"}}') == {
        "naura": bulk_index.BookConfig("B42", "Naura")
    }

    with pytest.raises(ValueError, match="require non-empty"):
        bulk_index.load_book_config('{"naura":{"byme_code":"","book_name":"Naura"}}')

    with pytest.raises(ValueError, match="valid JSON"):
        bulk_index.load_book_config("{not-json}")


def test_changed_page_creates_new_stored_version_and_upserts(monkeypatch, tmp_path):
    books_root = tmp_path / "books"
    books_root.mkdir()
    _make_book(books_root, "syakira", {"PAGE-01.jpg": b"original"})
    storage_root = tmp_path / "storage"
    state = FakeDatabase()
    _mock_database(monkeypatch, state)
    monkeypatch.setattr(
        bulk_index,
        "generate_image_embedding",
        lambda _path: [0.4] * EMBEDDING_DIMENSION,
    )

    first = bulk_index.run_bulk_index(
        books_root, storage_root, {"syakira": bulk_index.BookConfig("B-SYAKIRA", "Syakira")}
    )
    original_path = Path(state.rows[("B-SYAKIRA", 1)][0])
    assert first.indexed == 1

    source = books_root / "syakira" / "PAGE-01.jpg"
    source.write_bytes(b"updated")
    second = bulk_index.run_bulk_index(
        books_root, storage_root, {"syakira": bulk_index.BookConfig("B-SYAKIRA", "Syakira")}
    )
    updated_path = Path(state.rows[("B-SYAKIRA", 1)][0])

    assert second.indexed == 1
    assert updated_path != original_path
    assert updated_path.is_file()
    assert original_path.is_file()
    assert updated_path.name.endswith(hashlib.sha256(b"updated").hexdigest() + ".jpg")
    assert len(state.upserts) == 2
