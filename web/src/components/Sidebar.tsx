import { PanelLeftClose, PanelLeftOpen, Plus, TriangleAlert } from "lucide-react";
import { useSessions } from "../api";
import { navigate } from "../App";
import { usePrefs } from "../prefs";
import { Logo, PrefsControls } from "./Header";
import { useNow } from "./ui";

export function Sidebar({ current, collapsed, onToggle }: { current: string | null; collapsed: boolean; onToggle: () => void }) {
  const { t } = usePrefs();
  const sessions = useSessions();
  const now = useNow();

  return (
    <aside className={`sidebar ${collapsed ? "is-collapsed" : ""}`} aria-label={t.history}>
      <div className="sb-head">
        <Logo compact={collapsed} />
        <button
          type="button"
          className="icon-btn sb-toggle"
          onClick={onToggle}
          aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          aria-expanded={!collapsed}
        >
          {collapsed ? <PanelLeftOpen size={16} /> : <PanelLeftClose size={16} />}
        </button>
      </div>

      <button type="button" className={`sb-new ${current === null ? "is-current" : ""}`} onClick={() => navigate(null)} title={t.newSession}>
        <Plus size={15} aria-hidden />
        <span className="sb-label">{t.newSession}</span>
      </button>

      <div className="sb-section">
        <h2 className="sb-title sb-label">{t.history}</h2>
        {sessions.isPending ? (
          <ul className="sb-list">
            {[0, 1, 2].map((i) => (
              <li key={i} className="skeleton-row sb-skel" />
            ))}
          </ul>
        ) : sessions.isError ? (
          <p className="sb-empty sb-label">
            <TriangleAlert size={13} aria-hidden /> {t.historyError}{" "}
            <button type="button" className="link" onClick={() => sessions.refetch()}>
              {t.retry}
            </button>
          </p>
        ) : sessions.data.sessions.length === 0 ? (
          <p className="sb-empty sb-label">{t.historyEmpty}</p>
        ) : (
          <ul className="sb-list">
            {sessions.data.sessions.map((s) => (
              <li key={s.id}>
                <a
                  href={`#/s/${encodeURIComponent(s.id)}`}
                  className={`sb-item ${s.id === current ? "is-current" : ""}`}
                  aria-current={s.id === current ? "page" : undefined}
                  title={s.prompt}
                >
                  <span className={`sb-dot phase-dot-${s.phase}`} aria-hidden />
                  <span className="sb-item-main sb-label">
                    <span className="sb-prompt">{s.prompt}</span>
                    <span className="sb-meta">
                      {t.phaseName[s.phase] ?? s.phase} · {t.ago(Math.max(0, Math.round((now - Date.parse(s.updatedAt)) / 60000)))}
                    </span>
                  </span>
                </a>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="sb-foot">
        <PrefsControls />
      </div>
    </aside>
  );
}
