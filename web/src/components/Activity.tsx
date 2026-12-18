import { ArrowUp, Bot, ChevronRight, ChevronUp, CircleCheck, MessageSquareText, SendHorizontal, Terminal, User, Wrench } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { MAX_IMAGES_PER_SESSION, type ImageUpload, type SessionState, type TranscriptEntry } from "@contract/api";
import { imageUrl, type LiveTool } from "../api";
import { usePrefs } from "../prefs";
import { AttachButton, ImageTray, useImageDrafts, useImageDrop } from "./Images";
import { Spinner } from "./ui";
import { HubProgress } from "./DrawingReview";

function time(iso: string) {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "" : d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false });
}

function ExecutionHistory({ entries }: { entries: TranscriptEntry[] }) {
  const { t } = usePrefs();
  const checkOnly = entries.every(entry => entry.tool === "check");
  return (
    <details className="execution-history">
      <summary>
        <ChevronRight size={14} aria-hidden />
        {checkOnly ? t.checkRuns(entries.length) : t.executionSteps(entries.length)}
      </summary>
      <ol>
        {entries.map((entry, i) => (
          <li key={i}>
            <time className="num" dateTime={entry.at}>{time(entry.at)}</time>
            <strong>{t.phases[entry.tool ?? ""] ?? entry.tool}</strong>
            <p>{entry.text}</p>
          </li>
        ))}
      </ol>
    </details>
  );
}

function ExecutionResult({ state, onReview }: { state: SessionState; onReview: () => void }) {
  const { t } = usePrefs();
  const { build, phase, hubProgress } = state;
  if (state.running) {
    if (hubProgress && (phase === "build" || phase === "check")) return <HubProgress key={hubProgress.startedAt} progress={hubProgress} />;
    return <div className="execution-running" role="status"><Spinner size={14} />{t.phaseName[phase]}</div>;
  }
  if (phase !== "done" || !build?.checks.length || !build.revisionId || build.revisionId !== state.head) return null;
  const counts = { pass: 0, fail: 0, warn: 0, not_checked: 0, info: 0 };
  for (const check of build.checks) counts[check.readback?.status ?? check.status]++;
  const labels = { pass: t.pass, fail: t.fail, warn: t.warn, not_checked: t.unchecked, info: t.referenceOnly };
  return <div className="execution-result">
    <strong className={counts.fail ? "ck-fail" : undefined}>{counts.fail ? t.failedChecks(counts.fail) : t.noFailedChecks}</strong>
    <span className="muted num">{build.revisionId}{hubProgress?.elapsedMs != null && ` · ${(hubProgress.elapsedMs / 1000).toFixed(1)} s`}</span>
    <div className="execution-counts num">{(Object.keys(labels) as (keyof typeof labels)[]).map(key => counts[key] > 0 && <span key={key}>{labels[key]} {counts[key]}</span>)}</div>
    <button type="button" className="link" onClick={onReview}>{t.reviewChecks}<ChevronRight size={14} aria-hidden /></button>
  </div>;
}

export function Activity({
  state,
  onReview,
  liveText,
  liveTools,
  onSend,
  onAddImages,
  onOpenImage,
  sending,
}: {
  state: SessionState;
  onReview: () => void;
  liveText: string;
  liveTools: LiveTool[];
  onSend: (text: string) => void;
  onAddImages: (body: { images: ImageUpload[]; text?: string }) => Promise<unknown>;
  onOpenImage: (id: string) => void;
  sending: boolean;
}) {
  const { t, theme } = usePrefs();
  const { id: sessionId, model, images, transcript, running } = state;
  const [expanded, setExpanded] = useState<boolean>();
  const ade = theme.startsWith("industrial");
  const open = expanded ?? ade;
  const [msg, setMsg] = useState("");
  const drafts = useImageDrafts(MAX_IMAGES_PER_SESSION - images.length);
  const drop = useImageDrop((files) => {
    setExpanded(true);
    void drafts.add(files);
  }, running);
  const byId = new Map(images.map((i) => [i.id, i]));
  const scroller = useRef<HTMLDivElement>(null);
  const activeTools = liveTools.filter((x) => x.status === "start");
  const last = liveText
    ? { icon: <Bot size={13} aria-hidden />, text: liveText }
    : activeTools.length
      ? { icon: <Spinner size={12} />, text: `${activeTools[activeTools.length - 1].name} · ${t.toolRunning}` }
      : transcript.length
        ? { icon: transcript[transcript.length - 1].role === "tool" ? <Wrench size={13} aria-hidden /> : <Bot size={13} aria-hidden />, text: transcript[transcript.length - 1].text }
        : null;

  useEffect(() => {
    const el = scroller.current;
    if (el && open) el.scrollTop = el.scrollHeight;
  }, [open, transcript.length, liveText, liveTools.length, running]);

  return (
    <section className={`activity ${open ? "is-open" : ""} ${running ? "is-running" : ""} ${drop.dragging ? "is-dropping" : ""}`} aria-label={t.activity} data-drop-label={t.dropImages} {...drop.handlers}>
      <button type="button" className="activity-bar" aria-expanded={open} aria-controls="activity-body" onClick={() => setExpanded(!open)}>
        {ade ? <MessageSquareText size={16} aria-hidden /> : <Terminal size={14} aria-hidden />}
        <strong>{ade ? t.conversation : t.activity}</strong>
        {!ade && <span className="count-pill num">{transcript.length}</span>}
        {running && <span className="live-dot" aria-hidden />}
        {!open && last && (
          <span className="activity-last">
            {last.icon}
            <span>{last.text}</span>
          </span>
        )}
        <ChevronUp size={15} className="activity-chevron" aria-hidden />
      </button>
      <div id="activity-body" className="activity-body" hidden={!open}>
        <div className="activity-log" ref={scroller}>
          {transcript.length === 0 && !liveText && <p className="muted">{t.activityEmpty}</p>}
          {transcript.map((e, i) => {
            if (ade && e.role === "tool") {
              if (transcript[i - 1]?.role === "tool") return null;
              let end = i + 1;
              while (transcript[end]?.role === "tool") end++;
              return <ExecutionHistory key={i} entries={transcript.slice(i, end)} />;
            }
            return <div key={i} className={`log log-${e.role}`}>
              <time dateTime={e.at} className="log-time num">{time(e.at)}</time>
              <span className="log-icon">
                {e.role === "user" ? <User size={13} aria-hidden /> : e.role === "tool" ? <CircleCheck size={13} aria-hidden /> : <Bot size={15} aria-hidden />}
                {ade && e.role === "assistant" && "ForgeSpec"}
              </span>
              <span className="log-text">
                {e.role === "tool" && <span className="mono tool-name">{e.tool}</span>}
                {e.role === "user" && <span className="log-who">{t.you}</span>}
                {e.text}
                {e.images?.length ? (
                  <span className="log-images">
                    {e.images.map((id) => (
                      <button key={id} type="button" className="log-thumb" aria-label={t.openImage(byId.get(id)?.name ?? id)} title={byId.get(id)?.name} onClick={() => onOpenImage(id)}>
                        <img src={imageUrl(sessionId, id)} alt="" loading="lazy" />
                      </button>
                    ))}
                  </span>
                ) : null}
              </span>
            </div>;
          })}
          {liveTools.map((x, i) => (
            <div key={`lt${i}`} className="log log-tool log-live">
              <span className="log-time num">{time(new Date(x.at).toISOString())}</span>
              <span className="log-icon">{x.status === "start" ? <Spinner size={12} /> : <CircleCheck size={13} aria-hidden />}</span>
              <span className="log-text">
                <span className="mono tool-name">{ade ? t.phases[x.name] ?? x.name : x.name}</span>
                {x.status === "start" ? t.toolRunning : x.summary}
              </span>
            </div>
          ))}
          {liveText && (
            <div className="log log-assistant log-live">
              <span className="log-time" />
              <span className="log-icon">
                <Bot size={13} aria-hidden />
              </span>
              <span className="log-text">
                {liveText}
                <span className="caret" aria-hidden />
              </span>
            </div>
          )}
          {ade && !activeTools.length && <ExecutionResult state={state} onReview={onReview} />}
        </div>
        <ImageTray images={drafts} compact />
        <form
          className="activity-input"
          onSubmit={(e) => {
            e.preventDefault();
            if (running || sending) return;
            const v = msg.trim();
            if (drafts.drafts.length) {
              onAddImages({ images: drafts.uploads(), ...(v ? { text: v } : {}) }).then(
                () => {
                  drafts.clear();
                  setMsg("");
                },
                () => undefined, // the caller shows the error; keep the drafts for another try
              );
              return;
            }
            if (!v) return;
            onSend(v);
            setMsg("");
          }}
        >
          {ade && <textarea rows={2} value={msg} onChange={e => setMsg(e.target.value)} placeholder={t.followUp} disabled={running || sending} aria-label={t.followUp}
            onKeyDown={e => {
              if (e.key !== "Enter" || e.shiftKey || e.nativeEvent.isComposing || e.nativeEvent.keyCode === 229) return;
              e.preventDefault();
              e.currentTarget.form?.requestSubmit();
            }} />}
          <AttachButton size="sm" onFiles={drafts.add} disabled={running || sending} />
          {ade ? <span className="composer-model" title={model}>{model}</span> :
            <input value={msg} onChange={(e) => setMsg(e.target.value)} placeholder={t.messagePlaceholder} disabled={running} aria-label={t.messagePlaceholder} />}
          <button type="submit" className="btn btn-sm" aria-label={t.send} title={ade ? t.sendHint : undefined} disabled={running || sending || (!msg.trim() && !drafts.drafts.length)}>
            {ade ? (sending ? <Spinner size={15} /> : <ArrowUp size={18} aria-hidden />) : <><SendHorizontal size={13} aria-hidden /> {t.send}</>}
          </button>
        </form>
      </div>
    </section>
  );
}
