export type Stats = { total_books: number; total_pages: number; api_status: string }
export type Candidate = {
  byme_code: string
  book_name: string
  page_number: number
  image_path: string
  similarity_score: number
}
export type BookImport = {
  id: string
  bymeCode: string
  bookName: string
  files: File[]
}
export type FileResult = { file: string; status: 'success' | 'failed'; page_number?: number; error?: string }
