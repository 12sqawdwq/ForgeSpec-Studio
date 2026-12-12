import { Download, ExternalLink, FileBox, FileCode2, FileJson2, PencilRuler, Shapes, ShieldCheck } from "lucide-react";
import type { BuildResult, Check, DesignSpec } from "@contract/api";
import { usePrefs } from "../prefs";
import { CheckIcon, Empty, PanelHeader, Spinner } from "./ui";

export function ChecksPanel({
  build,
  buildLabel,
  design,
  checking,
  onSelectPart,
}: {
  build: BuildResult | null;
  buildLabel: string;
  design: DesignSpec | null;
  checking: boolean;
  onSelectPart: (partId: string) => void;
}) {
  const { t } = usePrefs();
  const checks = build?.checks ?? [];
  const counts = { pass: 0, warn: 0, fail: 0 } as Record<Check["status"], number>;
  for (const c of checks) counts[c.status]++;

  const groups = new Map<string, Check[]>();
  for (const c of checks) {
    const key = c.scope === "assembly" ? "__asm" : (c.partId ?? "__part");
    groups.set(key, [...(groups.get(key) ?? []), c]);
  }
  const groupName = (key: string) =>
    key === "__asm" ? t.scopeAssembly : (design?.parts.find((p) => p.id === key)?.name ?? key);
  // Failures first so they are seen.
  const rank = { fail: 0, warn: 1, pass: 2 };

  return (
    <div className="panel checks-panel">
      <PanelHeader
        icon={<ShieldCheck size={15} aria-hidden />}
        title={[t.checks, buildLabel].filter(Boolean).join(" · ")}
        extra={
          checks.length > 0 && (
            <span className="ck-summary">
              {(["pass", "warn", "fail"] as const).map((s) => (
                <span key={s} className={`ck-count ck-${s}`} title={t[s]} data-status={s}>
                  <CheckIcon status={s} size={12} />
                  <span className="num">{counts[s]}</span>
                </span>
              ))}
            </span>
          )
        }
      />
      <div className="panel-body">
        {build?.revisionId && <p className="small muted">{build.signOff ? t.signedOff : t.notSignedOff}</p>}
        {checking && !checks.length ? (
          <div className="ck-loading">
            <Spinner /> {t.checksRunning}
          </div>
        ) : !checks.length ? (
          <Empty icon={<ShieldCheck size={18} aria-hidden />}>{t.checksEmpty}</Empty>
        ) : (
          <div className={`ck-groups ${checking ? "is-stale" : ""}`}>
            {[...groups.entries()].map(([key, list]) => (
              <div key={key} className="ck-group">
                <h4 className="subhead">
                  {design && key !== "__asm" && key !== "__part" ? (
                    <button type="button" className="link" onClick={() => onSelectPart(key)}>
                      {groupName(key)}
                    </button>
                  ) : (
                    groupName(key)
                  )}
                </h4>
                <ul>
                  {[...list]
                    .sort((a, b) => rank[a.status] - rank[b.status])
                    .map((c) => (
                      <li key={c.id} className={`ck ck-row-${c.status}`} data-status={c.status}>
                        <CheckIcon status={c.status} />
                        <span>{c.message}</span>
                      </li>
                    ))}
                </ul>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

export function Downloads({ build, buildLabel }: { build: BuildResult | null; buildLabel: string }) {
  const { t } = usePrefs();
  const files: { key: string; label: string; url?: string; icon: typeof FileBox }[] = [
    { key: "step", label: "STEP", url: build?.artifacts.step, icon: FileBox },
    { key: "glb", label: "GLB", url: build?.artifacts.glb, icon: Shapes },
    { key: "stl", label: "STL", url: build?.artifacts.stl, icon: Shapes },
    { key: "report", label: t.report, url: build?.artifacts.report, icon: FileJson2 },
    { key: "drawing", label: t.drawingFile, url: build?.artifacts.drawing, icon: PencilRuler },
  ];
  if (build?.artifacts.source) files.push({ key: "source", label: t.source_, url: build.artifacts.source, icon: FileCode2 });
  return (
    <div className="panel downloads-panel">
      <PanelHeader
        icon={<Download size={15} aria-hidden />}
        title={[t.downloads, buildLabel].filter(Boolean).join(" · ")}
        extra={build?.artifacts.step ? (
          <a className="btn btn-sm btn-primary" href={build.artifacts.step} download title={t.solidworksHint}>
            <ExternalLink size={14} aria-hidden />{t.openSolidworks}
          </a>
        ) : !build && <span className="muted small">{t.downloadsEmpty}</span>}
      />
      <div className="dl-grid">
        {files.map((f) =>
          f.url ? (
            <a key={f.key} className="dl" href={f.url} download data-artifact={f.key} aria-label={`${f.label} · ${buildLabel}`}>
              <f.icon size={15} aria-hidden />
              {f.label}
            </a>
          ) : (
            <span key={f.key} className="dl dl-off" aria-disabled>
              <f.icon size={15} aria-hidden />
              {f.label}
            </span>
          ),
        )}
      </div>
    </div>
  );
}
