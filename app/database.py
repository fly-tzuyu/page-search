import os
import math
from typing import Any

import psycopg
from dotenv import load_dotenv

load_dotenv()

EMBEDDING_DIMENSION = 3072


class DatabaseConfigurationError(RuntimeError):
    pass


def get_connection() -> psycopg.Connection[Any]:
    required = ("DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD")
    missing = [name for name in required if not os.getenv(name)]
    if missing:
        raise DatabaseConfigurationError(
            "Missing required database configuration: " + ", ".join(missing)
        )

    try:
        port = int(os.environ["DB_PORT"])
    except ValueError as exc:
        raise DatabaseConfigurationError("DB_PORT must be an integer") from exc

    return psycopg.connect(
        host=os.environ["DB_HOST"],
        port=port,
        dbname=os.environ["DB_NAME"],
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        connect_timeout=10,
    )


def check_database_connection() -> None:
    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """SELECT b.byme_code, b.book_name, p.page_number, p.image_path,
                          p.embedding <=> p.embedding
                   FROM books b
                   JOIN book_page_embeddings p ON p.byme_code = b.byme_code
                   LIMIT 0"""
            )


def vector_literal(embedding: list[float]) -> str:
    if len(embedding) != EMBEDDING_DIMENSION:
        raise ValueError(
            f"Expected {EMBEDDING_DIMENSION} dimensions, got {len(embedding)}"
        )
    if not all(math.isfinite(value) for value in embedding):
        raise ValueError("Embedding values must all be finite numbers")
    return "[" + ",".join(str(value) for value in embedding) + "]"
