from unittest.mock import MagicMock

import pytest

from app import database


def test_get_connection_uses_environment_configuration(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = {
        "DB_HOST": "127.0.0.1",
        "DB_PORT": "5433",
        "DB_NAME": "page_search_v2",
        "DB_USER": "page_search_app",
        "DB_PASSWORD": "test-password",
    }
    for name, value in settings.items():
        monkeypatch.setenv(name, value)

    connect = MagicMock()
    monkeypatch.setattr(database.psycopg, "connect", connect)

    database.get_connection()

    connect.assert_called_once_with(
        host="127.0.0.1",
        port=5433,
        dbname="page_search_v2",
        user="page_search_app",
        password="test-password",
        connect_timeout=10,
    )


def test_get_connection_reports_missing_configuration(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD"):
        monkeypatch.delenv(name, raising=False)

    with pytest.raises(RuntimeError, match="Missing required database configuration"):
        database.get_connection()


def test_vector_literal_checks_dimension_and_finite_values() -> None:
    with pytest.raises(ValueError, match="Expected 3072 dimensions"):
        database.vector_literal([0.0])

    with pytest.raises(ValueError, match="finite"):
        database.vector_literal([float("nan")] * database.EMBEDDING_DIMENSION)
