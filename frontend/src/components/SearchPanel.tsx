import { useEffect, useRef, useState } from 'react'
import { Camera, ImagePlus, LoaderCircle, RotateCcw, Search, Sparkles, X } from 'lucide-react'
import type { Candidate } from '../types'
import { imageUrl, searchImage } from '../api'

export default function SearchPanel() {
  const [file, setFile] = useState<File | null>(null)
  const [preview, setPreview] = useState('')
  const [results, setResults] = useState<Candidate[]>([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [camera, setCamera] = useState(false)
  const video = useRef<HTMLVideoElement>(null)
  const stream = useRef<MediaStream | null>(null)
  const picker = useRef<HTMLInputElement>(null)

  useEffect(() => () => { stream.current?.getTracks().forEach((track) => track.stop()) }, [])
  const clear = () => { setFile(null); setPreview(''); setResults([]); setError('') }
  const selectFile = (next: File | undefined) => {
    if (!next) return
    if (next.type !== 'image/jpeg' && !/\.jpe?g$/i.test(next.name)) { setError('Backend saat ini menerima gambar JPG.'); return }
    setFile(next); setPreview(URL.createObjectURL(next)); setResults([]); setError('')
  }
  const startCamera = async () => {
    try {
      const nextStream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment' }, audio: false })
      stream.current = nextStream; setCamera(true)
      if (video.current) video.current.srcObject = nextStream
    } catch { setError('Kamera tidak dapat diakses. Periksa izin browser atau gunakan upload gambar.') }
  }
  useEffect(() => { if (camera && video.current && stream.current) video.current.srcObject = stream.current }, [camera])
  const stopCamera = () => { stream.current?.getTracks().forEach((track) => track.stop()); stream.current = null; setCamera(false) }
  const capture = () => {
    const element = video.current
    if (!element) return
    const canvas = document.createElement('canvas'); canvas.width = element.videoWidth; canvas.height = element.videoHeight
    canvas.getContext('2d')?.drawImage(element, 0, 0)
    canvas.toBlob((blob) => {
      if (blob) selectFile(new File([blob], `camera-${Date.now()}.jpg`, { type: 'image/jpeg' }))
      stopCamera()
    }, 'image/jpeg', 0.92)
  }
  const runSearch = async () => {
    if (!file) return
    setBusy(true); setError(''); setResults([])
    try { setResults(await searchImage(file)) } catch (caught) { setError(caught instanceof Error ? caught.message : 'Pencarian gagal.') }
    finally { setBusy(false) }
  }

  return <section className="panel search-panel" id="search">
    <div className="panel-heading"><div><div className="eyebrow"><Sparkles size={14} /> Visual discovery</div><h2>Temukan halaman</h2><p>Ambil foto atau unggah halaman untuk mencari kecocokannya.</p></div>
      {file && <button className="icon-button" onClick={clear} aria-label="Reset pencarian"><RotateCcw size={17} /></button>}</div>
    {camera ? <div className="camera-view"><video ref={video} autoPlay playsInline /><button className="capture-button" onClick={capture} aria-label="Ambil foto" /><button className="camera-close" onClick={stopCamera}><X size={18} /></button></div> :
      preview ? <div className="preview-wrap"><img className="query-preview" src={preview} alt="Preview halaman yang dipilih" /><button className="preview-remove" onClick={clear} aria-label="Hapus gambar"><X size={17} /></button><span className="preview-tag">Preview siap</span></div> :
      <div className="dropzone" onClick={() => picker.current?.click()} onDragOver={(event) => event.preventDefault()} onDrop={(event) => { event.preventDefault(); selectFile(event.dataTransfer.files[0]) }}>
        <div className="drop-icon"><ImagePlus size={23} /></div><strong>Tarik gambar ke sini</strong><span>atau pilih file dari perangkat</span><small>JPG · maksimal 10 MB</small>
      </div>}
    <input ref={picker} type="file" accept=".jpg,.jpeg,image/jpeg" className="sr-only" onChange={(event) => selectFile(event.target.files?.[0])} />
    {!camera && <div className="search-actions"><button className="button button-secondary" onClick={startCamera}><Camera size={17} /> Buka kamera</button><button className="button button-primary" disabled={!file || busy} onClick={runSearch}>{busy ? <LoaderCircle className="spin" size={17} /> : <Search size={17} />}{busy ? 'Mencari…' : 'Cari halaman'}</button></div>}
    {error && <div className="error-box" role="alert">{error}</div>}
    {busy && <div className="search-loading"><span className="loading-orb" /> Gemini sedang membandingkan gambar dengan halaman terindeks…</div>}
    {!busy && results.length === 0 && file && !error && <div className="empty-state compact">Belum ada hasil. Tekan <b>Cari halaman</b> untuk memulai.</div>}
    {results.length > 0 && <div className="results"><div className="result-header"><div><h3>Hasil pencarian</h3><span>{results.length} halaman paling mirip</span></div><span className="result-model">cosine similarity</span></div>
      {results.map((result, index) => <article className="result-card" key={`${result.byme_code}-${result.page_number}-${index}`}>
        <img className="result-thumb" src={imageUrl(result.image_path)} alt={`Halaman ${result.page_number} dari ${result.book_name}`} onError={(event) => { event.currentTarget.style.visibility = 'hidden' }} />
        <div className="result-info"><div className="result-title">{result.book_name}</div><div className="result-meta">{result.byme_code}<span>·</span> Halaman {result.page_number}</div></div>
        <div className="score"><strong>{(result.similarity_score * 100).toFixed(1)}%</strong><span>similarity</span></div>
      </article>)}
    </div>}
  </section>
}
