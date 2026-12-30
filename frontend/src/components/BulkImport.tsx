import { useRef, useState } from 'react'
import { AlertCircle, Check, CirclePlus, FileImage, LoaderCircle, Trash2, UploadCloud } from 'lucide-react'
import { indexPage } from '../api'
import type { BookImport, FileResult } from '../types'

const freshBook = (): BookImport => ({ id: crypto.randomUUID(), bymeCode: '', bookName: '', files: [] })
type Progress = { total: number; done: number; succeeded: number; failed: number; running: boolean; results: FileResult[] }

export default function BulkImport({ onComplete }: { onComplete: () => void }) {
  const [books, setBooks] = useState<BookImport[]>([freshBook()])
  const [progress, setProgress] = useState<Record<string, Progress>>({})
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const inputRefs = useRef<Record<string, HTMLInputElement | null>>({})
  const update = (id: string, values: Partial<BookImport>) => setBooks((current) => current.map((book) => book.id === id ? { ...book, ...values } : book))
  const addFiles = (book: BookImport, list: FileList | null) => {
    if (!list) return
    const files = [...list].filter((file) => /\.jpe?g$/i.test(file.name) && file.type === 'image/jpeg')
    update(book.id, { files: [...book.files, ...files].filter((file, index, all) => all.findIndex((other) => other.name === file.name) === index).sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true })) })
    if (files.length !== list.length) setError('Sebagian file dilewati. Import hanya menerima JPG dengan nama PAGE-<nomor>.jpg.')
    else setError('')
  }
  const run = async () => {
    setError('')
    const invalid = books.find((book) => !book.bymeCode.trim() || !book.bookName.trim() || !book.files.length)
    if (invalid) { setError('Isi BYME Code, nama buku, dan pilih minimal satu halaman untuk setiap buku.'); return }
    const codes = books.map((book) => book.bymeCode.trim().toLowerCase())
    if (new Set(codes).size !== codes.length) { setError('Setiap buku harus menggunakan BYME Code yang berbeda.'); return }
    setBusy(true)
    try {
      for (const book of books) {
        const initial = { total: book.files.length, done: 0, succeeded: 0, failed: 0, running: true, results: [] as FileResult[] }
        setProgress((current) => ({ ...current, [book.id]: initial }))
        for (const file of book.files) {
          let result: FileResult
          try { result = await indexPage(book.bymeCode.trim(), book.bookName.trim(), file) }
          catch (caught) { result = { file: file.name, status: 'failed', error: caught instanceof Error ? caught.message : 'Indexing gagal.' } }
          setProgress((current) => {
            const previous = current[book.id] ?? initial
            return { ...current, [book.id]: { ...previous, done: previous.done + 1, succeeded: previous.succeeded + Number(result.status === 'success'), failed: previous.failed + Number(result.status === 'failed'), results: [...previous.results, result] } }
          })
        }
        setProgress((current) => ({ ...current, [book.id]: { ...current[book.id], running: false } }))
      }
      onComplete()
    } finally { setBusy(false) }
  }
  const total = books.reduce((sum, book) => sum + book.files.length, 0)
  const done = Object.values(progress).reduce((sum, item) => sum + item.done, 0)

  return <section className="panel import-panel" id="import">
    <div className="panel-heading"><div><div className="eyebrow"><UploadCloud size={14} /> Library management</div><h2>Bulk import</h2><p>Tambahkan metadata buku dan beberapa halaman JPG sekaligus.</p></div><span className="import-pill">{total} halaman dipilih</span></div>
    <div className="book-list">{books.map((book, index) => {
      const current = progress[book.id]
      return <article className="book-import-card" key={book.id}>
        <div className="book-card-heading"><span className="book-number">{String(index + 1).padStart(2, '0')}</span><strong>Informasi buku</strong>{books.length > 1 && <button disabled={busy} className="icon-button danger-icon" onClick={() => { setBooks((list) => list.filter((item) => item.id !== book.id)); setProgress((state) => { const copy = { ...state }; delete copy[book.id]; return copy }) }} aria-label="Hapus buku"><Trash2 size={16} /></button>}</div>
        <div className="form-grid"><label>BYME Code<input value={book.bymeCode} onChange={(event) => update(book.id, { bymeCode: event.target.value })} placeholder="Masukkan BYME Code" disabled={busy} /></label><label>Nama buku<input value={book.bookName} onChange={(event) => update(book.id, { bookName: event.target.value })} placeholder="Masukkan nama buku" disabled={busy} /></label></div>
        <input ref={(element) => { inputRefs.current[book.id] = element }} type="file" className="sr-only" accept=".jpg,.jpeg,image/jpeg" multiple onChange={(event) => addFiles(book, event.target.files)} />
        <div className="file-drop" onClick={() => inputRefs.current[book.id]?.click()} onDragOver={(event) => event.preventDefault()} onDrop={(event) => { event.preventDefault(); addFiles(book, event.dataTransfer.files) }}><div className="file-drop-icon"><FileImage size={20} /></div><span><b>Pilih halaman JPG</b> atau tarik file ke sini</span><small>Nama file: PAGE-01.jpg, PAGE-02.jpg, dan seterusnya</small></div>
        {book.files.length > 0 && <div className="file-summary"><span><Check size={14} /> {book.files.length} halaman siap</span><button disabled={busy} onClick={() => update(book.id, { files: [] })}>Hapus semua</button></div>}
        {current && <div className="progress-block"><div className="progress-copy"><span>{current.running ? `Mengindeks halaman ${current.done + 1} dari ${current.total}` : 'Import selesai'}</span><b>{current.done}/{current.total}</b></div><div className="progress-track"><div className="progress-fill" style={{ width: `${current.total ? (current.done / current.total) * 100 : 0}%` }} /></div><div className="progress-counts"><span className="success-text">{current.succeeded} berhasil</span><span className="failure-text">{current.failed} gagal</span></div>
          {current.results.filter((result) => result.status === 'failed').map((result, i) => <div className="inline-error" key={`${result.file}-${i}`}><AlertCircle size={14} /><span><b>{result.file}</b> — {result.error}</span></div>)}
        </div>}
      </article>
    })}</div>
    {error && <div className="error-box" role="alert">{error}</div>}
    <div className="import-footer"><button disabled={busy} className="button button-secondary" onClick={() => setBooks((list) => [...list, freshBook()])}><CirclePlus size={17} /> Tambah buku</button><button disabled={busy || total === 0} className="button button-primary" onClick={run}>{busy ? <LoaderCircle size={17} className="spin" /> : <UploadCloud size={17} />}{busy ? `Memproses ${done}/${total} halaman…` : 'Mulai import'}</button></div>
  </section>
}
