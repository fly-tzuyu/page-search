from io import BytesIO

from fastapi.testclient import TestClient
from PIL import Image

from app.main import app
from app.services import pages as pages_service

client = TestClient(app)


def jpeg_bytes() -> bytes:
    image = Image.new("RGB", (4, 4), color="white")
    output = BytesIO()
    image.save(output, format="JPEG")
    return output.getvalue()


def test_health_returns_database_status(monkeypatch) -> None:
    monkeypatch.setattr("app.main.check_database_connection", lambda: None)

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "healthy", "database": "connected"}


def test_index_validates_jpeg_and_returns_indexed_page(monkeypatch) -> None:
    indexed = {}

    def fake_index(byme_code, book_name, page_number, image_bytes):
        indexed.update(
            byme_code=byme_code,
            book_name=book_name,
            page_number=page_number,
            image_bytes=image_bytes,
        )
        return {
            "id": 12,
            "byme_code": byme_code,
            "page_number": page_number,
            "image_path": "storage/42/3-test.jpg",
        }

    monkeypatch.setattr(pages_service, "index_page", fake_index)
    response = client.post(
        "/api/v1/pages/index",
        data={"byme_code": "B42", "book_name": "Book 42", "page_number": "3"},
        files={"file": ("page.jpg", jpeg_bytes(), "image/jpeg")},
    )

    assert response.status_code == 200
    assert response.json()["id"] == 12
    assert indexed["byme_code"] == "B42"
    assert indexed["page_number"] == 3
    assert indexed["image_bytes"].startswith(b"\xff\xd8")


def test_index_rejects_non_jpeg_content(monkeypatch) -> None:
    monkeypatch.setattr(
        pages_service,
        "index_page",
        lambda *_args: (_ for _ in ()).throw(AssertionError("must not index")),
    )

    response = client.post(
        "/api/v1/pages/index",
        data={"byme_code": "B42", "book_name": "Book 42", "page_number": "3"},
        files={"file": ("page.jpg", b"not an image", "image/jpeg")},
    )

    assert response.status_code == 400


def test_search_returns_candidates_with_non_probability_similarity(monkeypatch) -> None:
    captured = {}

    def fake_search(image_bytes, top_k):
        captured.update(image_bytes=image_bytes, top_k=top_k)
        return [
            {
                "byme_code": "B42",
                "book_name": "Book 42",
                "page_number": 3,
                "image_path": "storage/42/3-test.jpg",
                "distance": 0.125,
                "similarity_score": 0.875,
            }
        ]

    monkeypatch.setattr(pages_service, "search_pages", fake_search)
    response = client.post(
        "/api/v1/pages/search",
        data={"top_k": "8"},
        files={"file": ("query.jpg", jpeg_bytes(), "image/jpeg")},
    )

    assert response.status_code == 200
    candidate = response.json()["candidates"][0]
    assert candidate["byme_code"] == "B42"
    assert candidate["book_name"] == "Book 42"
    assert candidate["distance"] == 0.125
    assert candidate["similarity_score"] == 0.875
    assert captured["top_k"] == 8
    assert captured["image_bytes"].startswith(b"\xff\xd8")


def test_search_rejects_out_of_range_top_k() -> None:
    response = client.post(
        "/api/v1/pages/search",
        data={"top_k": "101"},
        files={"file": ("query.jpg", jpeg_bytes(), "image/jpeg")},
    )

    assert response.status_code == 422


def test_dashboard_stats_returns_live_counts(monkeypatch) -> None:
    monkeypatch.setattr(
        pages_service,
        "get_dashboard_stats",
        lambda: {"total_books": 3, "total_pages": 31},
    )
    response = client.get("/api/v1/pages/stats")
    assert response.status_code == 200
    assert response.json() == {
        "total_books": 3,
        "total_pages": 31,
        "api_status": "online",
    }


def test_bulk_index_returns_per_file_status(monkeypatch) -> None:
    indexed = []

    def fake_index(byme_code, book_name, page_number, image_bytes):
        indexed.append((byme_code, book_name, page_number, image_bytes))
        return {"id": page_number, "byme_code": byme_code, "page_number": page_number, "image_path": "storage/page.jpg"}

    monkeypatch.setattr(pages_service, "index_page", fake_index)
    response = client.post(
        "/api/v1/pages/bulk-index",
        data={"byme_code": "B42", "book_name": "Book 42"},
        files=[
            ("files", ("PAGE-01.jpg", jpeg_bytes(), "image/jpeg")),
            ("files", ("PAGE-02.jpg", jpeg_bytes(), "image/jpeg")),
            ("files", ("COVER.jpg", jpeg_bytes(), "image/jpeg")),
        ],
    )
    assert response.status_code == 200
    assert response.json()["succeeded"] == 2
    assert response.json()["failed"] == 1
    assert [item[2] for item in indexed] == [1, 2]
