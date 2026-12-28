import logging
import os
from io import BytesIO

import psycopg
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from PIL import Image, UnidentifiedImageError
from pydantic import BaseModel, ConfigDict
from starlette.concurrency import run_in_threadpool

from app.database import DatabaseConfigurationError
from app.services import pages as pages_service

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/pages", tags=["pages"])
DEFAULT_MAX_UPLOAD_SIZE = 10 * 1024 * 1024
MAX_TOP_K = 100


class IndexPageResponse(BaseModel):
    id: int
    book_id: int
    page_number: int
    image_path: str


class PageCandidate(BaseModel):
    book_id: int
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


@router.post("/index", response_model=IndexPageResponse)
async def index_page(
    book_id: int = Form(..., gt=0),
    page_number: int = Form(..., gt=0),
    file: UploadFile = File(...),
) -> IndexPageResponse:
    image_bytes = await _read_jpeg(file)
    try:
        result = await run_in_threadpool(
            pages_service.index_page, book_id, page_number, image_bytes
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
