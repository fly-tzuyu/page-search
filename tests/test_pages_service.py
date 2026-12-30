from pathlib import Path

from app import database
from app.services import pages


class FakeCursor:
    def __init__(self, rows=()):
        self.rows = rows
        self.statement = ""
        self.parameters = ()

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, statement, parameters):
        self.statement = statement
        self.parameters = parameters

    def fetchone(self):
        return (91,)

    def fetchall(self):
        return self.rows


class FakeConnection:
    def __init__(self, cursor):
        self.fake_cursor = cursor

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def cursor(self):
        return self.fake_cursor


def embedding():
    return [0.25] * database.EMBEDDING_DIMENSION


def test_index_page_saves_image_and_upserts_by_code_and_page(monkeypatch, tmp_path):
    cursor = FakeCursor()
    monkeypatch.setattr(pages, "_storage_root", lambda: tmp_path)
    monkeypatch.setattr(pages, "generate_image_embedding", lambda _path: embedding())
    monkeypatch.setattr(
        pages, "get_connection", lambda: FakeConnection(cursor)
    )

    result = pages.index_page("BYME-17", "Book 17", 8, b"jpeg bytes")

    assert result["id"] == 91
    assert result["byme_code"] == "BYME-17"
    assert result["page_number"] == 8
    saved_image = tmp_path / "BYME-17" / Path(result["image_path"]).name
    assert saved_image.read_bytes() == b"jpeg bytes"
    assert "ON CONFLICT (byme_code, page_number)" in cursor.statement
    assert cursor.parameters[:2] == ("BYME-17", 8)
    assert cursor.parameters[2] == result["image_path"]
    assert cursor.parameters[3].startswith("[0.25,")


def test_search_uses_cosine_distance_and_returns_sorted_candidates(monkeypatch):
    cursor = FakeCursor(
        rows=[
            ("BYME-17", "Book 17", 8, "storage/BYME-17/8.jpg", 0.1),
            ("BYME-19", "Book 19", 2, "storage/BYME-19/2.jpg", 0.4),
        ]
    )
    monkeypatch.setattr(pages, "generate_image_embedding", lambda _path: embedding())
    monkeypatch.setattr(
        pages, "get_connection", lambda: FakeConnection(cursor)
    )

    results = pages.search_pages(b"query jpeg", 2)

    assert "<=>" in cursor.statement
    assert cursor.parameters[2] == 2
    assert [candidate["distance"] for candidate in results] == [0.1, 0.4]
    assert results[0]["book_name"] == "Book 17"
    assert results[0]["similarity_score"] == 0.9
