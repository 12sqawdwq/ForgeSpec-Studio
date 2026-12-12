// Image input (drafts with roles, drag and drop, paste, file picker) and the session's image strip
// with a full view. Limits and the magic-byte check come from the contract.
import { ChevronLeft, ChevronRight, ImagePlus, X } from "lucide-react";
import { useEffect, useRef, useState, type ClipboardEvent, type DragEvent } from "react";
import {
  IMAGE_MIMES,
  IMAGE_ROLES,
  MAX_IMAGE_BYTES,
  MAX_IMAGES_PER_SESSION,
  sniffImageMime,
  type ImageMime,
  type ImageRef,
  type ImageRole,
  type ImageUpload,
  type Question,
} from "@contract/api";
import { imageUrl } from "../api";
import { usePrefs } from "../prefs";

const MB = MAX_IMAGE_BYTES / 1024 / 1024;

export interface ImageDraft {
  key: string;
  name: string;
  mime: ImageMime;
  bytes: number;
  data: string; // base64
  role?: ImageRole;
}

const readBase64 = (file: File) =>
  new Promise<string>((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => resolve(String(r.result).slice(String(r.result).indexOf(",") + 1));
    r.onerror = () => reject(r.error);
    r.readAsDataURL(file);
  });

export const formatBytes = (n: number) => (n < 1024 * 1024 ? `${Math.max(1, Math.round(n / 1024))} KB` : `${(n / 1024 / 1024).toFixed(1)} MB`);

/** Images picked for the next request; `room` is how many more the session takes. */
export function useImageDrafts(room: number) {
  const { t } = usePrefs();
  const [drafts, setDrafts] = useState<ImageDraft[]>([]);
  const [errors, setErrors] = useState<string[]>([]);
  const current = useRef(drafts);
  current.current = drafts;
  const seq = useRef(0);

  const add = async (files: File[]) => {
    const errs: string[] = [];
    const ok: ImageDraft[] = [];
    for (const f of files) {
      // The declared type is not trusted: the server checks the magic bytes too.
      const mime = sniffImageMime(new Uint8Array(await f.slice(0, 16).arrayBuffer()));
      if (!mime) errs.push(t.imageWrongType(f.name));
      else if (f.size > MAX_IMAGE_BYTES) errs.push(t.imageTooLarge(f.name, MB));
      else ok.push({ key: `d${seq.current++}`, name: f.name || `image-${seq.current}.${mime.split("/")[1]}`, mime, bytes: f.size, data: await readBase64(f) });
    }
    const free = Math.max(0, room - current.current.length);
    if (ok.length > free) errs.push(t.imageTooMany(MAX_IMAGES_PER_SESSION, ok.length - free));
    setErrors(errs);
    if (free) setDrafts((d) => [...d, ...ok.slice(0, free)]);
  };

  return {
    drafts,
    errors,
    add,
    remove: (key: string) => setDrafts((d) => d.filter((x) => x.key !== key)),
    setRole: (key: string, role?: ImageRole) => setDrafts((d) => d.map((x) => (x.key === key ? { ...x, role } : x))),
    clear: () => {
      setDrafts([]);
      setErrors([]);
    },
    uploads: (): ImageUpload[] => drafts.map((d) => ({ name: d.name, mime: d.mime, data: d.data, ...(d.role ? { role: d.role } : {}) })),
  };
}

export type ImageDrafts = ReturnType<typeof useImageDrafts>;

/** Drag-and-drop and paste handlers for a drop target; `dragging` is true while files hover it. */
export function useImageDrop(add: (files: File[]) => void, disabled = false) {
  const [dragging, setDragging] = useState(false);
  const depth = useRef(0);
  const hasFiles = (e: DragEvent) => e.dataTransfer.types.includes("Files");
  return {
    dragging,
    handlers: {
      onDragEnter: (e: DragEvent) => {
        if (disabled || !hasFiles(e)) return;
        e.preventDefault();
        depth.current += 1;
        setDragging(true);
      },
      onDragOver: (e: DragEvent) => {
        if (!disabled && hasFiles(e)) e.preventDefault();
      },
      onDragLeave: () => {
        depth.current = Math.max(0, depth.current - 1);
        if (!depth.current) setDragging(false);
      },
      onDrop: (e: DragEvent) => {
        depth.current = 0;
        setDragging(false);
        if (disabled || !e.dataTransfer.files.length) return;
        e.preventDefault();
        add([...e.dataTransfer.files]);
      },
      onPaste: (e: ClipboardEvent) => {
        if (disabled || !e.clipboardData.files.length) return;
        e.preventDefault();
        add([...e.clipboardData.files]);
      },
    },
  };
}

export function AttachButton({ onFiles, disabled, size = "md" }: { onFiles: (files: File[]) => void; disabled?: boolean; size?: "sm" | "md" }) {
  const { t } = usePrefs();
  const input = useRef<HTMLInputElement>(null);
  return (
    <>
      <button type="button" className={`icon-btn attach-btn attach-${size}`} title={`${t.attachImages}: ${t.imageHint(MAX_IMAGES_PER_SESSION, MB)}`} aria-label={t.attachImages} disabled={disabled} onClick={() => input.current?.click()}>
        <ImagePlus size={size === "sm" ? 15 : 17} aria-hidden />
      </button>
      <input
        ref={input}
        type="file"
        accept={IMAGE_MIMES.join(",")}
        multiple
        hidden
        data-testid="image-input"
        onChange={(e) => {
          onFiles([...(e.target.files ?? [])]);
          e.target.value = "";
        }}
      />
    </>
  );
}

/** Picked images with a role picker and remove buttons, plus the errors of the last pick. */
export function ImageTray({ images, compact }: { images: ImageDrafts; compact?: boolean }) {
  const { t } = usePrefs();
  if (!images.drafts.length && !images.errors.length) return null;
  return (
    <div className={`img-tray ${compact ? "is-compact" : ""}`}>
      {images.drafts.length > 0 && (
        <ul className="img-drafts" aria-label={t.images}>
          {images.drafts.map((d) => (
            <li key={d.key} className="img-draft" data-image={d.name}>
              <img src={`data:${d.mime};base64,${d.data}`} alt="" />
              <span className="img-draft-meta">
                <span className="img-name" title={d.name}>
                  {d.name}
                </span>
                <span className="img-size num">{formatBytes(d.bytes)}</span>
                <select
                  className="img-role"
                  aria-label={`${t.imageRole}: ${d.name}`}
                  value={d.role ?? ""}
                  onChange={(e) => images.setRole(d.key, (e.target.value || undefined) as ImageRole | undefined)}
                >
                  <option value="">{t.imageRoleNone}</option>
                  {IMAGE_ROLES.map((r) => (
                    <option key={r} value={r}>
                      {t.imageRoles[r]}
                    </option>
                  ))}
                </select>
              </span>
              <button type="button" className="img-remove" aria-label={t.removeImage(d.name)} title={t.removeImage(d.name)} onClick={() => images.remove(d.key)}>
                <X size={12} strokeWidth={2.5} aria-hidden />
              </button>
            </li>
          ))}
        </ul>
      )}
      {images.errors.length > 0 && (
        <ul className="img-errors" role="alert">
          {images.errors.map((e) => (
            <li key={e}>{e}</li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** The session's images as thumbnails; a click opens the full view. */
export function ImageStrip({ sessionId, images, onOpen }: { sessionId: string; images: ImageRef[]; onOpen: (id: string) => void }) {
  const { t } = usePrefs();
  if (!images.length) return null;
  return (
    <section className="img-strip" aria-label={t.images}>
      <p className="section-eyebrow">
        {t.images} · <span className="num">{images.length}</span>
      </p>
      <ul>
        {images.map((img) => (
          <li key={img.id}>
            <button type="button" className="img-thumb" data-image-id={img.id} aria-label={t.openImage(img.name)} title={img.name} onClick={() => onOpen(img.id)}>
              <img src={imageUrl(sessionId, img.id)} alt="" loading="lazy" />
              {img.role && <span className="img-role-tag">{t.imageRoles[img.role]}</span>}
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}

export function SourceImage({ sessionId, img, regions }: { sessionId: string; img: ImageRef; regions?: Question["regions"] }) {
  const size = img.sheet ?? img.observation;
  const marks = regions?.filter(r => r.imageId === img.id);
  if (!size || !marks?.length) return <img src={imageUrl(sessionId, img.id)} alt={img.name} />;
  return <svg className="marked-sheet" viewBox={`0 0 ${size.width} ${size.height}`} role="img" aria-label={img.name}>
    <image href={imageUrl(sessionId, img.id)} width={size.width} height={size.height} />
    {marks.map(({ box: [x, y, right, bottom] }, index) => <rect key={index} x={x} y={y} width={right-x} height={bottom-y} stroke="currentColor" strokeWidth="3" vectorEffect="non-scaling-stroke" fill="none" />)}
  </svg>;
}

export function ImageLightbox({ sessionId, images, id, onClose, onOpen, regions }: { sessionId: string; images: ImageRef[]; id: string; onClose: () => void; onOpen: (id: string) => void; regions?: Question["regions"] }) {
  const { t } = usePrefs();
  const i = images.findIndex((x) => x.id === id);
  const img = images[i];
  const closeRef = useRef<HTMLButtonElement>(null);
  const step = (d: number) => onOpen(images[(i + d + images.length) % images.length].id);

  useEffect(() => {
    closeRef.current?.focus();
  }, []);
  // Registered once, reading the latest props: a re-render during the keydown (the viewer also
  // handles Escape) would otherwise swap the listener mid-dispatch and the key would be lost.
  const latest = useRef({ step, onClose, many: images.length > 1 });
  latest.current = { step, onClose, many: images.length > 1 };
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const l = latest.current;
      if (e.key === "Escape") l.onClose();
      else if (e.key === "ArrowLeft" && l.many) l.step(-1);
      else if (e.key === "ArrowRight" && l.many) l.step(1);
      else return;
      // The full view is modal: these keys must not also reach the 3D viewer or the page.
      e.preventDefault();
      e.stopPropagation();
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, []);

  if (!img) return null;
  return (
    <div className="lightbox" role="dialog" aria-modal="true" aria-label={img.name} onClick={(e) => e.target === e.currentTarget && onClose()}>
      <figure className="lightbox-figure">
        <SourceImage sessionId={sessionId} img={img} regions={regions} />
        <figcaption>
          <strong>{img.sheet?.number ?? img.name}</strong>
          {img.role && <span className="img-role-tag">{t.imageRoles[img.role]}</span>}
          <span className="muted num">
            {img.mime.split("/")[1].toUpperCase()} · {formatBytes(img.bytes)}
          </span>
          <span className="muted num lightbox-count">
            {i + 1} / {images.length}
          </span>
        </figcaption>
      </figure>
      {images.length > 1 && (
        <>
          <button type="button" className="lightbox-nav lightbox-prev" aria-label={t.prevImage} onClick={() => step(-1)}>
            <ChevronLeft size={20} aria-hidden />
          </button>
          <button type="button" className="lightbox-nav lightbox-next" aria-label={t.nextImage} onClick={() => step(1)}>
            <ChevronRight size={20} aria-hidden />
          </button>
        </>
      )}
      <button ref={closeRef} type="button" className="lightbox-close" aria-label={t.close} onClick={onClose}>
        <X size={18} aria-hidden />
      </button>
    </div>
  );
}
