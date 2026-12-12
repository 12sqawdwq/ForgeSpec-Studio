import { Check, ChevronRight, FileText, ListChecks, ShieldCheck } from "lucide-react";
import { useEffect, useState } from "react";
import type { BuildResult, DesignSpec, PartDef, SessionState } from "@contract/api";
import { imageUrl } from "../api";
import { usePrefs } from "../prefs";
import { CheckIcon, PanelHeader } from "./ui";

const stages = {
  queued: ["等待几何服务", "Waiting for geometry service"],
  layout: ["生成法兰盘", "Building flange"],
  flange: ["生成内圈和双列钢球", "Building inner ring and ball rows"],
  rolling: ["生成外圈、保持架和密封件", "Building outer ring, cages and seals"],
  rings: ["装入螺栓并写出 STEP", "Fitting bolts and exporting STEP"],
  step: ["读回 STEP 装配", "Reading back STEP assembly"],
  readback: ["核对尺寸、轴向游隙和干涉", "Checking dimensions, play and interference"],
  done: ["构建和自检已完成", "Build and checks complete"],
};

export function HubProgress({ progress }: { progress: NonNullable<SessionState["hubProgress"]> }) {
  const { lang } = usePrefs();
  const { stage, startedAt, elapsedMs } = progress;
  const [now, setNow] = useState(Date.now);
  const [hidden, setHidden] = useState(false);
  useEffect(() => {
    if (elapsedMs !== undefined) {
      const timeout = window.setTimeout(() => setHidden(true), 3000);
      return () => clearTimeout(timeout);
    }
    const timer = window.setInterval(() => setNow(Date.now()), 250);
    return () => clearInterval(timer);
  }, [elapsedMs]);
  if (hidden) return null;
  const elapsed = Math.max(0, elapsedMs ?? now - startedAt);
  const milestones = Object.keys(stages).filter(key => key !== "queued");
  const completed = Math.max(0, milestones.indexOf(stage));
  const total = milestones.length - 1;
  const zh = lang === "zh";
  return (
    <div className="hub-progress" data-stage={stage}>
      <div><strong role="status">{stages[stage][zh ? 0 : 1]}</strong>
        <span className="muted">{(elapsed / 1000).toFixed(1)} s</span>
        <b>{Math.round(completed / total * 100)}%</b>
      </div>
      <progress value={completed} max={total} aria-label={zh ? "已完成阶段" : "Completed stages"} />
      <small className="muted">{zh ? `已完成 ${completed} / ${total} 个阶段` : `${completed} / ${total} stages complete`}</small>
    </div>
  );
}

interface Selection {
  design: DesignSpec;
  part?: PartDef;
  onSelectPart: (id: string) => void;
}

export function DrawingPlan({ design, part, onSelectPart, sessionId }: Selection & { sessionId: string }) {
  const { t } = usePrefs();
  const instances = design.assembly.instances;
  return (
    <section className="drawing-plan" aria-label={t.breakdown}>
      <PanelHeader icon={<ListChecks size={17} />} title={t.breakdown}
        extra={<span className="muted small">{t.partsCount(design.parts.length, instances.reduce((n, i) => n + i.qty, 0))}</span>} />
      <div className="drawing-list">
        {design.parts.map(p => {
          const source = p.drawing!;
          const qty = instances.filter(i => i.partId === p.id).reduce((n, i) => n + i.qty, 0);
          return (
            <button type="button" key={p.id} aria-pressed={p === part} onClick={() => onSelectPart(p.id)}>
              {source.imageId ? <img src={imageUrl(sessionId, source.imageId)} alt="" /> : <FileText size={18} aria-hidden />}
              <span><strong>{p.name}</strong><small className="mono">{source.code}</small></span>
              <span className="num">× {qty}</span>
              <span className={source.standard || source.imageId ? "muted" : "ck-warn"}>
                {source.standard ? t.standard : source.imageId ? t.dimensions(source.requirements.length) : t.noSheet}
              </span>
              <ChevronRight size={15} aria-hidden />
            </button>
          );
        })}
      </div>
    </section>
  );
}

export function DrawingReview({ design, part, onSelectPart, build, buildLabel }: Selection & { build: BuildResult; buildLabel: string }) {
  const { t } = usePrefs();
  const [seen, setSeen] = useState<string[]>([]);
  const [showAll, setShowAll] = useState(false);
  const active = showAll ? undefined : part;
  const rows = build.checks.filter(c => !active || c.partId === active.id || c.status === "fail");
  const rank = { fail: 0, pass: 1, warn: 2 };
  rows.sort((a, b) => rank[a.status] - rank[b.status]);
  const viewed = part && seen.includes(part.id);
  const next = design.parts[(design.parts.findIndex(p => p.id === part?.id) + 1) % design.parts.length];
  return (
    <section className="panel drawing-review" aria-label={t.reviewPart}>
      <PanelHeader icon={<ShieldCheck size={15} />} title={`${t.reviewPart} · ${buildLabel}`}
        extra={<span className="small muted">{t.seen} {seen.length} / {design.parts.length}</span>} />
      <div className="panel-body">
        <div className="review-counts">
          {(["pass", "fail", "not_checked", "info"] as const).map(status => (
            <span key={status} className={status === "fail" && rows.some(c => c.status === "fail") ? "ck-fail" : ""}>
              {status === "info" ? t.referenceOnly : status === "not_checked" ? t.unchecked : t[status]} <b>{rows.filter(c => c.readback?.status === status).length}</b>
            </span>
          ))}
        </div>
        {part && <div className="review-actions">
          <button type="button" className="link" onClick={() => setShowAll(!showAll)}>{showAll ? t.reviewPart : t.allChecks}</button>
          {active && <button type="button" className="btn btn-sm" aria-pressed={viewed} title={t.reviewHint}
            onClick={() => setSeen(viewed ? seen.filter(id => id !== part.id) : [...seen, part.id])}>
            {viewed && <Check size={14} />} {viewed ? t.seen : t.markSeen}
          </button>}
          <button type="button" className="btn btn-sm" onClick={() => { setShowAll(false); onSelectPart(next.id); }}>{t.nextPart} <ChevronRight size={14} /></button>
        </div>}
        <div key={active?.id ?? "all"} className="readbacks">
          <table className="ptable">
            <thead><tr><th>{t.drawingFile}</th><th>STEP</th><th>{t.checks}</th></tr></thead>
            <tbody>{rows.map(c => {
              const r = c.readback!;
              const label = r.status === "info" ? t.referenceOnly : r.status === "not_checked" ? t.unchecked : t[r.status];
              return <tr key={c.id} className={`prow ck-row-${c.status}`}>
                <th scope="row">{(!active || c.partId !== active.id) && <small>{design.parts.find(p => p.id === c.partId)?.name ?? t.scopeAssembly}</small>}{r.target}</th>
                <td className="num">{r.measured}</td>
                <td className={`ck-${c.status}`}><span title={label}>{c.status === "warn" ? label : <CheckIcon status={c.status} />}</span></td>
              </tr>;
            })}</tbody>
          </table>
        </div>
        <p className="muted small">{build.signOff ? t.signedOff : t.notSignedOff} · {t.reviewHint}</p>
      </div>
    </section>
  );
}
