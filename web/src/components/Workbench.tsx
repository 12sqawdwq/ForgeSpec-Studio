import { ArrowLeft, Hammer, TriangleAlert } from "lucide-react";
import { lazy, Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, ApiError, buildRejectedGaps, useSession, useSessionActions } from "../api";
import { navigate } from "../App";
import { usePrefs } from "../prefs";
import { Activity } from "./Activity";
import { flatInstances } from "../tree";
import { ASSEMBLY, AssemblyTree } from "./AssemblyTree";
import { ChecksPanel, Downloads } from "./Checks";
import { AppearanceMenu, HistoryButton, ModelBadge, TopBar } from "./Header";
import { ImageLightbox, ImageStrip } from "./Images";
import { ParamPanel } from "./ParamPanel";
import { Questions } from "./Questions";
import { Sketch } from "./Sketch";
import { Stepper } from "./Stepper";
import { Spinner, Tip, toast } from "./ui";

// three.js is large; load it only when a workbench opens.
const Viewer = lazy(() => import("./Viewer").then((m) => ({ default: m.Viewer })));
const noInstances: string[] = [];

export function Workbench({ sessionId, onOpenHistory }: { sessionId: string; onOpenHistory: () => void }) {
  const { t } = usePrefs();
  const session = useSession(sessionId);
  const actions = useSessionActions(sessionId);
  const state = session.data;
  const proposal = state?.revisions.findLast(r => r.status === "proposed" && r.parent === state.head);
  const detail = useQuery({
    queryKey: ["revision", sessionId, proposal?.id],
    queryFn: () => api.revision(sessionId, proposal!.id),
    enabled: Boolean(proposal),
  });
  const [selected, setSelected] = useState<string | null>(null);
  const [hovered, setHovered] = useState<string | null>(null);
  const [savingKey, setSavingKey] = useState<string | null>(null);
  const [viewing, setViewing] = useState<string | null>(null);

  const design = state?.design ?? null;
  const flat = useMemo(() => (design ? flatInstances(design) : []), [design]);
  const instanceIds = useMemo(() => flat.map((i) => i.id), [flat]);

  // Default to the first custom part once the design appears; drop selections that vanished.
  useEffect(() => {
    if (!design) return;
    if (selected === null || (selected !== ASSEMBLY && !instanceIds.includes(selected))) {
      const custom = flat.find((i) => design.parts.find((p) => p.id === i.partId)?.kind === "custom");
      setSelected(custom?.id ?? ASSEMBLY);
    }
  }, [design, flat, instanceIds, selected]);

  useEffect(() => {
    if (state && !state.running) setSavingKey(null);
  }, [state]);

  const select = useCallback((id: string) => setSelected(id), []);
  const selectPart = useCallback(
    (partId: string) => {
      const inst = flat.find((i) => i.partId === partId);
      if (inst) setSelected(inst.id);
    },
    [flat],
  );

  if (session.isPending) {
    return (
      <div className="wb">
        <TopBar>
          <AppearanceMenu />
          <HistoryButton onClick={onOpenHistory} />
        </TopBar>
        <div className="wb-loading">
          <Spinner size={18} />
        </div>
      </div>
    );
  }
  if (!state) {
    const missing = session.error instanceof ApiError && session.error.status === 404;
    return (
      <div className="wb">
        <TopBar>
          <AppearanceMenu />
          <HistoryButton onClick={onOpenHistory} />
        </TopBar>
        <div className="wb-fatal" role="alert">
          <TriangleAlert size={22} aria-hidden />
          <h2>{missing ? t.sessionMissing : t.sessionError}</h2>
          {!missing && <p className="muted mono">{session.error?.message}</p>}
          <div className="row">
            {!missing && (
              <button type="button" className="btn" onClick={() => session.refetch()}>
                {t.retry}
              </button>
            )}
            <button type="button" className="btn btn-primary" onClick={() => navigate(null)}>
              <ArrowLeft size={14} aria-hidden /> {t.backHome}
            </button>
          </div>
        </div>
      </div>
    );
  }

  const requiredGaps = state.gaps.filter((g) => g.required);
  const missingByPart: Record<string, number> = {};
  for (const g of requiredGaps) if (g.partId) missingByPart[g.partId] = (missingByPart[g.partId] ?? 0) + 1;
  const sel = selected ?? ASSEMBLY;
  const buildRevision = state.build?.revisionId;
  const historical = Boolean(state.build && (buildRevision ?? null) !== state.head);
  const buildLabel = !state.build ? "" : !buildRevision ? t.unknownRevision : historical ? t.historicalBuild(buildRevision) : buildRevision;
  const activeTool = [...session.liveTools].reverse().find((x) => x.status === "start")?.name;
  const busy = state.running && (state.phase === "build" || state.phase === "check");
  const buildReason = state.running ? t.buildRunning : !design ? t.buildNoDesign : requiredGaps.length ? t.buildBlocked(requiredGaps.length) : null;

  const goToQuestion = (qid: string) => {
    const el = document.getElementById(`q-${qid}`);
    el?.scrollIntoView({ behavior: "smooth", block: "nearest" });
    el?.classList.remove("flash");
    void el?.offsetWidth;
    el?.classList.add("flash");
    el?.querySelector<HTMLButtonElement>(".opt")?.focus({ preventScroll: true });
  };

  const actionsBar = (
    <>
      <ModelBadge model={state.model} />
      <span className={`chip conn conn-${session.connection}`} title="SSE">
        <span className={`dot dot-${session.connection === "open" ? "ok" : session.connection === "error" ? "err" : "pending"}`} aria-hidden />
        <span className="conn-label">{session.connection === "open" ? t.live : t.reconnecting}</span>
      </span>
      <AppearanceMenu />
      <HistoryButton onClick={onOpenHistory} />
      <Tip tip={buildReason}>
        <button
          type="button"
          className={`pill pill-solid btn-build ${state.running ? "prism-rim" : ""}`}
          disabled={Boolean(buildReason) || actions.build.isPending}
          onClick={() =>
            actions.build.mutate(undefined, {
              onError: (err) => toast(buildRejectedGaps(err) ? t.buildRejected : `${t.requestFailed}: ${err.message}`),
            })
          }
        >
          {state.running ? <Spinner size={14} /> : <Hammer size={14} aria-hidden />}
          {state.running ? t.building : state.build ? t.rebuild : t.build}
        </button>
      </Tip>
    </>
  );

  return (
    <div className="wb" data-phase={state.phase} data-running={state.running}>
      <TopBar center={<Stepper state={state} activeTool={activeTool} />}>{actionsBar}</TopBar>

      <div className="wb-stage">
        <div className="wb-viewer">
          <Suspense fallback={<div className="viewer viewer-loading" />}>
            <Viewer
              glbUrl={state.build?.artifacts.glb ?? null}
              busy={busy}
              instanceIds={historical ? noInstances : instanceIds}
              selected={historical ? ASSEMBLY : sel}
              hovered={historical ? null : hovered}
              onSelect={select}
              onHover={setHovered}
              sketch={<Sketch design={design} />}
              bboxMm={state.build?.bboxMm}
              drawingUrl={state.build?.artifacts.drawing ?? null}
            />
          </Suspense>
          {state.build && <span className="preview-owner chip">{t.previewLabel} · {buildLabel}</span>}
        </div>

        <aside className="dock dock-left">
          <section className="wb-heading" aria-label={t.briefLabel}>
            <p className="section-eyebrow">
              {t.briefLabel} · {state.head ?? t.noRevision} · {t.phaseName[state.phase] ?? state.phase}
            </p>
            <h1 className="wb-brief" title={state.prompt}>
              {state.prompt}
            </h1>
          </section>
          <ImageStrip sessionId={state.id} images={state.images} onOpen={setViewing} />
          <AssemblyTree design={design} selected={sel} hovered={hovered} onSelect={select} onHover={setHovered} missingByPart={missingByPart} />
        </aside>

        <aside className="dock dock-right sheet">
          <ParamPanel
            design={design}
            selected={sel}
            gaps={state.gaps}
            questions={state.questions}
            running={state.running}
            savingKey={savingKey}
            onSelect={select}
            onGoToQuestion={goToQuestion}
            onEdit={(partId, name, value) => {
              setSavingKey(`${partId}:${name}`);
              actions.param.mutate(
                { partId, name, value },
                {
                  onError: (err) => {
                    setSavingKey(null);
                    toast(`${t.requestFailed}: ${err.message}`);
                  },
                },
              );
            }}
          />
          <ChecksPanel build={state.build} buildLabel={buildLabel} design={historical ? null : design} checking={busy} onSelectPart={selectPart} />
          <Downloads build={state.build} buildLabel={buildLabel} />
        </aside>

        <div className="dock dock-bottom">
          {state.phase === "error" && (
            <div className="error-banner" role="alert">
              <TriangleAlert size={16} aria-hidden />
              <span>{state.error ?? t.sessionError}</span>
            </div>
          )}
          {proposal && (detail.data?.substitution || !detail.data) ? (
            <section className="qdock proposal" aria-labelledby="proposal-title">
              <h2 id="proposal-title">{t.proposal} · {proposal.id}</h2>
              {detail.data?.substitution ? <>
                <dl>{([[t.originalValue, detail.data.substitution.original], [t.proposedValue, detail.data.substitution.accepted]] as const).map(([label, value]) =>
                  <div key={label}><dt>{label}</dt><dd>{typeof value === "object" && value !== null ? Object.entries(value).map(([key, v]) => `${key}: ${JSON.stringify(v)}`).join(", ") : String(value)}</dd></div>
                )}</dl>
                <p>{t.proposalNote}</p>
                <div className="row">{(["reject", "accept"] as const).map(decision =>
                  <button key={decision} type="button" className={`btn ${decision === "accept" ? "btn-primary" : ""}`} disabled={state.running || actions.decide.isPending}
                    onClick={() => actions.decide.mutate({ rev: proposal.id, decision }, { onError: err => toast(`${t.requestFailed}: ${err.message}`) })}>
                    {decision === "accept" ? t.acceptBuild : t.rejectProposal}
                  </button>
                )}</div>
              </> : detail.isError ? <button className="btn" onClick={() => detail.refetch()}>{t.requestFailed} · {t.retry}</button> : <Spinner />}
            </section>
          ) : <>
          {state.revisions.at(-1)?.status === "rejected" && <div className="qdock qdock-done" role="status">{t.rejected(state.revisions.at(-1)!.id)}</div>}
          <Questions
            key={state.questions.map((q) => q.id).join()}
            questions={state.questions}
            sessionId={state.id}
            images={state.images}
            design={design}
            running={state.running}
            submitting={actions.answers.isPending}
            hasRequiredGaps={requiredGaps.length > 0}
            built={state.build !== null}
            onFocusPart={selectPart}
            onSubmit={(body) => actions.answers.mutate(body, { onError: (err) => toast(`${t.requestFailed}: ${err.message}`) })}
          />
          </>}
          <Activity
            sessionId={state.id}
            images={state.images}
            onOpenImage={setViewing}
            onAddImages={(body) =>
              actions.addImages.mutateAsync(body).catch((err) => {
                toast(`${t.requestFailed}: ${err.message}`);
                throw err;
              })
            }
            transcript={state.transcript}
            liveText={session.liveText}
            liveTools={session.liveTools}
            running={state.running}
            sending={actions.message.isPending || actions.addImages.isPending}
            onSend={(text) => actions.message.mutate(text, { onError: (err) => toast(`${t.requestFailed}: ${err.message}`) })}
          />
        </div>
      </div>
      {viewing && <ImageLightbox sessionId={state.id} images={state.images} id={viewing} onOpen={setViewing} onClose={() => setViewing(null)} />}
    </div>
  );
}
