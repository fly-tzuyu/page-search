import logging
import os

import psycopg
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from app.database import DatabaseConfigurationError, check_database_connection
from app.routes.pages import router as pages_router

logging.basicConfig(level=logging.INFO)

app = FastAPI(
    title="Page Search API",
    description="Identify matching book pages from JPEG photographs.",
    version="1.0.0",
)
app.include_router(pages_router)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[os.getenv("FRONTEND_ORIGIN", "http://localhost:5173")],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["*"]
)


@app.get("/health", tags=["health"])
def health_check() -> dict[str, str]:
    try:
        check_database_connection()
    except (psycopg.Error, DatabaseConfigurationError):
        logging.getLogger(__name__).exception("Health check database query failed")
        raise HTTPException(
            status_code=503,
            detail={"status": "unhealthy", "database": "unavailable"},
        )
    return {"status": "healthy", "database": "connected"}
