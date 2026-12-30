import type { Candidate, FileResult, Stats } from "./types";

export const API_URL = (
  import.meta.env.VITE_API_URL || "http://127.0.0.1:8000"
).replace(/\/$/, "");

async function checked<T>(response: Response): Promise<T> {
  if (!response.ok) {
    let detail = `Request failed (${response.status})`;
    try {
      const body = await response.json();
      detail = typeof body.detail === "string" ? body.detail : detail;
    } catch {
      /* Keep the status message when the response is not JSON. */
    }
    throw new Error(detail);
  }
  return response.json() as Promise<T>;
}

export function getStats(): Promise<Stats> {
  return fetch(`${API_URL}/api/v1/pages/stats`).then((response) =>
    checked<Stats>(response),
  );
}

export function imageUrl(path: string): string {
  return `${API_URL}/api/v1/pages/image?image_path=${encodeURIComponent(path)}`;
}

export async function searchImage(file: File, topK = 6): Promise<Candidate[]> {
  const body = new FormData();
  body.append("file", file);
  body.append("top_k", String(topK));
  const response = await fetch(`${API_URL}/api/v1/pages/search`, {
    method: "POST",
    body,
  });
  const data = await checked<{ candidates: Candidate[] }>(response);
  return data.candidates;
}

export async function indexPage(
  bymeCode: string,
  bookName: string,
  file: File,
): Promise<FileResult> {
  const body = new FormData();
  body.append("byme_code", bymeCode);
  body.append("book_name", bookName);
  body.append("files", file);
  const response = await fetch(`${API_URL}/api/v1/pages/bulk-index`, {
    method: "POST",
    body,
  });
  const data = await checked<{ results: FileResult[] }>(response);
  return (
    data.results[0] ?? {
      file: file.name,
      status: "failed",
      error: "No result returned by API",
    }
  );
}
