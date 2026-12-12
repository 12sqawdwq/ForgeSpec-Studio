import { Lock, Pencil, SlidersHorizontal } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { DesignSpec, Gap, Param, PartDef, Question } from "@contract/api";
import { usePrefs } from "../prefs";
import { flatInstances } from "../tree";
import { ASSEMBLY } from "./AssemblyTree";
import { Empty, KindBadge, PanelHeader, SourceTag, Spinner, Tip } from "./ui";

export function formatValue(p: Param) {
  if (p.value === null || p.value === "") return "—";
  if (typeof p.value === "number") return Number.isInteger(p.value) ? String(p.value) : String(+p.value.toFixed(3));
  return p.value;
}

function ValueCell({
  param,
  editable,
  saving,
  onSave,
}: {
  param: Param;
  editable: boolean;
  saving: boolean;
  onSave: (v: number | string) => void;
}) {
  const { t } = usePrefs();
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const numeric = Boolean(param.unit) || typeof param.value === "number";

  useEffect(() => {
    if (editing) input.current?.select();
  }, [editing]);

  const text = formatValue(param);
  if (saving) {
    return (
      <span className="val-saving">
        <Spinner size={12} /> {t.saving}
      </span>
    );
  }
  if (!editable) {
    return (
      <span className={`val ${param.value === null ? "val-missing" : ""}`}>
        {text}
        {param.unit && param.value !== null && <span className="unit">{param.unit}</span>}
      </span>
    );
  }
  if (!editing) {
    return (
      <button
        type="button"
        className={`val val-edit ${param.value === null ? "val-missing" : ""}`}
        title={t.editHint}
        aria-label={`${param.label}: ${text}${param.unit ?? ""}. ${t.editHint}`}
        onClick={() => {
          setDraft(param.value === null ? "" : String(param.value));
          setEditing(true);
        }}
      >
        {text}
        {param.unit && param.value !== null && <span className="unit">{param.unit}</span>}
        <Pencil size={11} className="val-pencil" aria-hidden />
      </button>
    );
  }
  const commit = () => {
    const v = draft.trim();
    setEditing(false);
    if (!v || v === String(param.value)) return;
    if (numeric) {
      const n = Number(v);
      if (!Number.isFinite(n)) return;
      onSave(n);
    } else onSave(v);
  };
  return (
    <span className="val-input-wrap">
      <input
        ref={input}
        className="val-input num"
        value={draft}
        inputMode={numeric ? "decimal" : "text"}
        aria-label={param.label}
        onChange={(e) => setDraft(e.target.value)}
        onBlur={commit}
        onKeyDown={(e) => {
          if (e.key === "Enter") commit();
          if (e.key === "Escape") {
            e.stopPropagation();
            setEditing(false);
          }
        }}
      />
      {param.unit && <span className="unit">{param.unit}</span>}
    </span>
  );
}

function ParamTable({
  part,
  gaps,
  questions,
  running,
  savingKey,
  onEdit,
  onGoToQuestion,
}: {
  part: PartDef;
  gaps: Gap[];
  questions: Question[];
  running: boolean;
  savingKey: string | null;
  onEdit: (name: string, value: number | string) => void;
  onGoToQuestion: (qid: string) => void;
}) {
  const { t } = usePrefs();
  const editable = part.kind === "custom" && !running;
  return (
    <table className="ptable">
      <thead className="sr-only">
        <tr>
          <th>{t.part}</th>
          <th>Value</th>
          <th>{t.source.user}</th>
        </tr>
      </thead>
      <tbody>
        {part.params.map((p) => {
          const gap = gaps.find((g) => g.partId === part.id && g.param === p.name);
          const q = gap && questions.find((x) => x.gapIds.includes(gap.id));
          const missing = p.source === "missing" || (p.required && p.value === null);
          return (
            <tr key={p.name} className={`prow ${missing ? "prow-missing" : ""}`} data-param={p.name}>
              <th scope="row">
                <span className="plabel">{p.label}</span>
                {p.required && <span className="req" title={t.required} aria-label={t.required}>*</span>}
              </th>
              <td className="pval num">
                {missing && q ? (
                  <button type="button" className="link link-sm" onClick={() => onGoToQuestion(q.id)}>
                    {t.answerIt}
                  </button>
                ) : (
                  <ValueCell
                    param={p}
                    editable={editable}
                    saving={savingKey === `${part.id}:${p.name}`}
                    onSave={(v) => onEdit(p.name, v)}
                  />
                )}
              </td>
              <td className="psrc">
                <Tip
                  tip={
                    <>
                      <strong>{t.source[p.source]}</strong>
                      <span className="mono">{p.rule ?? (missing && gap ? gap.message : t.noRule)}</span>
                    </>
                  }
                >
                  <SourceTag source={missing ? "missing" : p.source} />
                </Tip>
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

export function ParamPanel({
  design,
  onOpenImage,
  selected,
  gaps,
  questions,
  running,
  savingKey,
  onEdit,
  onSelect,
  onGoToQuestion,
}: {
  design: DesignSpec | null;
  onOpenImage: (id: string) => void;
  selected: string;
  gaps: Gap[];
  questions: Question[];
  running: boolean;
  savingKey: string | null;
  onEdit: (partId: string, name: string, value: number | string) => void;
  onSelect: (id: string) => void;
  onGoToQuestion: (qid: string) => void;
}) {
  const { t } = usePrefs();
  const flat = design ? flatInstances(design) : [];
  const inst = flat.find((i) => i.id === selected);
  const part = inst && design?.parts.find((p) => p.id === inst.partId);
  const imageId = part?.drawing?.imageId;
  const entries = design?.parts.every(p => p.drawing) ? design.parts.flatMap(p => {
    const copies = flat.filter(i => i.partId === p.id);
    return copies.length ? [{ ...copies[0], qty: copies.reduce((n, i) => n + i.qty, 0) }] : [];
  }) : flat;

  return (
    <div className="panel param-panel">
      <PanelHeader
        icon={<SlidersHorizontal size={15} aria-hidden />}
        title={t.params}
        extra={part?.kind === "standard" ? <Lock size={13} className="muted" aria-label={t.readOnlyStd} /> : null}
      />
      {!design ? (
        <div className="panel-body">
          {[0, 1, 2, 3, 4].map((i) => (
            <div key={i} className="skeleton-line" style={{ width: `${90 - i * 9}%` }} />
          ))}
          <Empty>{t.paramsWaiting}</Empty>
        </div>
      ) : selected === ASSEMBLY || !part || !inst ? (
        <div className="panel-body part-switch" key="asm">
          <div className="part-head">
            <div className="part-title">
              <h3>{design.assembly.name}</h3>
              <KindBadge kind="assembly" />
            </div>
            <p className="muted">{t.partsCount(design.parts.length, flat.reduce((n, i) => n + i.qty, 0))}</p>
          </div>
          <table className="ptable">
            <tbody>
              {entries.map((i) => {
                const p = design.parts.find((x) => x.id === i.partId);
                return (
                  <tr key={i.id} className="prow prow-link" onClick={() => onSelect(i.id)}>
                    <th scope="row">
                      <button type="button" className="link" onClick={() => onSelect(i.id)}>
                        {p?.name ?? i.partId}
                      </button>
                    </th>
                    <td className="pval num">×{i.qty}</td>
                    <td className="psrc">{p && <KindBadge kind={p.kind} />}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          {design.assembly.mates.length > 0 && (
            <>
              <h4 className="subhead">{t.mates}</h4>
              <ul className="mates">
                {design.assembly.mates.map((m) => (
                  <li key={m.id} className="mono">
                    {m.a.instanceId}.{m.a.interface} <span className="mate-type">{m.type}</span> {m.b.instanceId}.{m.b.interface}
                  </li>
                ))}
              </ul>
            </>
          )}
          {gaps.some((g) => !g.required) && (
            <>
              <h4 className="subhead">{t.gapsAssumption}</h4>
              <ul className="assumptions">
                {gaps
                  .filter((g) => !g.required)
                  .map((g) => (
                    <li key={g.id}>{g.message}</li>
                  ))}
              </ul>
            </>
          )}
        </div>
      ) : (
        <div className="panel-body part-switch" key={part.id}>
          <div className="part-head">
            <div className="part-title">
              <h3>{part.name}</h3>
              <KindBadge kind={part.kind} />
            </div>
            <dl className="part-meta">
              {part.standard && (
                <div>
                  <dt>{t.standard}</dt>
                  <dd className="mono">
                    {part.standard.standard} {part.standard.designation}
                    {part.standard.attributes &&
                      Object.values(part.standard.attributes).length > 0 &&
                      ` · ${Object.values(part.standard.attributes).join(" · ")}`}
                  </dd>
                </div>
              )}
              {part.function && (
                <div>
                  <dt>{t.partFunction}</dt>
                  <dd>{part.function}</dd>
                </div>
              )}
              {part.drawing ? <div>
                <dt>{t.sourceCode}</dt>
                <dd className="mono">{imageId ? (
                  <button type="button" className="link" onClick={() => onOpenImage(imageId)}>{part.drawing.code}</button>
                ) : part.drawing.code}</dd>
              </div> : <div>
                <dt>{t.family}</dt>
                <dd className="mono">{part.family}</dd>
              </div>}
              {(part.material || part.process) && (
                <div>
                  <dt>{t.material}</dt>
                  <dd>
                    {part.material}
                    {part.process && <span className="muted"> · {part.process}</span>}
                  </dd>
                </div>
              )}
            </dl>
          </div>
          {part.drawing?.simplified && <p className="small ck-warn">{t.simplified}</p>}
          {part.drawing && part.drawing.simplified === undefined && part.drawing.requirements.length > 0 && (
            <div className="readbacks">
              <h4 className="subhead">{t.dimensions(part.drawing.requirements.length)}</h4>
              <table className="ptable"><tbody>{part.drawing.requirements.map(row => (
                <tr key={row.id} className="prow"><th scope="row">{row.label}</th><td className="num">{row.text}</td></tr>
              ))}</tbody></table>
            </div>
          )}
          <ParamTable
            part={part}
            gaps={gaps}
            questions={questions}
            running={running}
            savingKey={savingKey}
            onEdit={(name, v) => onEdit(part.id, name, v)}
            onGoToQuestion={onGoToQuestion}
          />
          {part.interfaces.length > 0 && (
            <details className="interfaces">
              <summary>
                {t.interfaces} <span className="muted num">{part.interfaces.length}</span>
              </summary>
              <ul>
                {part.interfaces.map((i) => (
                  <li key={i.name}>
                    <span className="mono">{i.name}</span>
                    <span className="iface-type">{i.type}</span>
                    {i.value !== undefined && <span className="num">{Array.isArray(i.value) ? i.value.join(" × ") : i.value}</span>}
                    {i.rule && <span className="muted mono">{i.rule}</span>}
                  </li>
                ))}
              </ul>
            </details>
          )}
        </div>
      )}
    </div>
  );
}
