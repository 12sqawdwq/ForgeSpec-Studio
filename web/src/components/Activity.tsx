import { Bot, ChevronUp, CircleCheck, SendHorizontal, Terminal, User, Wrench } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { MAX_IMAGES_PER_SESSION, type ImageRef, type ImageUpload, type TranscriptEntry } from "@contract/api";
import { imageUrl, type LiveTool } from "../api";
import { usePrefs } from "../prefs";
import { AttachButton, ImageTray, useImageDrafts, useImageDrop } from "./Images";
import { Spinner } from "./ui";

function time(iso: string) {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "" : d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false });
}

export function Activity({
  sessionId,
  images,
  transcript,
  liveText,
  liveTools,
  running,
  onSend,
  onAddImages,
  onOpenImage,
  sending,
}: {
  sessionId: string;
  images: ImageRef[];
  transcript: TranscriptEntry[];
  liveText: string;
  liveTools: LiveTool[];
  running: boolean;
  onSend: (text: string) => void;
  onAddImages: (body: { images: ImageUpload[]; text?: string }) => Promise<unknown>;
  onOpenImage: (id: string) => void;
  sending: boolean;
}) {
  const { t } = usePrefs();
  const [open, setOpen] = useState(false);
  const [msg, setMsg] = useState("");
  const drafts = useImageDrafts(MAX_IMAGES_PER_SESSION - images.length);
  const drop = useImageDrop((files) => {
    setOpen(true);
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
  }, [open, transcript.length, liveText, liveTools.length]);

  return (
    <section className={`activity ${open ? "is-open" : ""} ${running ? "is-running" : ""} ${drop.dragging ? "is-dropping" : ""}`} aria-label={t.activity} data-drop-label={t.dropImages} {...drop.handlers}>
      <button type="button" className="activity-bar" aria-expanded={open} aria-controls="activity-body" onClick={() => setOpen((o) => !o)}>
        <Terminal size={14} aria-hidden />
        <strong>{t.activity}</strong>
        <span className="count-pill num">{transcript.length}</span>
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
          {transcript.map((e, i) => (
            <div key={i} className={`log log-${e.role}`}>
              <span className="log-time num">{time(e.at)}</span>
              <span className="log-icon">
                {e.role === "user" ? <User size={13} aria-hidden /> : e.role === "tool" ? <CircleCheck size={13} aria-hidden /> : <Bot size={13} aria-hidden />}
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
            </div>
          ))}
          {liveTools.map((x, i) => (
            <div key={`lt${i}`} className="log log-tool log-live">
              <span className="log-time num">{time(new Date(x.at).toISOString())}</span>
              <span className="log-icon">{x.status === "start" ? <Spinner size={12} /> : <CircleCheck size={13} aria-hidden />}</span>
              <span className="log-text">
                <span className="mono tool-name">{x.name}</span>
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
        </div>
        <ImageTray images={drafts} compact />
        <form
          className="activity-input"
          onSubmit={(e) => {
            e.preventDefault();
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
          <AttachButton size="sm" onFiles={drafts.add} disabled={running} />
          <input value={msg} onChange={(e) => setMsg(e.target.value)} placeholder={t.messagePlaceholder} disabled={running} aria-label={t.messagePlaceholder} />
          <button type="submit" className="btn btn-sm" disabled={running || sending || (!msg.trim() && !drafts.drafts.length)}>
            <SendHorizontal size={13} aria-hidden /> {t.send}
          </button>
        </form>
      </div>
    </section>
  );
}
