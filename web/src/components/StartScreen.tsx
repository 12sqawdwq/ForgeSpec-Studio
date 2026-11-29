import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowUp } from "lucide-react";
import { useRef, useState } from "react";
import { api, sessionKey } from "../api";
import { navigate } from "../App";
import { usePrefs } from "../prefs";
import { LogoMark, ModelBadge } from "./Header";
import { Spinner, toast } from "./ui";

const EXAMPLES = {
  zh: [
    { title: "沉孔安装块", text: "生成一个 100x60x20mm 安装块，四角 M6 沉孔" },
    { title: "电机法兰", text: "NEMA 17 电机安装法兰，外径 60mm，厚 8mm，4 个 M3 安装孔，中心让位孔 Ø22" },
    { title: "L 形支架", text: "钣金 L 形支架，2mm 厚，两边各 40mm，宽 30mm，每边两个 M4 通孔" },
    { title: "轴套垫片", text: "铝制垫套，外径 12mm，内孔配 M5 螺钉，长 15mm" },
  ],
  en: [
    { title: "Counterbored block", text: "Mounting block 100x60x20 mm with four M6 counterbored corner holes" },
    { title: "Motor flange", text: "NEMA 17 motor flange, 60 mm OD, 8 mm thick, four M3 mounting holes, Ø22 center relief" },
    { title: "L bracket", text: "Sheet metal L bracket, 2 mm thick, 40 mm legs, 30 mm wide, two M4 holes per leg" },
    { title: "Spacer sleeve", text: "Aluminum spacer, 12 mm OD, bore for an M5 screw, 15 mm long" },
  ],
};

export function StartScreen() {
  const { t, lang } = usePrefs();
  const [brief, setBrief] = useState("");
  const ref = useRef<HTMLTextAreaElement>(null);
  const qc = useQueryClient();

  const create = useMutation({
    mutationFn: api.create,
    onSuccess: (state) => {
      qc.setQueryData(sessionKey(state.id), state);
      qc.invalidateQueries({ queryKey: ["sessions"] });
      navigate(state.id);
    },
    onError: (err) => toast(`${t.requestFailed}: ${err.message}`),
  });

  const submit = () => {
    const text = brief.trim();
    if (text && !create.isPending) create.mutate(text);
  };

  return (
    <div className="start">
      <section className="hero">
        <div className="eyebrow">
          <LogoMark size={18} /> {t.tagline}
        </div>
        <h1>{t.heroTitle}</h1>
        <p className="hero-sub">{t.heroSub}</p>

        <form
          className={`composer ${create.isPending ? "is-busy" : ""}`}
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
          <div className="composer-foot">
            <ModelBadge />
            <span className="hint">{t.shortcut}</span>
            <button
              type="submit"
              className="send-btn"
              disabled={!brief.trim() || create.isPending}
              aria-label={create.isPending ? t.starting : t.start}
              title={t.start}
            >
              {create.isPending ? <Spinner size={16} /> : <ArrowUp size={17} aria-hidden />}
            </button>
          </div>
        </form>

        <div className="examples" role="group" aria-label={t.examples}>
          {EXAMPLES[lang].map((ex) => (
            <button
              key={ex.title}
              type="button"
              className="example"
              title={ex.text}
              onClick={() => {
                setBrief(ex.text);
                ref.current?.focus();
              }}
            >
              <strong>{ex.title}</strong>
              <span>{ex.text}</span>
            </button>
          ))}
        </div>
      </section>
    </div>
  );
}
