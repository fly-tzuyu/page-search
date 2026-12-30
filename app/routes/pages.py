import logging
import os
from io import BytesIO
from pathlib import Path

import psycopg
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from PIL import Image, UnidentifiedImageError
from pydantic import BaseModel, ConfigDict
from starlette.concurrency import run_in_threadpool

from app.database import DatabaseConfigurationError
from app.services import pages as pages_service

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/pages", tags=["pages"])
DEFAULT_MAX_UPLOAD_SIZE = 10 * 1024 * 1024
MAX_TOP_K = 100
PROJECT_ROOT = Path(__file__).resolve().parents[2]


class IndexPageResponse(BaseModel):
    id: int
    byme_code: str
    page_number: int
    image_path: str


class PageCandidate(BaseModel):
    byme_code: str
    book_name: str
    page_number: int
    image_path: str
    distance: float
    similarity_score: float

    model_config = ConfigDict(
        json_schema_extra={
            "description": (
                "Cosine similarity score is 1 - distance; it is not a probability."
            )
        }
    )


class SearchResponse(BaseModel):
    candidates: list[PageCandidate]


class DashboardStats(BaseModel):
    total_books: int
    total_pages: int
    api_status: str


def _max_upload_size() -> int:
    configured = os.getenv("MAX_UPLOAD_SIZE_MB")
    try:
        size_mb = int(configured) if configured else 10
    except ValueError as exc:
        raise RuntimeError("MAX_UPLOAD_SIZE_MB must be a positive integer") from exc
    if size_mb < 1:
        raise RuntimeError("MAX_UPLOAD_SIZE_MB must be a positive integer")
    return size_mb * 1024 * 1024


async def _read_jpeg(upload: UploadFile) -> bytes:
    if upload.content_type != "image/jpeg":
        raise HTTPException(status_code=415, detail="Only JPEG images are supported")

    content = await upload.read(_max_upload_size() + 1)
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded image is empty")
    if len(content) > _max_upload_size():
        raise HTTPException(status_code=413, detail="Uploaded image is too large")

    try:
        with Image.open(BytesIO(content)) as image:
            if image.format != "JPEG":
                raise HTTPException(
                    status_code=415, detail="Uploaded file is not a valid JPEG image"
                )
            image.verify()
    except (UnidentifiedImageError, OSError) as exc:
        raise HTTPException(
            status_code=400, detail="Uploaded file is not a readable JPEG image"
        ) from exc
    return content


@router.get("/stats", response_model=DashboardStats)
async def dashboard_stats() -> DashboardStats:
    try:
        counts = await run_in_threadpool(pages_service.get_dashboard_stats)
    except (psycopg.Error, DatabaseConfigurationError) as exc:
        raise HTTPException(status_code=503, detail="Database operation failed") from exc
    return DashboardStats(**counts, api_status="online")


@router.get("/image")
async def page_image(image_path: str) -> FileResponse:
    configured = os.getenv("STORAGE_DIR", "storage")
    storage_root = Path(configured)
    if not storage_root.is_absolute():
        storage_root = PROJECT_ROOT / storage_root
    path = Path(image_path).resolve()
    try:
        path.relative_to(storage_root.resolve())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid image path") from exc
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Image not found")
    return FileResponse(path, media_type="image/jpeg")


@router.post("/bulk-index")
async def bulk_index_pages(
    byme_code: str = Form(..., min_length=1),
    book_name: str = Form(..., min_length=1),
    files: list[UploadFile] = File(...),
) -> dict[str, object]:
    results: list[dict[str, object]] = []
    for upload in files:
        match = pages_service.PAGE_FILE_NAME.fullmatch(upload.filename or "")
        if match is None:
            results.append({"file": upload.filename or "(unnamed)", "status": "failed", "error": "Filename must match PAGE-<number>.jpg"})
            continue
        try:
            image_bytes = await _read_jpeg(upload)
            result = await run_in_threadpool(
                pages_service.index_page,
                byme_code.strip(),
                book_name.strip(),
                int(match.group(1)),
                image_bytes,
            )
            results.append({"file": upload.filename, "status": "success", "page_number": result["page_number"]})
        except HTTPException as exc:
            results.append({"file": upload.filename, "status": "failed", "error": exc.detail})
        except Exception as exc:
            logger.exception("Bulk indexing failed for %s", upload.filename)
            results.append({"file": upload.filename, "status": "failed", "error": str(exc)})
    return {
        "byme_code": byme_code.strip(),
        "book_name": book_name.strip(),
        "total": len(results),
        "succeeded": sum(item["status"] == "success" for item in results),
        "failed": sum(item["status"] == "failed" for item in results),
        "results": results,
    }


@router.post("/index", response_model=IndexPageResponse)
async def index_page(
    byme_code: str = Form(..., min_length=1),
    book_name: str = Form(..., min_length=1),
    page_number: int = Form(..., gt=0),
    file: UploadFile = File(...),
) -> IndexPageResponse:
    image_bytes = await _read_jpeg(file)
    try:
        result = await run_in_threadpool(
            pages_service.index_page, byme_code, book_name, page_number, image_bytes
        )
    except (psycopg.Error, DatabaseConfigurationError) as exc:
        logger.exception("Database error while indexing a page")
        raise HTTPException(status_code=503, detail="Database operation failed") from exc
    except (pages_service.EmbeddingServiceError, ValueError) as exc:
        logger.exception("Unable to generate or store the page embedding")
        raise HTTPException(status_code=502, detail="Page indexing failed") from exc
    return IndexPageResponse(**result)


@router.post("/search", response_model=SearchResponse)
async def search_pages(
    file: UploadFile = File(...),
    top_k: int = Form(5, ge=1, le=MAX_TOP_K),
) -> SearchResponse:
    image_bytes = await _read_jpeg(file)
    try:
        candidates = await run_in_threadpool(
            pages_service.search_pages, image_bytes, top_k
        )
    except (psycopg.Error, DatabaseConfigurationError) as exc:
        logger.exception("Database error while searching pages")
        raise HTTPException(status_code=503, detail="Database operation failed") from exc
    except (pages_service.EmbeddingServiceError, ValueError) as exc:
        logger.exception("Unable to generate the search embedding")
        raise HTTPException(status_code=502, detail="Page search failed") from exc
    return SearchResponse(candidates=candidates)
