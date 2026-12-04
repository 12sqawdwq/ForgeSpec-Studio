import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowDown, ArrowRight } from "lucide-react";
import { useRef, useState } from "react";
import { MAX_IMAGES_PER_SESSION, type ImageUpload } from "@contract/api";
import { api, sessionKey } from "../api";
import { navigate } from "../App";
import { LIBRARY, LIBRARY_CATEGORIES, libraryImage, type LibraryCategory } from "../library";
import { usePrefs } from "../prefs";
import { AppearanceMenu, HistoryButton, ModelBadge, TopBar } from "./Header";
import { AttachButton, ImageTray, useImageDrafts, useImageDrop } from "./Images";
import { Spinner, toast } from "./ui";

export function StartScreen({ onOpenHistory }: { onOpenHistory: () => void }) {
  const { t, lang } = usePrefs();
  const [brief, setBrief] = useState("");
  const [filter, setFilter] = useState<LibraryCategory | "all">("all");
  const ref = useRef<HTMLTextAreaElement>(null);
  const libraryRef = useRef<HTMLElement>(null);
  const qc = useQueryClient();
  const images = useImageDrafts(MAX_IMAGES_PER_SESSION);
  const drop = useImageDrop(images.add);

  const create = useMutation({
    mutationFn: ({ prompt, images }: { prompt: string; images: ImageUpload[] }) => api.create(prompt, images),
    onSuccess: (state) => {
      qc.setQueryData(sessionKey(state.id), state);
      qc.invalidateQueries({ queryKey: ["sessions"] });
      navigate(state.id);
    },
    onError: (err) => toast(`${t.requestFailed}: ${err.message}`),
  });

  const submit = () => {
    const text = brief.trim();
    if ((text || images.drafts.length) && !create.isPending) create.mutate({ prompt: text, images: images.uploads() });
  };
  const fillBrief = (text: string) => {
    setBrief(text);
    ref.current?.focus({ preventScroll: true });
    ref.current?.closest(".start")?.scrollTo({ top: 0, behavior: "smooth" });
  };
  const browse = () => libraryRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });

  const items = LIBRARY.filter((it) => filter === "all" || it.category === filter);
  const cards = items.map((it) => (
    <li key={it.id}>
      <button type="button" className="lib-card" title={it.brief[lang]} onClick={() => fillBrief(it.brief[lang])}>
        <span className="lib-frame">
          <img src={libraryImage(it)} alt="" loading="lazy" width={386} height={270} />
        </span>
        <span className="lib-meta">
          <span className="lib-text">
            <strong>{it.title[lang]}</strong>
            <span>{t.libraryCategories[it.category]}</span>
          </span>
          <span className={`lib-badge lib-${it.kind}`}>{t.kindNames[it.kind]}</span>
        </span>
      </button>
    </li>
  ));

  return (
    <div className="start">
      <TopBar
        center={
          <nav className="topnav" aria-label={t.appName}>
            {import.meta.env.FORGESPEC_STUDIO && <a className="topnav-link" href="/studio/">{lang === "zh" ? "CAD 控制台" : "CAD console"}</a>}
            <button type="button" className="topnav-link" onClick={browse}>
              {t.libraryTitle}
            </button>
            <button type="button" className="topnav-link" onClick={onOpenHistory}>
              {t.history}
            </button>
          </nav>
        }
      >
        <AppearanceMenu />
        <HistoryButton onClick={onOpenHistory} />
        <button type="button" className="pill pill-solid" onClick={() => fillBrief("")}>
          {t.newSession}
        </button>
      </TopBar>

      <section className="hero">
        <div className="hero-head">
          <h1>{t.heroTitle}</h1>
          <p className="hero-sub">{t.heroSub}</p>
        </div>

        <form
          className={`composer ${create.isPending ? "is-busy" : ""} ${drop.dragging ? "is-dropping" : ""}`}
          data-drop-label={t.dropImages}
          {...drop.handlers}
          onSubmit={(e) => {
            e.preventDefault();
            submit();
          }}
        >
          <label htmlFor="brief" className="sr-only">
            {t.briefLabel}
          </label>
          <textarea
            id="brief"
            ref={ref}
            value={brief}
            autoFocus
            rows={3}
            placeholder={t.briefPlaceholder}
            onChange={(e) => setBrief(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
                e.preventDefault();
                submit();
              }
            }}
          />
          <ImageTray images={images} />
          <div className="composer-foot">
            <AttachButton onFiles={images.add} disabled={create.isPending} />
            <ModelBadge />
            <span className="hint">{t.shortcut}</span>
          </div>
        </form>

        <div className="hero-actions">
          <button type="button" className="pill pill-solid pill-lg" disabled={(!brief.trim() && !images.drafts.length) || create.isPending} onClick={submit}>
            {create.isPending ? <Spinner size={15} /> : null}
            {create.isPending ? t.starting : t.start}
            {!create.isPending && <ArrowRight size={16} aria-hidden />}
          </button>
          <button type="button" className="pill pill-outline pill-lg" onClick={browse}>
            {t.browseLibrary}
            <ArrowDown size={16} aria-hidden />
          </button>
        </div>
      </section>

      <section className="library" ref={libraryRef} aria-labelledby="library-title">
        <div className="section-head">
          <div>
            <p className="section-eyebrow">{t.libraryEyebrow(LIBRARY.length)}</p>
            <h2 id="library-title">{t.libraryTitle}</h2>
          </div>
          <p className="section-desc">{t.libraryDesc}</p>
        </div>
        <div className="chips" role="group" aria-label={t.libraryTitle}>
          {(["all", ...LIBRARY_CATEGORIES] as const).map((c) => (
            <button key={c} type="button" className="chip-filter" aria-pressed={filter === c} onClick={() => setFilter(c)}>
              {c === "all" ? t.libraryAll : t.libraryCategories[c]}
            </button>
          ))}
        </div>
        <ul className="lib-grid">{cards}</ul>
      </section>
    </div>
  );
}
