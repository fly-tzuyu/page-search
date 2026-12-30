import type { LucideIcon } from 'lucide-react'

export default function StatCard({ icon: Icon, label, value, note, color = 'mint' }: {
  icon: LucideIcon; label: string; value: string | number; note: string; color?: 'mint' | 'blue' | 'orange'
}) {
  const styles = { mint: 'bg-emerald-50 text-emerald-700', blue: 'bg-blue-50 text-blue-700', orange: 'bg-orange-50 text-orange-700' }
  return <article className="stat-card">
    <div className={`icon-box ${styles[color]}`}><Icon size={19} strokeWidth={1.8} /></div>
    <p className="stat-label">{label}</p><p className="stat-value">{value}</p><p className="stat-note">{note}</p>
  </article>
}
