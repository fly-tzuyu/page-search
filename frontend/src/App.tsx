import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  ArrowUpRight,
  BookOpen,
  Boxes,
  ChevronDown,
  CircleHelp,
  Command,
  Gauge,
  Layers3,
  LibraryBig,
  Search,
  Sparkles,
  Zap,
} from "lucide-react";
import { getStats } from "./api";
import type { Stats } from "./types";
import StatCard from "./components/StatCard";
import SearchPanel from "./components/SearchPanel";
import BulkImport from "./components/BulkImport";

const format = (value: number) => new Intl.NumberFormat("id-ID").format(value);

export default function App() {
  const [stats, setStats] = useState<Stats | null>(null);
  const [apiError, setApiError] = useState("");
  const refresh = useCallback(async () => {
    try {
      setStats(await getStats());
      setApiError("");
    } catch (error) {
      setStats(null);
      setApiError(
        error instanceof Error ? error.message : "API tidak dapat dihubungi.",
      );
    }
  }, []);
  useEffect(() => {
    void refresh();
  }, [refresh]);
  const online = Boolean(stats);

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <a className="brand" href="#top">
          <div className="brand-mark">
            <BookOpen size={19} />
          </div>
          <span>
            page<span className="brand-light">search</span>
            <small>LIBRARY TOOLS</small>
          </span>
        </a>
        <div className="workspace-switch">
          <div className="workspace-avatar">B</div>
          <div>
            <strong>Lab Studio</strong>
            <span>Workspace</span>
          </div>
          <ChevronDown size={15} />
        </div>
        <div className="nav-group">
          <span className="nav-caption">WORKSPACE</span>
          <a className="nav-item active" href="#top">
            <Gauge size={17} /> Overview
          </a>
          <a className="nav-item" href="#import">
            <Layers3 size={17} /> Bulk import
          </a>
          <a className="nav-item" href="#search">
            <Search size={17} /> Camera search
          </a>
        </div>
        <div className="sidebar-bottom">
          <div className={`connection-card ${online ? "" : "offline"}`}>
            <span className="connection-dot" />
            <div>
              <strong>{online ? "API connected" : "API unavailable"}</strong>
              <small>
                {online ? "Ready to search" : "Check backend server"}
              </small>
            </div>
            <Activity size={16} />
          </div>
          <button className="nav-item help-link">
            <CircleHelp size={17} /> Help center
          </button>
        </div>
        <div className="profile">
          <div className="profile-avatar">BS</div>
          <div>
            <strong>Lab Studio</strong>
            <span>Library admin</span>
          </div>
          <ChevronDown size={15} />
        </div>
      </aside>
      <main className="main-content" id="top">
        <header className="topbar">
          <div className="breadcrumb">
            <span>Workspace</span>
            <b>/</b>
            <strong>Overview</strong>
          </div>
          <div className="topbar-right">
            <span className="live-indicator">
              <i /> Live API
            </span>
            <button className="avatar-button">BS</button>
          </div>
        </header>
        <div className="page-content">
          <section className="welcome-row">
            <div>
              <div className="eyebrow">
                <Sparkles size={14} /> YOUR LIBRARY, IN FOCUS
              </div>
              <h1>
                Good morning, team <span>✳</span>
              </h1>
              <p>Index halaman buku dan temukan kecocokannya secara visual.</p>
            </div>
            <div className="date-chip">
              <span>LIBRARY OVERVIEW</span>
              <strong>
                <Command size={15} /> Today
              </strong>
            </div>
          </section>
          <section className="stats-grid" aria-label="Ringkasan dashboard">
            <StatCard
              icon={LibraryBig}
              label="Total buku"
              value={stats ? format(stats.total_books) : "—"}
              note="Buku dalam katalog"
              color="mint"
            />
            <StatCard
              icon={Boxes}
              label="Halaman terindeks"
              value={stats ? format(stats.total_pages) : "—"}
              note="Embedding tersimpan"
              color="blue"
            />
            <StatCard
              icon={Activity}
              label="Status API"
              value={online ? "Online" : "Offline"}
              note={
                online
                  ? "Backend siap digunakan"
                  : apiError || "Menunggu koneksi backend"
              }
              color={online ? "mint" : "orange"}
            />
          </section>
          {!online && (
            <div className="connection-alert">
              <Activity size={17} />
              <div>
                <strong>Belum tersambung ke backend</strong>
                <span>
                  {apiError || "Periksa server FastAPI dan VITE_API_URL."}
                </span>
              </div>
              <button onClick={() => void refresh()}>
                Coba lagi <ArrowUpRight size={14} />
              </button>
            </div>
          )}
          <section className="work-grid">
            <BulkImport onComplete={() => void refresh()} />
            <SearchPanel />
          </section>
          <footer className="footer">
            <span>
              <Zap size={14} /> Powered by Gemini Embedding 2 &amp; pgvector
            </span>
            <span>
              Page Search <b>·</b> Lab internal tools
            </span>
          </footer>
        </div>
      </main>
    </div>
  );
}
