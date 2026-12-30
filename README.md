# Page Search API

FastAPI service for indexing photographed book pages and finding the closest
stored page using Gemini Embedding 2 and PostgreSQL pgvector cosine distance.
The similarity score is `1 - cosine distance`; it is a ranking measure, not a
probability.

## Requirements

- Python 3.11 or newer
- PostgreSQL database `page_search_v2` with `books`, `book_page_embeddings`, and pgvector
- Gemini API key with access to `gemini-embedding-2`
- A running SSH tunnel to PostgreSQL when the database is on a remote VM

The API expects `books(byme_code, book_name)` and `book_page_embeddings(byme_code, page_number, image_path, embedding VECTOR(3072))`, related by foreign key `byme_code`.
The embedding model and 3072-dimensional output are shared by indexing and
search through `app/embedding.py`.

## Setup on Windows

From the project directory:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `.env` and set `GEMINI_API_KEY` and the database credentials. For the
existing tunnel, use `DB_HOST=127.0.0.1` and `DB_PORT=5433`; keep the tunnel
running while using the API. Do not commit `.env`.

## Run

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

Swagger UI is at `http://127.0.0.1:8000/docs`. `GET /health` checks connectivity
to `book_page_embeddings` and returns HTTP 503 when the database is unavailable.

## Frontend

The React, TypeScript, Vite, and Tailwind frontend lives in `frontend/`.
Set `VITE_API_URL` in `frontend/.env.local` to the FastAPI origin (default
`http://127.0.0.1:8000`), then start the frontend:

```powershell
cd frontend
npm install
npm run dev
```

Build/type-check with `npm run build`; run frontend unit tests with `npm test`.
FastAPI allows the Vite origin from `FRONTEND_ORIGIN` (default
`http://localhost:5173`). The dashboard reads `/api/v1/pages/stats`, bulk import
uses `/api/v1/pages/bulk-index`, and visual search uses the existing
`/api/v1/pages/search` endpoint. Page previews are served by
`/api/v1/pages/image` from the configured storage directory.

## Endpoints

- `POST /api/v1/pages/index` (multipart): `byme_code`, `book_name`, `page_number`, and `file`
  as a JPEG. The file is stored below `storage/<byme_code>/`; reindexing upserts
  the database row on `(byme_code, page_number)`.
- `POST /api/v1/pages/search` (multipart): JPEG `file` and optional `top_k`
  (1-100, default 5). Candidates are ordered by ascending pgvector cosine
  distance and include `byme_code`, `book_name`, `page_number`, `image_path`, `distance`, and
  `similarity_score`.

Uploads must be valid JPEGs and are limited to 10 MB by default. Override the
limit with `MAX_UPLOAD_SIZE_MB`. `STORAGE_DIR` can set a different storage
directory; relative paths are resolved from the project root.

## Bulk index book folders

Place each book in its own folder under `books/`, with page images named
`PAGE-01.jpg`, `PAGE-02.jpg`, and so on. Only files matching `PAGE-<number>.jpg`
are indexed; covers and other files are ignored. Pages are processed in numeric
order within folders.

Set `BOOK_CONFIG` in `.env` to a JSON object mapping each folder name to its
actual `byme_code` and `book_name`, for example:
`'{"<folder_name>": {"byme_code": "<actual_code>", "book_name": "<actual_name>"}}'`.
Replace the placeholders with the real metadata before indexing.

Run the batch from the project root while the PostgreSQL tunnel is available:

```powershell
.\.venv\Scripts\python.exe -m scripts.bulk_index
```

The script stores images under `storage/<byme_code>/`, then UPSERTs each embedding
and image path into `book_page_embeddings`. It reports per-page progress and a
final indexed/skipped/failed/total summary, continuing after an individual page
fails. It compares each source file's SHA-256 with the stored image referenced
by the existing row; unchanged pages are skipped without another Gemini call.
Changed files are stored under a new hash-qualified filename, so a failed
reindex does not overwrite the previously indexed image. Old versioned files
are retained. `BOOKS_DIR` can optionally override the source folder.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest
```

The automated tests use mocks for Gemini and PostgreSQL. `test_connection.py`
remains available as a manual live database connectivity check, and
`test_embedding.py` remains the manual Gemini embedding smoke test; both require
their service and credentials to be available.
