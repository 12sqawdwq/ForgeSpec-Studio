import { CheckCheck, CircleCheck, MessageCircleQuestion, Send, Star } from "lucide-react";
import { useState } from "react";
import type { DesignSpec, ImageRef, Question } from "@contract/api";
import { imageUrl } from "../api";
import { usePrefs } from "../prefs";
import { Spinner } from "./ui";

export function Questions({
  questions,
  images,
  sessionId,
  design,
  running,
  submitting,
  onSubmit,
  onFocusPart,
  onFocusSource,
  onOpenImage,
  hasRequiredGaps,
  built,
}: {
  questions: Question[];
  images: ImageRef[];
  sessionId: string;
  design: DesignSpec | null;
  running: boolean;
  submitting: boolean;
  onSubmit: (body: { answers: { questionId: string; value: string; note?: string }[]; acceptRecommended?: boolean }) => void;
  onOpenImage: (id: string) => void;
  onFocusPart: (partId: string) => void;
  onFocusSource: (id: string) => void;
  hasRequiredGaps: boolean;
  built: boolean;
}) {
  const { t } = usePrefs();
  const [draft, setDraft] = useState<Record<string, string>>({});
  const [otherOpen, setOtherOpen] = useState<Record<string, boolean>>({});
  const [otherText, setOtherText] = useState<Record<string, string>>({});
  const [notes, setNotes] = useState<Record<string, string>>({});

  if (!questions.length) {
    if (!design || running || hasRequiredGaps || built) return null;
    return (
      <div className="qdock qdock-done" role="status">
        <CircleCheck size={16} aria-hidden />
        <span>{t.questionsDone}</span>
      </div>
    );
  }

  const answered = questions.filter((q) => draft[q.id]);
  const answers = answered.map(q => ({ questionId: q.id, value: draft[q.id], note: notes[q.id] }));
  const disabled = running || submitting;
  const editing = questions.some(q => q.callout && otherOpen[q.id]);
  const choose = (q: Question, value: string) => {
    setDraft((d) => ({ ...d, [q.id]: value }));
    setOtherOpen((o) => ({ ...o, [q.id]: false }));
  };

  return (
    <section className="qdock" aria-labelledby="qdock-title">
      <div className="qdock-head">
        <MessageCircleQuestion size={16} aria-hidden />
        <h2 id="qdock-title">{t.questions}</h2>
        <span className="count-pill num">{t.questionsCount(questions.length)}</span>
        <div className="qdock-actions">
          <button
            type="button"
            className="btn btn-sm"
            disabled={disabled || editing || !questions.some((q) => q.options.some((o) => o.recommended))}
            onClick={() => onSubmit({ answers, acceptRecommended: true })}
          >
            <CheckCheck size={14} aria-hidden /> {t.acceptAll}
          </button>
          <button
            type="button"
            className="btn btn-sm btn-primary"
            disabled={disabled || editing || answered.length === 0}
            title={answered.length === 0 ? t.selectToAnswer : undefined}
            onClick={() => onSubmit({ answers })}
          >
            {submitting ? <Spinner size={13} /> : <Send size={13} aria-hidden />} {t.submitAnswers(answered.length)}
          </button>
        </div>
      </div>
      <div className="qcards">
        {questions.map((q, i) => {
          const part = design?.parts.find((p) => p.id === q.partId);
          const value = draft[q.id];
          const isOther = value !== undefined && !q.options.some((o) => o.value === value);
          return (
            <article
              key={q.id}
              id={`q-${q.id}`}
              className={`qcard ${value ? "qcard-answered" : ""}`}
              aria-labelledby={`q-${q.id}-text`}
              onFocus={() => {
                if (q.partId) onFocusPart(q.partId);
                if (q.regions?.length) onFocusSource(q.regions[0].imageId);
              }}
            >
              <header>
                <span className="qnum num">{i + 1}</span>
                {part && (
                  <button type="button" className="qpart" onClick={() => onFocusPart(part.id)}>
                    {part.name}
                  </button>
                )}
              </header>
              <h3 id={`q-${q.id}-text`}>{q.text}</h3>
              <p className="qwhy">{q.why}</p>
              {q.regions?.length ? <div className="qregions">
                {q.regions.map(({ imageId, box: [x, y, right, bottom] }) => {
                  const image = images.find((item) => item.id === imageId);
                  const size = image?.sheet ?? image?.observation;
                  if (!image || !size) return null;
                  const { width, height } = size;
                  const w = right - x, h = bottom - y;
                  const pad = Math.max(w, h) * 0.35;
                  const left = Math.max(0, x - pad), top = Math.max(0, y - pad);
                  const view = [left, top, Math.min(width, right + pad) - left, Math.min(height, bottom + pad) - top];
                  return <figure key={`${imageId}:${x}:${y}:${right}:${bottom}`} className={image.sheet ? "sheet-region" : undefined}>
                    <button type="button" aria-label={t.openImage(image.sheet?.number ?? image.name)} onClick={() => onOpenImage(imageId)}>
                    <svg viewBox={view.join(" ")} role="img" aria-label={`${image.name}: ${q.text}`}>
                      <image href={imageUrl(sessionId, imageId)} width={width} height={height} />
                      <rect x={x} y={y} width={w} height={h} fill="none" stroke="currentColor" strokeWidth="2" vectorEffect="non-scaling-stroke" />
                    </svg>
                    </button>
                    <figcaption title={image.name}>{image.role ? `${t.imageRoles[image.role]} · ` : ""}{image.sheet?.number ?? image.name}</figcaption>
                  </figure>;
                })}
              </div> : null}
              <div className="qopts" role="group" aria-label={q.text}>
                {q.options.map((o) => (
                  <button
                    key={o.value}
                    type="button"
                    className={`opt ${o.recommended ? "opt-rec" : ""} ${value === o.value ? "opt-on" : ""}`}
                    aria-pressed={value === o.value}
                    disabled={disabled}
                    onClick={() => choose(q, o.value)}
                  >
                    {o.label}
                    {o.recommended && (
                      <span className="rec-badge">
                        <Star size={10} aria-hidden /> {t.recommended}
                      </span>
                    )}
                  </button>
                ))}
                {q.allowOther && !otherOpen[q.id] && (
                  <button
                    type="button"
                    className={`opt opt-other ${isOther ? "opt-on" : ""}`}
                    aria-pressed={isOther}
                    disabled={disabled}
                    onClick={() => setOtherOpen((o) => ({ ...o, [q.id]: true }))}
                  >
                    {isOther ? value : q.callout ? t.editCallout : t.other}
                  </button>
                )}
              </div>
              {otherOpen[q.id] && (
                <form
                  className={q.callout ? "qother qdimension" : "qother"}
                  onSubmit={(e) => {
                    e.preventDefault();
                    const v = (otherText[q.id] ?? "").trim();
                    if (v) {
                      const note = new FormData(e.currentTarget).get("note");
                      if (q.callout) setNotes(n => ({ ...n, [q.id]: String(note ?? "").trim() }));
                      choose(q, v);
                    }
                  }}
                >
                  {q.callout && <label htmlFor={`answer-${q.id}`}>{t.callout}</label>}
                  <input
                    id={`answer-${q.id}`}
                    autoFocus
                    value={otherText[q.id] ?? ""}
                    placeholder={q.callout ?? t.otherPlaceholder}
                    aria-label={q.callout ? undefined : `${q.text} — ${t.other}`}
                    onChange={(e) => setOtherText((o) => ({ ...o, [q.id]: e.target.value }))}
                    onKeyDown={(e) => {
                      if (e.key === "Escape") setOtherOpen((o) => ({ ...o, [q.id]: false }));
                    }}
                  />
                  {q.callout && <label>{t.reviewNote}<input name="note" defaultValue={notes[q.id]} maxLength={300} /></label>}
                  <button type="submit" className="btn btn-sm" disabled={!(otherText[q.id] ?? "").trim()}>
                    {t.ok}
                  </button>
                </form>
              )}
              {isOther && !otherOpen[q.id] && notes[q.id] && <p className="qwhy">{notes[q.id]}</p>}
            </article>
          );
        })}
      </div>
    </section>
  );
}
