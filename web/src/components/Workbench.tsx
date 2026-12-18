import { ArrowLeft, ChevronDown, Download, Hammer, Maximize2, Minimize2, PanelRight, ShieldCheck, SlidersHorizontal, SquarePen, TriangleAlert } from "lucide-react";
import { lazy, Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, ApiError, buildRejectedGaps, useSession, useSessionActions } from "../api";
import { navigate } from "../App";
import { usePrefs } from "../prefs";
import { Activity } from "./Activity";
import { flatInstances } from "../tree";
import { ASSEMBLY, AssemblyTree } from "./AssemblyTree";
import { ChecksPanel, Downloads } from "./Checks";
import { DrawingPlan, DrawingReview, HubProgress } from "./DrawingReview";
import { AppearanceMenu, HistoryButton, ModelBadge, TopBar } from "./Header";
import { ImageLightbox, ImageStrip, SourceImage } from "./Images";
import { ParamPanel } from "./ParamPanel";
import { Questions } from "./Questions";
import { Sketch } from "./Sketch";
import { Stepper } from "./Stepper";
import { Spinner, Tip, toast } from "./ui";

// three.js is large; load it only when a workbench opens.
const Viewer = lazy(() => import("./Viewer").then((m) => ({ default: m.Viewer })));
const noInstances: string[] = [];

export function Workbench({ sessionId, onOpenHistory }: { sessionId: string; onOpenHistory: () => void }) {
  const { t, theme } = usePrefs();
  const ade = theme.startsWith("industrial");
  const [layout, setLayout] = useState<"split" | "focus" | "chat">("split");
  const [tab, setTab] = useState<"params" | "checks" | "downloads">();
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
  const [sourceId, setSourceId] = useState<string>();

  const design = state?.design ?? null;
  const flat = useMemo(() => (design ? flatInstances(design) : []), [design]);
  const instanceIds = useMemo(() => flat.map((i) => i.id), [flat]);
  const reviewed = design?.parts.length && design.parts.every(p => p.drawing) ? design : null;
  const layers = useMemo(() => {
    if (!reviewed) return;
    // Show the rolling elements before the outer ring obscures them.
    const order = ["flange", "inner", "ball", "cage", "outer", "encoder_seal", "seal", "bolt"];
    return [...reviewed.parts].sort((a, b) => order.indexOf(a.id) - order.indexOf(b.id))
      .map(p => ({ name: p.name, ids: flat.filter(i => i.partId === p.id).map(i => i.id) }));
  }, [reviewed, flat]);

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
  const selectedId = flat.find(i => i.id === sel)?.partId;
  const part = reviewed?.parts.find(p => p.id === selectedId);
  const buildRevision = state.build?.revisionId;
  const historical = Boolean(state.build && (buildRevision ?? null) !== state.head);
  const buildLabel = !state.build ? "" : !buildRevision ? t.unknownRevision : historical ? t.historicalBuild(buildRevision) : buildRevision;
  const activeTool = [...session.liveTools].reverse().find((x) => x.status === "start")?.name;
  const busy = state.running && (state.phase === "build" || state.phase === "check");
  const progress = busy || state.phase === "done" ? state.hubProgress : undefined;
  const preview = busy && progress?.preview;
  const regions = state.questions.flatMap(q => q.regions ?? []);
  const activeImage = regions.find(r => r.imageId === sourceId) ?? regions[0];
  const source = !design && (state.images.find(img => img.id === activeImage?.imageId) ?? state.images[0]);
  const inspector = state.build && !busy ? tab ?? "checks" : "params";
  const steps = <Stepper state={state} activeTool={activeTool} />;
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
      {!ade && <ModelBadge model={state.model} />}
      <span className={`chip conn conn-${session.connection}`} title="SSE">
        <span className={`dot dot-${session.connection === "open" ? "ok" : session.connection === "error" ? "err" : "pending"}`} aria-hidden />
        <span className="conn-label">{session.connection === "open" ? t.live : t.reconnecting}</span>
      </span>
      <AppearanceMenu />
      {!ade && <HistoryButton onClick={onOpenHistory} />}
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
    <div className={ade ? "wb ade" : "wb"} data-phase={state.phase} data-running={state.running} data-layout={ade ? layout : undefined}>
      <TopBar center={ade ? <div className="ade-title">
        <h1 title={state.prompt}>{design?.name ?? state.prompt}</h1>
        {state.head && <span className="mono">{state.head}</span>}
        <span>{t.phaseName[state.phase]}</span>
      </div> : steps}>
        {ade && <button type="button" className="icon-btn ade-toggle" aria-label={t.results} title={t.results} aria-pressed={layout !== "chat"}
          onClick={() => setLayout(layout === "chat" ? "split" : "chat")}><PanelRight size={17} /></button>}
        {actionsBar}
      </TopBar>

      <div className="wb-stage">
        <div className="wb-viewer">
          {ade && <button type="button" className="icon-btn ade-focus" aria-label={t.focusResult} title={t.focusResult} aria-pressed={layout === "focus"}
            onClick={() => setLayout(layout === "focus" ? "split" : "focus")}>
            {layout === "focus" ? <Minimize2 size={16} /> : <Maximize2 size={16} />}
          </button>}
          {ade && source ? <button type="button" className="ade-source" onClick={() => setViewing(source.id)} aria-label={t.openImage(source.name)}>
            <SourceImage sessionId={sessionId} img={source} regions={regions} />
          </button> : <Suspense fallback={<div className="viewer viewer-loading" />}>
            <Viewer
              glbUrl={preview ? `/api/sessions/${state.id}/artifacts/${preview}.glb` : state.build?.artifacts.glb ?? null}
              busy={busy && !progress}
              preview={!!preview}
              instanceIds={historical || preview ? noInstances : instanceIds}
              selected={historical || preview ? ASSEMBLY : sel}
              hovered={historical ? null : hovered}
              onSelect={select}
              onHover={setHovered}
              layers={state.build && !historical && !busy ? layers : undefined}
              sketch={reviewed ? <DrawingPlan design={reviewed} part={part} onSelectPart={selectPart} sessionId={state.id} /> : <Sketch design={design} />}
              bboxMm={state.build?.bboxMm}
              drawingUrl={state.build?.artifacts.drawing ?? null}
            />
          </Suspense>}
          {progress && (!ade || layout === "focus") && <HubProgress key={progress.startedAt} progress={progress} />}
          {state.build && !preview && <span className="preview-owner chip">{t.previewLabel} · {buildLabel}</span>}
        </div>

        <aside className="dock dock-left">
          {ade ? <>
            <button type="button" className="pill" onClick={() => navigate(null)}><SquarePen size={15} aria-hidden />{t.newSession}</button>
            <HistoryButton onClick={onOpenHistory} />
            <details open>
              <summary className="section-eyebrow">{t.workflow}<ChevronDown size={14} aria-hidden /></summary>
              {steps}
            </details>
          </> : <section className="wb-heading" aria-label={t.briefLabel}>
            <p className="section-eyebrow">
              {t.briefLabel} · {state.head ?? t.noRevision} · {t.phaseName[state.phase] ?? state.phase}
            </p>
            <h1 className="wb-brief" title={state.prompt}>
              {state.prompt}
            </h1>
          </section>}
          <ImageStrip sessionId={state.id} images={state.images} onOpen={setViewing} />
          {(!ade || design) && <AssemblyTree design={design} selected={sel} hovered={hovered} onSelect={select} onHover={setHovered} missingByPart={missingByPart} />}
        </aside>

        <aside className="dock dock-right sheet" data-inspector={ade ? inspector : undefined} hidden={ade && !design && !state.build}>
          {ade && <div className="ade-tabs" role="group" aria-label={t.results}>
            {([['params', SlidersHorizontal], ['checks', ShieldCheck], ['downloads', Download]] as const).map(([key, Icon]) =>
              <button key={key} type="button" aria-pressed={inspector === key} disabled={key !== "params" && (!state.build || busy)} onClick={() => setTab(key)}>
                <Icon size={15} aria-hidden />{t[key]}
              </button>)}
          </div>}
          <ParamPanel
            design={design}
            onOpenImage={setViewing}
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
          {reviewed && state.build && !historical && state.build.checks.every(c => c.readback) ? (
            <DrawingReview key={state.build.jobId} build={state.build} buildLabel={buildLabel} design={reviewed} part={part} onSelectPart={selectPart} />
          ) : (!reviewed || state.build) && <ChecksPanel build={state.build} buildLabel={buildLabel} design={historical ? null : design} checking={busy} onSelectPart={selectPart} />}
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
            onOpenImage={setViewing}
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
            onFocusSource={setSourceId}
            onSubmit={(body) => actions.answers.mutate(body, { onError: (err) => toast(`${t.requestFailed}: ${err.message}`) })}
          />
          </>}
          <Activity
            state={state}
            onReview={() => {
              setLayout("split");
              setTab("checks");
              select(ASSEMBLY);
            }}
            onOpenImage={setViewing}
            onAddImages={(body) =>
              actions.addImages.mutateAsync(body).catch((err) => {
                toast(`${t.requestFailed}: ${err.message}`);
                throw err;
              })
            }
            liveText={session.liveText}
            liveTools={session.liveTools}
            sending={actions.message.isPending || actions.addImages.isPending}
            onSend={(text) => actions.message.mutate(text, { onError: (err) => toast(`${t.requestFailed}: ${err.message}`) })}
          />
        </div>
      </div>
      {viewing && <ImageLightbox sessionId={state.id} images={state.images} id={viewing} onOpen={setViewing} onClose={() => setViewing(null)}
        regions={regions} />}
    </div>
  );
}
