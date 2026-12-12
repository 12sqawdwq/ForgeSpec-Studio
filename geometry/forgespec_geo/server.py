"""Internal HTTP API for the harness. Bind to 127.0.0.1; it has no auth."""

from __future__ import annotations

import asyncio
import json
import os
from contextlib import ExitStack
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
from base64 import b64decode
from io import BytesIO
from typing import Any

from fastapi import Body, FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from PIL import Image
from pydantic import BaseModel, Field

from . import library as L
from . import rules as RL
from . import feature_edges, scale_check
from . import standards as S
from .acceptance import measure
from .analysis import analyze
from .build import build, check, job_file
from .candidates import lookup
from .families import catalog
from .input_view import input_view
from .selection import compare_design, required_checks

app = FastAPI(title="ForgeSpec geometry", version="0.1.0")
_lock = asyncio.Lock()  # OCCT is not thread-safe; serialize geometry work


@app.get("/health")
def health() -> dict[str, Any]:
    return {"ok": True, "standards": list(S.table()["standards"]), "families": [f["family"] for f in catalog()]}


@app.get("/standards")
def standards(query: str = "", standard: str | None = None, limit: int = 10) -> dict[str, Any]:
    return {"results": S.search(query, standard, limit), "rules": {k: v.get("standard", k) for k, v in S.table()["rules"].items()}}


@app.get("/families")
def families() -> dict[str, Any]:
    return {"families": catalog()}


@app.get("/candidates")
def candidates(query: str = "", standard: str | None = None, designation: str | None = None,
               interfaces: list[str] = Query(default=[]), limit: int = Query(default=10, ge=1, le=100)):
    return lookup(query, standard, designation, interfaces, limit)


@app.get("/rules")
def rules_endpoint() -> dict[str, Any]:
    return {"rules": RL.catalogue()}


@app.get("/library")
def library_endpoint(standard: str | None = None, key: str | None = None) -> dict[str, Any]:
    """The standards library: the catalogue, one standard's header, or one row by its key."""
    if standard is None:
        return {"standards": L.catalogue()}
    head = L.standard(standard)
    if head is None:
        raise HTTPException(404, f"no standard {standard}")
    if key is None:
        return {"standard": head, "rows": L.rows(standard)}
    row = L.get(standard, key)
    if row is None:
        raise HTTPException(404, f"{standard} has no {key}")
    return {"standard": head, "row": row}


@app.post("/analyze")
def analyze_endpoint(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    if brief := body.get('brief'):
        analysis = compare_design(body.get('design') or {}, brief, body.get('images'), body.get('affectedPartIds'), body.get('choice'), body.get('slideOffset'))
        analysis['requiredChecks'] = required_checks(brief, analysis['design'])
        return analysis
    return analyze(body.get("design") or {}, body.get("images"), body.get("affectedPartIds"))


@app.post("/scale/verify")
def scale_verify_endpoint(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """Pixel check of each photographed ruler in an observation, against the original image (base64)."""
    # Match contract/api.ts's original byte limit, not the smaller vision rendition.
    limit = 16 * 1024 * 1024
    encoded = body.get("image") or ""
    if len(encoded) > 4 * ((limit + 2) // 3):
        raise HTTPException(413, "original image too large")
    try:
        image = b64decode(encoded, validate=True)
        if len(image) > limit:
            raise HTTPException(413, "original image too large")
        with Image.open(BytesIO(image)) as im:
            if im.width * im.height > 50_000_000:
                raise HTTPException(413, "unsupported image dimensions")
        obs = body.get("observation") or {}
        return {"checks": scale_check.verify(image, obs), "edges": feature_edges.verify(image, obs)}
    except (ValueError, OSError, SyntaxError, Image.DecompressionBombError) as err:  # undecodable originals cannot verify a ruler
        refs = (body.get("observation") or {}).get("scaleRefs") or []
        return {"checks": [{"ok": False, "reason": f"image could not be read: {err}"[:200]} if r.get("kind") == "ruler" else None for r in refs], "edges": []}


@app.post("/build")
async def build_endpoint(body: dict[str, Any] = Body(...)):
    async with _lock:
        out = await asyncio.to_thread(build, body.get("design") or {}, body.get("jobId"))
    if not out["ok"]:
        return JSONResponse(out, status_code=409)
    return out


@app.post("/check")
async def check_endpoint(body: dict[str, Any] = Body(...)):
    async with _lock:
        checks = await asyncio.to_thread(check, str(body.get("jobId")))
    if checks is None:
        raise HTTPException(404, "unknown job")
    return {"jobId": body.get("jobId"), "checks": checks}


@app.post("/hub/build")
async def build_hub(table: dict[str, Any] = Body(...), spacing: float | None = Query(None, gt=0, allow_inf_nan=False)):
    binding = os.getenv("FORGESPEC_HUB_BINDING")
    if not binding:
        raise HTTPException(404, "No hub binding configured")

    loop = asyncio.get_running_loop()
    events: asyncio.Queue[dict | None] = asyncio.Queue()

    def progress(stage: str, preview: str | None = None):
        loop.call_soon_threadsafe(events.put_nowait, {"stage": stage, "preview": preview})

    def run():
        from build123d import Compound, export_gltf, import_step
        from . import drawing_check, hub_unit
        from .build import DATA_DIR

        job = uuid4().hex
        out = DATA_DIR / "jobs" / job
        out.mkdir(parents=True)
        source = out / "confirmed.json"
        source.write_text(json.dumps(table, ensure_ascii=False), encoding="utf-8")
        values = hub_unit.Table.load(source, Path(binding))
        role = "outer.groove_spacing"
        model = hub_unit.Table.load(source, Path(binding), {role: spacing}) if spacing is not None else values
        with ExitStack() as previews:
            def preview(stage, nodes):
                path = Path(previews.enter_context(TemporaryDirectory(dir=out.parent, prefix="preview-")))
                # Meshing must not change the CAD bodies used for the STEP export.
                shapes = []
                for name, key, body in nodes:
                    shape = deepcopy(body)
                    shape.label = name
                    shape.color = hub_unit.hex_color(model.parts[key]["color"])
                    shapes.append(shape)
                export_gltf(Compound(children=shapes), str(path / "model.glb"), binary=True, linear_deflection=0.08)
                progress(stage, path.name)

            progress("layout")
            spec = hub_unit.build(model, out, preview)
            step = out / "model.step"
            progress("step")
            export_gltf(import_step(step), str(out / "model.glb"), binary=True, linear_deflection=0.02)
            progress("readback", job)
            report = drawing_check.check(values, step)
        (out / "report.json").write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")
        return {"jobId": job, "parts": spec["parts"], "summary": report["summary"], "rows": report["rows"],
                "spacing": model(role), "spacingTarget": values.rows[role]["text"]}

    async def produce():
        try:
            async with _lock:
                return await asyncio.to_thread(run)
        finally:
            events.put_nowait(None)

    async def stream():
        task = asyncio.create_task(produce())
        try:
            while (event := await events.get()) is not None:
                yield json.dumps(event) + "\n"
        finally:
            # A disconnected client must not release the OCCT lock mid-build.
            result = await asyncio.shield(task)
        yield json.dumps(result) + "\n"

    return StreamingResponse(stream(), media_type="application/x-ndjson")


@app.post("/jobs/{job_id}/measure")
async def measure_endpoint(job_id: str, body: dict[str, Any] = Body(...)):
    probes = body.get("probes")
    if not job_id.isalnum():
        raise HTTPException(404, "unknown job")
    if not isinstance(probes, list) or not all(isinstance(p, dict) for p in probes):
        raise HTTPException(400, "probes must be a list of objects")
    async with _lock:
        evidence = await asyncio.to_thread(measure, job_id, probes)
    if evidence is None:
        raise HTTPException(404, "unknown job")
    return {"jobId": job_id, "evidence": evidence}


class ViewRequest(BaseModel):
    azimuth: float = Field(ge=-180, le=180)
    elevation: float = Field(ge=-90, le=90)
    roll: float = Field(ge=-180, le=180)
    alpha_input: str | None = Field(default=None, max_length=11_184_812)


@app.post("/jobs/{job_id}/input-view")
async def input_view_endpoint(job_id: str, body: ViewRequest):
    path = job_file(job_id, "model.stl")
    if path is None:
        raise HTTPException(404, "unknown job")
    async with _lock:
        return await asyncio.to_thread(input_view, path, **body.model_dump())


@app.get("/jobs/{job_id}/files/{name}")
def job_file_endpoint(job_id: str, name: str):
    path = job_file(job_id, name)
    if path is None:
        raise HTTPException(404, "not found")
    media = {"glb": "model/gltf-binary", "step": "model/step", "stl": "model/stl", "json": "application/json", "svg": "image/svg+xml", "png": "image/png"}[name.rsplit(".", 1)[1]]
    return FileResponse(path, media_type=media, filename=name)
