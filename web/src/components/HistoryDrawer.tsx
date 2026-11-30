import { Plus, TriangleAlert, X } from "lucide-react";
import { useEffect } from "react";
import { useSessions } from "../api";
import { navigate } from "../App";
import { usePrefs } from "../prefs";
import { useNow } from "./ui";

// Session history slides in over the scene from the masthead's "history" link.
export function HistoryDrawer({ open, current, onClose }: { open: boolean; current: string | null; onClose: () => void }) {
  const { t } = usePrefs();
  const sessions = useSessions();
  const now = useNow();

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  return (
    <>
      <div className={`drawer-scrim ${open ? "is-open" : ""}`} onClick={onClose} aria-hidden />
      <aside id="history-drawer" className={`drawer ${open ? "is-open" : ""}`} aria-label={t.history} inert={!open}>
        <div className="drawer-head">
          <h2 className="sb-title">{t.history}</h2>
          <button type="button" className="icon-btn" onClick={onClose} aria-label={t.close}>
            <X size={16} />
          </button>
        </div>

        <button type="button" className={`sb-new ${current === null ? "is-current" : ""}`} onClick={() => navigate(null)}>
          <Plus size={15} aria-hidden />
          <span>{t.newSession}</span>
        </button>

        <div className="sb-section">
          {sessions.isPending ? (
            <ul className="sb-list">
              {[0, 1, 2].map((i) => (
                <li key={i} className="skeleton-row sb-skel" />
              ))}
            </ul>
          ) : sessions.isError ? (
            <p className="sb-empty">
              <TriangleAlert size={13} aria-hidden /> {t.historyError}{" "}
              <button type="button" className="link" onClick={() => sessions.refetch()}>
                {t.retry}
              </button>
            </p>
          ) : sessions.data.sessions.length === 0 ? (
            <p className="sb-empty">{t.historyEmpty}</p>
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
                    <span className="sb-item-main">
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
      </aside>
    </>
  );
}
