import { AlertTriangle, CheckCircle2, Info, Loader2, X, XCircle } from "lucide-react";
import { useEffect, useId, useState, useSyncExternalStore, type ReactNode } from "react";
import type { Check, ParamSource } from "@contract/api";
import { usePrefs } from "../prefs";

export function Spinner({ size = 14 }: { size?: number }) {
  return <Loader2 className="spin" size={size} aria-hidden />;
}

export function SourceTag({ source }: { source: ParamSource }) {
  const { t } = usePrefs();
  return (
    <span className={`src-tag src-${source}`} data-source={source}>
      {t.source[source]}
    </span>
  );
}

export function KindBadge({ kind }: { kind: "standard" | "custom" | "assembly" }) {
  const { t } = usePrefs();
  const label = kind === "standard" ? t.standard : kind === "custom" ? t.custom : t.asm;
  return <span className={`kind kind-${kind}`}>{label}</span>;
}

export function CheckIcon({ status, size = 15 }: { status: Check["status"]; size?: number }) {
  if (status === "pass") return <CheckCircle2 size={size} className="ck-pass" aria-hidden />;
  if (status === "warn") return <AlertTriangle size={size} className="ck-warn" aria-hidden />;
  return <XCircle size={size} className="ck-fail" aria-hidden />;
}

// A hover/focus tooltip. The trigger stays keyboard-focusable and describes itself with the tip.
export function Tip({ tip, children, className }: { tip: ReactNode; children: ReactNode; className?: string }) {
  const id = useId();
  if (!tip) return <>{children}</>;
  return (
    <span className={`tip-wrap ${className ?? ""}`} tabIndex={0} aria-describedby={id}>
      {children}
      <span role="tooltip" id={id} className="tip">
        {tip}
      </span>
    </span>
  );
}

export function Segmented<T extends string>({
  value,
  options,
  onChange,
  label,
}: {
  value: T;
  options: { value: T; label: ReactNode; title?: string }[];
  onChange: (v: T) => void;
  label: string;
}) {
  return (
    <div className="segmented" role="group" aria-label={label}>
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          title={o.title}
          aria-pressed={o.value === value}
          className={o.value === value ? "active" : ""}
          onClick={() => onChange(o.value)}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function PanelHeader({ title, extra, icon }: { title: ReactNode; extra?: ReactNode; icon?: ReactNode }) {
  return (
    <div className="panel-head">
      {icon}
      <h2>{title}</h2>
      {extra && <div className="panel-extra">{extra}</div>}
    </div>
  );
}

export function Empty({ icon, children }: { icon?: ReactNode; children: ReactNode }) {
  return (
    <div className="empty">
      {icon ?? <Info size={18} aria-hidden />}
      <p>{children}</p>
    </div>
  );
}

interface Toast {
  id: number;
  kind: "error" | "info";
  text: string;
}

let toasts: Toast[] = [];
let toastSeq = 0;
const listeners = new Set<() => void>();
const emit = () => listeners.forEach((l) => l());

export function toast(text: string, kind: Toast["kind"] = "error") {
  const id = ++toastSeq;
  toasts = [...toasts, { id, kind, text }];
  emit();
  setTimeout(() => dismiss(id), 6000);
}

function dismiss(id: number) {
  toasts = toasts.filter((t) => t.id !== id);
  emit();
}

export function Toasts() {
  const list = useSyncExternalStore(
    (cb) => {
      listeners.add(cb);
      return () => listeners.delete(cb);
    },
    () => toasts,
  );
  return (
    <div className="toasts" role="status" aria-live="polite">
      {list.map((t) => (
        <div key={t.id} className={`toast toast-${t.kind}`}>
          {t.kind === "error" ? <XCircle size={16} aria-hidden /> : <Info size={16} aria-hidden />}
          <span>{t.text}</span>
          <button type="button" className="icon-btn" aria-label="Dismiss" onClick={() => dismiss(t.id)}>
            <X size={14} />
          </button>
        </div>
      ))}
    </div>
  );
}

// Re-renders every minute so relative times stay fresh.
export function useNow(intervalMs = 60_000) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), intervalMs);
    return () => clearInterval(id);
  }, [intervalMs]);
  return now;
}
