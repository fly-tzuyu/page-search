# Page Search

A visual page-identification proof of concept that helps identify the source book and page number of a photographed or uploaded page. The system converts reference page images into vector embeddings, stores those vectors with page metadata, and retrieves the closest matches when a user submits an unknown page image.

> **Project status:** Proof of concept (PoC). Search quality must be evaluated with real phone photographs, including different lighting, angles, cropping, blur, and print conditions. A similarity score is a ranking signal, not a calibrated probability of correctness.

## Overview

The application provides a web interface for importing reference page images, searching with an uploaded image or camera capture, viewing search results, and checking indexing statistics. The backend coordinates image validation, embedding generation, database operations, and image previews.

The current implementation uses Gemini Embedding with **3072-dimensional vectors**. PostgreSQL stores book and page metadata, while pgvector supports vector similarity search using cosine distance. Original JPG page images are stored separately in file storage so they can be previewed without storing image binaries inside the vector column.

## System Architecture

### Architecture overview

![System architecture overview](docs/architecture-overview.png)

### Component and data-flow view

![System architecture components and data flow](docs/architecture-components.png)

### Component responsibilities

| Component            | Responsibility                                                                                                                                        |
| -------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------- |
| React + Tailwind CSS | Provides the browser UI: dashboard, bulk import, camera capture, image upload, search results, progress, and previews.                                |
| FastAPI backend      | Exposes the API, validates incoming requests and files, coordinates indexing and search, reads statistics, and serves stored image previews.          |
| Gemini Embedding     | Converts a page image into a numerical embedding vector. The same embedding model and dimensionality must be used for indexing and query images.      |
| PostgreSQL           | Stores book metadata and page records, including identifiers, page numbers, image paths, and associated vectors.                                      |
| pgvector             | Adds the `VECTOR(3072)` data type and vector similarity operations. It is used to rank stored page vectors by cosine distance against a query vector. |
| File storage         | Holds the original JPG page images. The backend uses these files for indexing input and read-only result previews.                                    |

### Main workflows

**Reference indexing**

1. A user selects one or more reference page JPG files in the frontend.
2. The frontend sends the files and book metadata to the FastAPI backend.
3. The backend validates the request and obtains an embedding for each page through Gemini Embedding.
4. The backend saves the original image in file storage and stores the book/page metadata and 3072-dimensional vector in PostgreSQL with pgvector.
5. The API returns per-file indexing results so the frontend can display progress and failures.

**Page search**

1. A user uploads or captures a photo of an unknown page.
2. The frontend sends the image and requested result count to the backend.
3. The backend generates an embedding using the same Gemini embedding configuration used during indexing.
4. pgvector compares the query vector with stored vectors using cosine distance and returns the nearest candidates.
5. The backend returns candidate metadata and similarity information; the frontend displays the ranked results and requests image previews from the backend.

## Technology Stack

- **Frontend:** React, TypeScript, Vite, Tailwind CSS
- **Backend:** Python, FastAPI
- **Embedding:** Gemini Embedding, 3072 dimensions
- **Database:** PostgreSQL with pgvector
- **Image format:** JPG
- **Local development:** Python virtual environment, Node.js/npm, and an optional SSH tunnel to a remote PostgreSQL instance

## Repository Structure

The exact layout may evolve as the PoC develops. The main directories are expected to follow this structure:

```text
page-search/
├── app/                  # FastAPI application and backend modules
├── scripts/              # Utilities such as bulk indexing
├── books/                # Local source page images used for indexing
├── storage/              # Stored page images used by the backend
├── frontend/             # React + Vite application
├── tests/                # Automated tests, if present
├── .env                  # Local secrets and runtime configuration (not committed)
├── .env.example          # Safe configuration template (recommended)
├── requirements.txt      # Python dependencies
└── README.md
```

## Setup Guide

### Prerequisites

- Python 3.10 or later (use the version supported by the project's dependencies)
- Node.js and npm
- PostgreSQL with the pgvector extension enabled
- A Gemini API key with access to the embedding model used by the backend
- Git (if cloning the repository)

### 1. Get the project

```bash
git clone <repository-url>
cd page-search
```

If the project is already on your machine, open a terminal at the project root instead.

### 2. Configure PostgreSQL

Create a dedicated PoC database and enable pgvector:

```sql
CREATE DATABASE page_search_v2;
```

Connect to the database, then run:

```sql
CREATE EXTENSION IF NOT EXISTS vector;
```

The application schema must include the `books` table and the page-embedding table with an embedding column declared as `VECTOR(3072)`, plus a unique constraint for each book/page pair. Use the project's existing schema or migration SQL if it is available; do not create a second conflicting schema manually.

The database role used by the backend needs permission to connect to the database and read/write the relevant tables and sequences.

### 3. Connect to a remote database (if applicable)

For local development against a PostgreSQL instance bound to localhost on a remote VPS, open an SSH tunnel in a separate terminal and keep it running:

```bash
ssh -i <path-to-private-key> -o IdentitiesOnly=yes -L 5433:127.0.0.1:5432 <ssh-user>@<server-host>
```

Configure the backend database connection to use `127.0.0.1:5433`. Do not commit private keys, passwords, or connection strings.

### 4. Configure backend environment

Create a `.env` file in the project root. Add the Gemini API key and the database settings expected by the current backend configuration. The exact database variable names must match `app/database.py` (or the project's settings module); do not assume the illustrative names below are implemented verbatim.

Example values for the known application settings:

```dotenv
GEMINI_API_KEY=replace_with_your_key
BOOK_CONFIG={"sample-folder":{"byme_code":"TEST-001","book_name":"Sample Book"}}
```

If the backend uses a single database URL, its value should point to the configured database, for example `page_search_v2` through `127.0.0.1:5433`. Keep `.env` out of version control and provide only placeholder values in `.env.example`.

### 5. Install and run the backend

From the project root, create and activate a Python virtual environment:

**Windows PowerShell**

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

**macOS / Linux**

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Start FastAPI from the project root:

```bash
python -m uvicorn app.main:app --reload
```

The backend is expected at `http://127.0.0.1:8000`. API documentation is available at `http://127.0.0.1:8000/docs` when the application is running.

### 6. Install and run the frontend

Open a second terminal and move into the frontend directory:

```bash
cd frontend
npm install
```

Create `frontend/.env` if the frontend needs an explicit API base URL:

```dotenv
VITE_API_URL=http://127.0.0.1:8000
```

Start the Vite development server:

```bash
npm run dev
```

Open the local URL printed by Vite (commonly `http://localhost:5173`). Keep the backend running in the first terminal. If the browser reports CORS errors, check the backend's CORS configuration and ensure the frontend origin is allowed.

For a production build:

```bash
npm run build
```

### 7. Index reference pages

Configure the folder-to-book mapping in `BOOK_CONFIG` using the actual folder names, book identifiers, and display names required by the bulk-index script. Place reference JPGs in the configured source folders and follow the script's accepted filename convention (the current bulk-index workflow scans files named `PAGE-*.jpg`). Run the bulk-index command documented by the project script's `--help` output or the backend's bulk-index API. Review the per-file summary and confirm the expected page count in the dashboard/database.

Do not run bulk indexing repeatedly without understanding whether the script performs upserts or skips unchanged files. Re-indexing may call the embedding API and incur usage costs if change detection is not applied.

## API Overview

The frontend currently references these backend routes:

| Method | Endpoint                   | Purpose                                                                |
| ------ | -------------------------- | ---------------------------------------------------------------------- |
| `GET`  | `/health`                  | Backend health check (if enabled in the current app).                  |
| `GET`  | `/api/v1/pages/stats`      | Returns statistics for the dashboard.                                  |
| `POST` | `/api/v1/pages/bulk-index` | Sends page files and book metadata for bulk indexing.                  |
| `POST` | `/api/v1/pages/search`     | Searches for the closest matching reference pages.                     |
| `GET`  | `/api/v1/pages/image`      | Returns a stored image preview using the `image_path` query parameter. |

Check `http://127.0.0.1:8000/docs` for the authoritative request schemas and response formats of the running backend. The route list above reflects the frontend integration and should be updated if backend routes change.

## Configuration and Security

- Never commit `.env`, API keys, database passwords, SSH private keys, or real credentials.
- Keep Gemini API calls in the backend. The frontend should only call the FastAPI API; it must not contain the Gemini API key or database credentials.
- Restrict image-preview access to the application's storage directory. Do not accept arbitrary filesystem paths from clients.
- Use a dedicated database role with only the permissions required by the PoC.
- Treat returned similarity values as ranking scores, not probabilities.
- Rotate any credential that has accidentally been exposed in screenshots, logs, or source control.

## Limitations and Evaluation

This is a PoC and retrieval quality is not guaranteed by a successful API response or a high score on an identical-image test. Evaluate it using held-out phone photos of the same pages under varied lighting, perspective, scale, cropping, and image quality. Track top-1 and top-k retrieval accuracy, false matches, latency, and embedding API cost before considering broader use.

## Troubleshooting

- **Frontend cannot reach the API:** confirm FastAPI is running, verify `VITE_API_URL`, and inspect browser network/CORS errors.
- **Database connection refused:** confirm PostgreSQL is running and, if using SSH tunneling, that the tunnel terminal is still open and the local port matches the backend configuration.
- **Embedding request fails:** verify the backend's Gemini API key, model configuration, network access, and API quota.
- **Vector dimension error:** ensure both indexed and query embeddings are 3072-dimensional and the database column is `VECTOR(3072)`.
- **No search results:** confirm reference pages have been indexed into the database and that the search request is using the same embedding model/configuration.

## License

Add the project's intended license here before public distribution.
