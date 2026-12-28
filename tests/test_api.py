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

    def fake_index(book_id, page_number, image_bytes):
        indexed.update(
            book_id=book_id,
            page_number=page_number,
            image_bytes=image_bytes,
        )
        return {
            "id": 12,
            "book_id": book_id,
            "page_number": page_number,
            "image_path": "storage/42/3-test.jpg",
        }

    monkeypatch.setattr(pages_service, "index_page", fake_index)
    response = client.post(
        "/api/v1/pages/index",
        data={"book_id": "42", "page_number": "3"},
        files={"file": ("page.jpg", jpeg_bytes(), "image/jpeg")},
    )

    assert response.status_code == 200
    assert response.json()["id"] == 12
    assert indexed["book_id"] == 42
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
        data={"book_id": "42", "page_number": "3"},
        files={"file": ("page.jpg", b"not an image", "image/jpeg")},
    )

    assert response.status_code == 400


def test_search_returns_candidates_with_non_probability_similarity(monkeypatch) -> None:
    captured = {}

    def fake_search(image_bytes, top_k):
        captured.update(image_bytes=image_bytes, top_k=top_k)
        return [
            {
                "book_id": 42,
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
    assert candidate["book_id"] == 42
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
