import { History } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { useHealth } from "../api";
import { navigate } from "../App";
import { THEMES, usePrefs } from "../prefs";
import { Segmented } from "./ui";

function LogoMark({ size = 26 }: { size?: number }) {
  return (
    <svg viewBox="0 0 32 32" width={size} height={size} aria-hidden className="logo-mark">
      <defs>
        <linearGradient id="lm-face" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" style={{ stopColor: "var(--logo-a)" }} />
          <stop offset="0.5" style={{ stopColor: "var(--logo-m)" }} />
          <stop offset="1" style={{ stopColor: "var(--logo-b)" }} />
        </linearGradient>
      </defs>
      <rect width="32" height="32" rx="9" fill="url(#lm-face)" />
      <path d="M9 11.5 16 7.5l7 4v9l-7 4-7-4z" fill="none" stroke="var(--logo-ink)" strokeWidth="2" strokeLinejoin="round" />
      <path d="M9 11.5 16 15.5l7-4M16 15.5v9" fill="none" stroke="var(--logo-ink)" strokeWidth="2" strokeLinejoin="round" opacity=".7" />
    </svg>
  );
}

function Logo() {
  const { t } = usePrefs();
  return (
    <button type="button" className="logo" onClick={() => navigate(null)} title={t.newSession}>
      <LogoMark />
      <span className="logo-text">
        <strong>{t.appName}</strong>
        <span>{t.appNameLocal}</span>
      </span>
    </button>
  );
}

export function ModelBadge({ model }: { model?: string }) {
  const { t } = usePrefs();
  const health = useHealth();
  const status = health.isPending ? "pending" : health.data?.ok ? "ok" : "err";
  const label = model ?? health.data?.model ?? (status === "pending" ? t.checking : t.offline);
  return (
    <span className="chip model-badge" title={status === "ok" ? t.online : status === "err" ? t.offline : t.checking}>
      <span className="spark" aria-hidden />
      <span className="mono">{label}</span>
      <span className={`dot dot-${status}`} aria-hidden />
    </span>
  );
}

// Themes and language live in one small popover so the top bar stays a single quiet line.
export function AppearanceMenu() {
  const { lang, setLang, theme, themeDef, setTheme, t } = usePrefs();
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const onDown = (e: PointerEvent) => !root.current?.contains(e.target as Node) && setOpen(false);
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("pointerdown", onDown);
    window.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("pointerdown", onDown);
      window.removeEventListener("keydown", onKey);
    };
  }, [open]);
  return (
    <div className="appearance" ref={root}>
      <button
        type="button"
        className="appearance-btn"
        aria-haspopup="true"
        aria-expanded={open}
        aria-label={`${t.appearance}: ${t.themeNames[theme]}`}
        title={t.appearance}
        onClick={() => setOpen((o) => !o)}
      >
        <span className="theme-swatch" data-look={theme} style={{ background: themeDef.swatch[0], color: themeDef.swatch[1] }} aria-hidden>
          Aa
        </span>
      </button>
      {open && (
        <div className="appearance-pop" role="group" aria-label={t.appearance}>
          <span className="theme-caption" aria-hidden>
            {t.themeNames[theme]} · {themeDef.font}
          </span>
          <div className="theme-swatches" role="radiogroup" aria-label={t.theme}>
            {THEMES.map((th) => (
              <button
                key={th.id}
                type="button"
                role="radio"
                aria-checked={th.id === theme}
                aria-label={`${t.themeNames[th.id]} · ${th.font}`}
                title={`${t.themeNames[th.id]} · ${th.font}`}
                className="theme-swatch"
                data-look={th.id}
                style={{ background: th.swatch[0], color: th.swatch[1] }}
                onClick={() => setTheme(th.id)}
              >
                <span aria-hidden>Aa</span>
              </button>
            ))}
          </div>
          <Segmented
            label={t.language}
            value={lang}
            onChange={setLang}
            options={[
              { value: "zh", label: "中文" },
              { value: "en", label: "English" },
            ]}
          />
        </div>
      )}
    </div>
  );
}

export function HistoryButton({ onClick }: { onClick: () => void }) {
  const { t } = usePrefs();
  return (
    <button type="button" className="pill pill-outline" aria-controls="history-drawer" onClick={onClick}>
      <History size={14} aria-hidden />
      <span className="pill-label">{t.history}</span>
    </button>
  );
}

// Thin bar: wordmark on the left, page navigation in the middle, pills on the right.
export function TopBar({ center, children }: { center?: ReactNode; children?: ReactNode }) {
  return (
    <header className="topbar">
      <Logo />
      <div className="topbar-center">{center}</div>
      <div className="topbar-actions">{children}</div>
    </header>
  );
}
