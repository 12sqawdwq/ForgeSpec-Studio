import { Check, TriangleAlert, X } from "lucide-react";
import { useRef } from "react";
import type { Phase, SessionState } from "@contract/api";
import { usePrefs } from "../prefs";

const STEPS: Phase[] = ["decompose", "parametrize", "clarify", "build", "check"];
// Sessions with images get an observe step before decompose.
const IMAGE_STEPS: Phase[] = ["observe", ...STEPS];

export function Stepper({ state, activeTool }: { state: SessionState; activeTool?: string }) {
  const { t } = usePrefs();
  // On error the contract does not say which step failed; keep the last phase we saw.
  const lastGood = useRef<Phase>("decompose");
  if (state.phase !== "error") lastGood.current = state.phase;
  const errored = state.phase === "error";
  const steps = state.images.length ? IMAGE_STEPS : STEPS;
  const shown = errored ? lastGood.current : state.phase;
  const current = shown === "done" ? steps.length : steps.indexOf(shown);
  // A finished session can still carry failing checks; it must not read as a clean pass.
  const failing = state.phase === "done" ? (state.build?.checks ?? []).filter((c) => c.status === "fail").length : 0;

  return (
    <nav className="stepper" aria-label="Phases" data-steps={steps.length}>
      <ol>
        {steps.map((step, i) => {
          const done = i < current;
          const active = i === current;
          const status = errored && active ? "error" : failing && step === "check" ? "failing" : done ? "done" : active ? "active" : "todo";
          const openQs = step === "clarify" && active && state.questions.length > 0;
          return (
            <li key={step} className={`step step-${status} ${active && state.running && !errored ? "step-running" : ""}`} aria-current={active ? "step" : undefined} data-step={step}>
              <span className="step-mark" aria-hidden>
                {status === "done" ? (
                  <Check size={12} strokeWidth={3} />
                ) : status === "error" ? (
                  <X size={12} strokeWidth={3} />
                ) : status === "failing" ? (
                  <TriangleAlert size={11} strokeWidth={2.5} />
                ) : (
                  i + 1
                )}
              </span>
              <span className="step-label">{t.phases[step]}</span>
              {openQs && <span className="step-badge">{t.pendingAnswers(state.questions.length)}</span>}
              {active && state.running && <span className="step-pulse" aria-hidden />}
              {i < steps.length - 1 && <span className="step-line" aria-hidden />}
            </li>
          );
        })}
      </ol>
      <div className="stepper-status" aria-live="polite">
        {errored ? (
          <span className="err-text">{t.phaseError}</span>
        ) : state.running && activeTool ? (
          <span className="mono muted">
            {activeTool} · {t.toolRunning}
          </span>
        ) : failing ? (
          <span className="phase-pill phase-error">{t.doneWithFailures(failing)}</span>
        ) : (
          <span className={`phase-pill phase-${state.phase}`}>{t.phaseName[state.phase]}</span>
        )}
      </div>
    </nav>
  );
}
