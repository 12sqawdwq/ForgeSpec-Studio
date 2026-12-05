"""DesignSpec normalization and deterministic gap analysis.

analyze() takes a DesignSpec as sent by the harness, recomputes every non-user param
(standard, derived, default, missing), and returns the normalized design with gaps and the
suggested questions for required gaps. User params are never overwritten; standard-part
dimensions always come from the standards table.
"""

from __future__ import annotations

import math

from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from . import standards as S
from . import library
from . import survey
from . import rules as RL
from .rules import expr as rule_expr
from .engine import crank_flange_inner_face
from .engine import layout as engine_layout
from .families import FAMILIES, TYPICAL_SIZES, hole_frames, hole_sets, interfaces, part_frames, pin_hole_x, resolve_family
from .flatten import flatten, is_hierarchical
from .spec import DesignSpec, Gap, Mate, MateEnd, Param, PartDef, Question, QuestionOption, dump

FASTENER_FAMILIES = {"socket_head_cap_screw", "hex_head_bolt"}
HOLE_ALIASES = {
    "hole", "holes", "hole_pattern", "counterbore", "counterbores", "counterbored_holes", "clearance_hole",
    "clearance_holes", "mounting_holes", "bolt_holes", "tapped_holes", "threaded_holes", "corner_holes",
}
FACE_NAMES = {"top", "bottom", "front", "back", "left", "right", "face", "top_face", "bottom_face"}
STANDARD_INTERFACES = {
    "screw": [("axis", "axis"), ("head_seat", "plane"), ("thread", "thread")],
    "nut": [("axis", "axis"), ("seat", "plane"), ("thread", "thread"), ("top", "plane"), ("bottom", "plane")],
    "washer": [("axis", "axis"), ("bore", "hole"), ("top", "plane"), ("bottom", "plane")],
    "pin": [("axis", "axis")],
    "bearing": [("axis", "axis"), ("bore", "hole"), ("outer", "face"), ("top", "plane"), ("bottom", "plane")],
    "key": [("top", "plane"), ("bottom", "plane")],
    "lip_seal": [("axis", "axis"), ("bore", "hole"), ("top", "plane"), ("bottom", "plane")],
    "o_ring": [("axis", "axis"), ("bore", "hole"), ("top", "plane"), ("bottom", "plane")],
    "retaining_ring": [("axis", "axis"), ("bore", "hole"), ("top", "plane"), ("bottom", "plane")],
}
FASTENER_IFACE_ALIASES = {"shank", "head", "seat", "head_seat", "thread", "axis", "bore", "body", "screw", "bolt"}
MATERIAL_KEYWORDS = {
    "aluminum": ("al", "铝", "6061", "7075", "5052", "alumin"),
    "cast_iron": ("铸铁", "cast iron", "ht", "qt"),
    "steel": ("钢", "steel", "45", "q235", "s45c", "sus", "stainless", "40cr"),
}
DEFAULT_MATERIAL = "6061-T6 铝合金"
WALL_MIN_MM = 1.5


@dataclass
class Link:
    """A fastened mate between a standard fastener instance and a holed custom part."""

    mate_id: str
    fastener_inst: str
    fastener_part: str
    hole_inst: str
    hole_part: str
    hole_iface: str


@dataclass
class Ctx:
    design: DesignSpec
    parts: dict[str, PartDef]
    inst_part: dict[str, str]
    inst_qty: dict[str, int]
    links: list[Link] = field(default_factory=list)
    values: dict[str, dict[str, Any]] = field(default_factory=dict)
    families: dict[str, str] = field(default_factory=dict)  # custom part id -> canonical family
    gaps: list[Gap] = field(default_factory=list)
    questions: list[Question] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    on_axis: dict[str, str] = field(default_factory=dict)  # stack item instance -> instance it runs along
    warnings: list[str] = field(default_factory=list)
    surveys: dict[tuple[str, str], tuple] = field(default_factory=dict)
    estimated: bool = False  # unscaled photo reverse survey: fill missing dimensions with family typicals

    def drop_gap(self, part_id: str, param: str) -> None:
        ids = {g.id for g in self.gaps if g.partId == part_id and g.param == param}
        self.gaps = [g for g in self.gaps if g.id not in ids]
        self.questions = [q for q in self.questions if not ids.intersection(q.gapIds)]

    def gap(self, part_id: str | None, param: str | None, kind: str, message: str, required: bool,
            question: tuple[str, str, list[tuple[str, str, bool]]] | None = None, rule_id: str | None = None) -> Gap:
        gid = f"{part_id or 'assembly'}:{param or 'general'}:{kind}"
        if any(g.id == gid for g in self.gaps):
            return next(g for g in self.gaps if g.id == gid)
        gap = Gap(id=gid, partId=part_id, param=param, kind=kind, message=message, required=required, ruleId=rule_id)
        self.gaps.append(gap)
        if required:
            text, why, options = question or (message, message, [])
            self.questions.append(
                Question(
                    id=f"q:{gid}",
                    gapIds=[gid],
                    partId=part_id,
                    text=text,
                    why=why,
                    options=[QuestionOption(label=l, value=v, recommended=True if r else None) for l, v, r in options],
                    allowOther=True,
                )
            )
        return gap


class Params:
    """Collects the normalized param list of one part."""

    def __init__(self, part: PartDef):
        self.user = {p.name: p for p in part.params if p.value not in (None, "")
                     and (p.source in ("user", "default") or (p.source == "derived" and (p.rule or "").startswith(INHERITED)))}
        for p in part.params:
            if p.source == 'standard' and (p.rule or '').startswith('Catalog row: '):
                standard, _, key = p.rule.removeprefix('Catalog row: ').partition(':')
                row = library.get(standard, key)
                if row and p.value is not None and catalog_inputs(part.family, standard, row).get(p.name) == p.value:
                    self.user[p.name] = p
        self.out: list[Param] = []
        self.values: dict[str, Any] = {}

    def put(self, name: str, label: str, value: Any, source: str, unit: str | None = "mm", rule: str | None = None,
            required: bool = False) -> None:
        self.out = [p for p in self.out if p.name != name]
        self.out.append(Param(name=name, label=label, value=value, unit=unit, source=source, rule=rule, required=required))
        if value is not None:
            self.values[name] = value


def _coerce(kind: str, value: Any) -> Any:
    if kind == "num":
        return float(value)
    if kind == "int":
        return int(float(value))
    text = str(value).strip()
    return text.upper() if len(text) <= 4 and text.lower().startswith("m") and text[1:].replace(".", "").isdigit() else text


def _material_class(material: str | None) -> str | None:
    text = (material or "").lower()
    for cls, words in MATERIAL_KEYWORDS.items():
        if any(w in text for w in words):
            return cls
    return None


def catalog_inputs(family, standard, row):
    if family == 'bearing_unit' and standard == 'GB/T 7810':
        return {'unit_type': row['type'].replace('UEL', 'UC'), 'insert': 'UEL' if row['type'].startswith('UEL') else 'UC',
                'size': row['designation'], 'bore_diameter_mm': row['d']}
    if family == 'spline_joint' and standard == 'GB/T 1144':
        return {'series': row['series'], 'designation': row['designation']}
    return {}


def analyze(raw: dict[str, Any], images: list[dict] | None = None, affected_part_ids: list[str] | None = None, *, candidate=False) -> dict[str, Any]:
    """Analyze a design; subassemblies are flattened first. The result's design keeps the
    hierarchy; `flat` (only for hierarchical designs) is what build places and checks."""
    try:
        design = DesignSpec.model_validate(raw)
    except ValidationError as exc:
        return {"design": raw, "gaps": [], "questions": [], "errors": [_fmt_validation(exc)], "warnings": [], "ready": False}

    flat = flatten(design) if is_hierarchical(design) else None
    ctx = Ctx(design=flat.design if flat else design, parts={}, inst_part={}, inst_qty={})
    ctx.estimated = bool(design.estimated)
    if flat:
        ctx.errors.extend(flat.errors)
        ctx.on_axis = flat.on_axis
    _validate_structure(ctx)
    if not ctx.errors:
        _check_stack_bases(ctx)
    if not ctx.errors:
        _retarget_mounts(ctx)
        _complete_bolted_joints(ctx)
        _collect_links(ctx)
        observations = {i['id']: i['observation'] for i in images or [] if i.get('observation')}
        evidence = {(part.id, p.name): p for part in ctx.design.parts for p in part.params if p.evidence}
        for (part_id, name), p in evidence.items():
            if observations and name.endswith('_mm') and (affected_part_ids is None or part_id in affected_part_ids):
                p.measurement = survey.measure(p.evidence, observations, p.measurement)
            if p.measurement and not p.measurement.samples and p.source != 'user':
                family = ctx.families.get(part_id)
                if family and any(s.name == name and s.unit == 'mm' for s in FAMILIES[family].params):
                    part = next(x for x in ctx.design.parts if x.id == part_id)
                    reason = "The scale in the image could not be verified: " + "; ".join(p.measurement.rejected)
                    ctx.gap(part_id, name, "missing", reason, True,
                            (f"{part.name}: {p.label or name} (mm)?", reason, []), "survey.scale_unverified")
            if p.measurement and p.measurement.samples:
                family = ctx.families.get(part_id)
                resolved = survey.resolve(p.measurement, name, family)
                ctx.surveys[part_id, name] = resolved
                # Inheritance reads upstream dimensions before family normalization.
                if family and p.source != 'user' and any(s.name == name and s.unit == 'mm' for s in FAMILIES[family].params):
                    p.value, p.rule, issue = resolved
                    p.source = 'missing' if p.value is None else 'derived' if p.rule else 'measured'
        _inherit_params(ctx)
    if not ctx.errors:
        for part in ctx.design.parts:
            if part.kind == "custom":
                _custom_part(ctx, part)
                _limit_rules(ctx, part)
                _default_param_assumptions(ctx, part)
                _piston_height_rule(ctx, part)
        _deck_rule(ctx)
        _fill_positions(ctx)
        for part in ctx.design.parts:
            if part.kind == "standard":
                _standard_part(ctx, part)
        _crank_tail_rule(ctx)
        _derive_companion_qty(ctx)
        _derive_bores(ctx)
        _rod_big_end_fit(ctx)
        _bore_fit_rules(ctx)
        _check_mates(ctx)
        _layout_axis_offsets(ctx)
        _check_locating(ctx, candidate=candidate)
        for part in ctx.design.parts:
            for p in part.params:
                original = evidence.get((part.id, p.name))
                if original:
                    p.evidence, p.measurement = original.evidence, original.measurement
    for item in design.imageGaps or []:
        gid = f"image:{item.id}"
        ctx.gaps.append(Gap(id=gid, partId=item.partId, kind="missing", message=item.message,
                            required=True, ruleId="image.unresolved", evidence=item.evidence))
        ctx.questions.append(Question(id=f"q:{gid}", gapIds=[gid], partId=item.partId, text=item.message,
                                      why="A shape or interface cannot be identified from the available views."))
    ready = not ctx.errors and not any(g.required for g in ctx.gaps)
    extra: dict[str, Any] = {}
    if flat:
        flat.write_back()
        extra = {"flat": dump(flat.design), "groups": flat.group}
    return {
        **extra,
        "design": dump(design),
        "gaps": [dump(g) for g in ctx.gaps],
        "questions": [dump(q) for q in ctx.questions],
        "errors": ctx.errors,
        "warnings": ctx.warnings,
        "ready": ready,
    }


# parts whose axis carries a stack: shafts (spacer = hollow spool shaft) and casings for casing segments
STACK_BASE_FAMILIES = {"shaft", "spacer", "motor", "casing"}


def _check_stack_bases(ctx: Ctx) -> None:
    """A stack runs along a shaft: its items get bores from it and sit in axial order along it."""
    for base in sorted(set(ctx.on_axis.values())):
        fam = ctx.families.get(ctx.inst_part.get(base, ""))
        if fam not in STACK_BASE_FAMILIES:
            ctx.errors.append(f"a stack runs along '{base}' ({fam or 'unknown family'}), which is not a shaft or casing: make the shaft the stack base "
                              "(a hollow spool shaft for an outer spool), in the same assembly as the stack, and list every rotor on it as items in axial order")


def _fmt_validation(exc: ValidationError) -> str:
    return "; ".join(f"{'.'.join(str(x) for x in e['loc'])}: {e['msg']}" for e in exc.errors()[:8])


def _validate_structure(ctx: Ctx) -> None:
    d = ctx.design
    for part in d.parts:
        if part.id in ctx.parts:
            ctx.errors.append(f"duplicate part id '{part.id}'")
        ctx.parts[part.id] = part
        if part.kind == "standard":
            if not part.standard:
                ctx.errors.append(f"part '{part.id}' is kind=standard but has no standard ref")
                continue
            std = S.resolve_standard(part.standard.standard)
            if not std:
                known = ", ".join(S.table()["standards"])
                ctx.errors.append(f"part '{part.id}': standard '{part.standard.standard}' is not in the table (known: {known})")
                continue
            part.standard.standard = std
            part.family = S.table()["standards"][std]["family"]
        else:
            fam = resolve_family(part.family)
            if not fam:
                ctx.errors.append(f"part '{part.id}': custom family '{part.family}' is not supported (use one of: {', '.join(FAMILIES)})")
                continue
            part.family = fam
            ctx.families[part.id] = fam
    if not d.assembly.instances and (d.parts or not d.imageGaps):
        ctx.errors.append("assembly.instances is empty: add one instance per part")
    for inst in d.assembly.instances:
        if inst.id in ctx.inst_part:
            ctx.errors.append(f"duplicate instance id '{inst.id}'")
        if inst.partId not in ctx.parts:
            ctx.errors.append(f"instance '{inst.id}' references unknown part '{inst.partId}'")
        if inst.qty < 1:
            ctx.errors.append(f"instance '{inst.id}' has qty {inst.qty}")
        ctx.inst_part[inst.id] = inst.partId
        ctx.inst_qty[inst.id] = inst.qty
    used = set(ctx.inst_part.values())
    for pid in ctx.parts:
        if pid not in used:
            ctx.errors.append(f"part '{pid}' has no instance in assembly.instances")
    for mate in d.assembly.mates:
        for end in (mate.a, mate.b):
            if end.instanceId not in ctx.inst_part:
                ctx.errors.append(f"mate '{mate.id}' references unknown instance '{end.instanceId}'")


def _retarget_mounts(ctx: Ctx) -> None:
    """A mounting face (rules: mount_face) mated to the wrong part, such as an oil pan's top to a
    main bearing cap, is moved onto the one part it belongs on, when the design has exactly one."""
    fam = lambda iid: ctx.families.get(ctx.inst_part.get(iid, ""))  # noqa: E731 - local lookup
    single = {}
    for i in ctx.design.assembly.instances:
        f = fam(i.id)
        single[f] = None if f in single or ctx.inst_qty.get(i.id, 1) != 1 else i.id
    mates = ctx.design.assembly.mates
    for m in list(mates):
        for end, other in ((m.a, m.b), (m.b, m.a)):
            target = RL.mount_faces().get((fam(end.instanceId), end.interface))
            if target is None or m.type == "fastened" or (fam(other.instanceId), other.interface) == target:
                continue
            host = single.get(target[0])
            if host is None or host == end.instanceId:
                continue
            if any(x is not m and {(x.a.instanceId, x.a.interface), (x.b.instanceId, x.b.interface)} == {(end.instanceId, end.interface), (host, target[1])} for x in mates):
                continue  # this face is already mounted correctly; the mate's other end may be the misplaced one
            others = any(x is not m and other.instanceId in (x.a.instanceId, x.b.instanceId) for x in mates)
            if not others:
                continue  # the wrong partner is located only through this mate; leave it to the checks
            other.instanceId, other.interface = host, target[1]
            ctx.warnings.append(f"mate '{m.id}': {end.instanceId}.{end.interface} mounts on {host}.{target[1]}, not on the part the model chose")
            break


def _std_kind(part: PartDef) -> str | None:
    if part.kind != "standard" or not part.standard:
        return None
    entry = S.table()["standards"].get(part.standard.standard)
    return entry["kind"] if entry else None


def _collect_links(ctx: Ctx) -> None:
    for mate in ctx.design.assembly.mates:
        if mate.type not in ("fastened", "coaxial"):
            continue
        ends = [mate.a, mate.b]
        kinds = [_std_kind(ctx.parts[ctx.inst_part[e.instanceId]]) for e in ends]
        fast = [i for i, k in enumerate(kinds) if k in ("screw", "nut", "washer", "pin")]
        if mate.type == "coaxial" and not _is_hole_link(ctx, mate, fast):
            continue
        if len(fast) != 1:
            if len(fast) == 0:
                ctx.errors.append(f"fastened mate '{mate.id}' needs exactly one standard fastener end")
            continue
        f, h = ends[fast[0]], ends[1 - fast[0]]
        hole_part = ctx.parts[ctx.inst_part[h.instanceId]]
        if hole_part.kind != "custom":
            continue
        fam = ctx.families.get(hole_part.id)
        iface = h.interface
        if fam and iface.lower() in HOLE_ALIASES:
            iface = FAMILIES[fam].hole_interfaces[0] if FAMILIES[fam].hole_interfaces else iface
            h.interface = iface
        elif fam and FAMILIES[fam].hole_interfaces and mate.type == "fastened" and kinds[fast[0]] == "screw" and iface.lower() in FACE_NAMES:
            # a screw fastened to a holed part's face (block.top) goes through its holes, not one frame on the face
            iface = FAMILIES[fam].hole_interfaces[0]
            ctx.warnings.append(f"mate '{mate.id}': {f.instanceId} fastened to {h.instanceId}.{h.interface}; using its holes '{iface}'")
            h.interface = iface
        ctx.links.append(Link(mate.id, f.instanceId, ctx.inst_part[f.instanceId], h.instanceId, hole_part.id, iface))


INHERITED = "inherited from"


def _complete_bolted_joints(ctx: Ctx) -> None:
    """A bolt fastened to only one side of a known bolted joint (cap to block, head to block...)
    gets the mate to the other side, so both parts take its size and the thread counts as screwed in."""
    mates = ctx.design.assembly.mates
    partners: dict[str, set[str]] = {}
    for m in mates:
        partners.setdefault(m.a.instanceId, set()).add(m.b.instanceId)
        partners.setdefault(m.b.instanceId, set()).add(m.a.instanceId)
    partners_of = RL.thread_partners()
    sides = {**partners_of, **{v: k for k, v in partners_of.items()}}
    fam_of = lambda iid: ctx.families.get(ctx.inst_part.get(iid, ""), "")  # noqa: E731 - local lookup
    for m in list(mates):
        if m.type != "fastened":
            continue
        for bolt, hole in ((m.a, m.b), (m.b, m.a)):
            if _std_kind(ctx.parts[ctx.inst_part[bolt.instanceId]]) != "screw" or (fam_of(hole.instanceId), hole.interface) not in sides:
                continue
            other_fam, other_iface = sides[(fam_of(hole.instanceId), hole.interface)]
            if any(fam_of(i) == other_fam for i in partners.get(bolt.instanceId, ())):
                continue  # the model mated both sides
            target = next((i for i in sorted(partners.get(hole.instanceId, ())) if fam_of(i) == other_fam), None)
            if target is None:
                continue
            mates.append(Mate(id=f"{m.id}:joint", a=MateEnd(instanceId=bolt.instanceId, interface="thread"),
                              b=MateEnd(instanceId=target, interface=other_iface), type="fastened"))
            partners[bolt.instanceId].add(target)
            ctx.warnings.append(f"bolt '{bolt.instanceId}' also fastened to {target}.{other_iface}: it joins {hole.instanceId} to {target}")


def _inherit_params(ctx: Ctx) -> None:
    """Parts that bolt onto another part take its layout params (rules: inherit), so their holes
    line up by construction. User values win; inherited values are re-derived on every analysis."""
    def overridable(part: PartDef, name: str) -> bool:
        given = next((p for p in part.params if p.name == name), None)
        # a model guess (source default) on a part that bolts to another must not break the shared layout
        return (given is None or given.value in (None, "") or given.source == "default" or
                (given.measurement is not None and given.source != "user") or
                (given.source == "derived" and (given.rule or "").startswith(INHERITED)))

    # Bolt holes take the thread size of the screws the model fastened to them, so the size lives in one place.
    for link in ctx.links:
        screw = ctx.parts[link.fastener_part]
        name = RL.bolt_size_params().get(ctx.families.get(link.hole_part, ""), {}).get(link.hole_iface)
        if name and _std_kind(screw) == "screw" and overridable(ctx.parts[link.hole_part], name):
            size = _answered_size(screw) or S.parse_designation(screw.standard.designation)[0]
            if S.thread(size):
                hole = ctx.parts[link.hole_part]
                hole.params = [p for p in hole.params if p.name != name] + [
                    Param(name=name, label=name, value=size, source="derived", rule=f"{INHERITED} {screw.name} ({screw.id})")]
    partners: dict[str, set[str]] = {}
    for m in ctx.design.assembly.mates:
        pa, pb = ctx.inst_part[m.a.instanceId], ctx.inst_part[m.b.instanceId]
        partners.setdefault(pa, set()).add(pb)
        partners.setdefault(pb, set()).add(pa)
    for _ in range(3):  # chains: block -> head -> camshaft / valve cover
        for part in ctx.design.parts:
            for rule in RL.inherit_rules(ctx.families.get(part.id, "")):
                src = next((ctx.parts[q] for q in sorted(partners.get(part.id, ())) if ctx.families.get(q) == rule.from_family), None)
                if src is None:
                    continue
                sv = {p.name: p.value for p in src.params if p.value not in (None, "") and p.source != "missing"}
                for name, text in rule.expressions().items():
                    try:
                        value = rule_expr.evaluate(text, sv)
                    except (KeyError, TypeError, ValueError, ZeroDivisionError):
                        value = None
                    if value is None:
                        continue
                    if not overridable(part, name):
                        given = next(p.value for p in part.params if p.name == name)
                        if rule.strict and not _same_value(given, value):
                            ctx.gap(part.id, name, "conflict", f"{part.name} 的 {name} = {given} 与 {src.name} 的 {value} 不一致，两件用螺栓连接，布局必须一致", True,
                                    (f"{part.name} 的 {name} 用哪个值？", f"{part.name} 的孔位和外形跟随 {src.name}", [(f"{value}（跟随 {src.name}）", str(value), True), (str(given), str(given), False)]), rule.id)
                        continue
                    part.params = [p for p in part.params if p.name != name] + [
                        Param(name=name, label=name, value=value, source="derived", rule=f"{INHERITED} {src.name} ({src.id}) [{rule.id}]")]


def _piston_height_rule(ctx: Ctx, part: PartDef) -> None:
    """A piston must enclose its pin: at least one pin radius of wall below the pin bore and one
    pin diameter of crown above it. A height the model guessed is derived; a stated one is a conflict."""
    if ctx.families.get(part.id) != "piston":
        return
    v = ctx.values.get(part.id, {})
    try:
        h, pin_d = float(v["height_mm"]), float(v["pin_diameter_mm"])
        pin_z = v.get("pin_height_mm")
        need = float(pin_z) + 1.5 * pin_d if pin_z not in (None, "") else 2.5 * pin_d
    except (KeyError, TypeError, ValueError):
        return
    if h >= need - 1e-6:
        return
    rec = S.round_up(need, 5)
    rule = f"pin Ø{S.fmt(pin_d)}: wall of one pin radius below the pin bore and one pin diameter of crown above it"
    param = next(p for p in part.params if p.name == "height_mm")
    if param.source == "default":
        param.value, param.source, param.rule = rec, "derived", rule
        ctx.values[part.id]["height_mm"] = rec
        ctx.warnings.append(f"part '{part.id}': height_mm raised to {S.fmt(rec)} so the piston pin fits inside the piston")
        return
    ctx.gap(part.id, "height_mm", "conflict",
            f"{part.name} 高 {S.fmt(h)} mm，装不下 Ø{S.fmt(pin_d)} 的活塞销（至少需 {S.fmt(round(need, 1))} mm）", True,
            (f"{part.name} 高度改为多少？", rule, [(f"{S.fmt(rec)} mm", S.fmt(rec), True)]))


DECK_CLEARANCE_MM = 1.0


def _deck_rule(ctx: Ctx) -> None:
    """The piston crown at top dead centre (throw + rod length + crown above the pin) must stay
    below the block deck. A deck height the model guessed is derived; a stated one is a conflict."""
    by_fam: dict[str, list[PartDef]] = {}
    for part in ctx.design.parts:
        by_fam.setdefault(ctx.families.get(part.id, ""), []).append(part)
    if any(len(by_fam.get(f, [])) != 1 for f in ("engine_block", "crankshaft", "connecting_rod", "piston")):
        return
    block = by_fam["engine_block"][0]
    v = {f: ctx.values.get(by_fam[f][0].id, {}) for f in ("engine_block", "crankshaft", "connecting_rod", "piston")}
    try:
        h = float(v["piston"]["height_mm"])
        top = float(v["crankshaft"]["stroke_mm"]) / 2 + float(v["connecting_rod"]["center_distance_mm"]) + h - float(v["piston"].get("pin_height_mm") or 0.4 * h)
        deck = float(v["engine_block"]["deck_height_mm"])
    except (KeyError, TypeError, ValueError):
        return
    need = top + DECK_CLEARANCE_MM
    if deck >= need - 1e-6:
        return
    rec = S.round_up(need, 5)
    rule = f"stroke/2 + rod centre distance + piston crown above pin = {S.fmt(round(top, 2))} + {S.fmt(DECK_CLEARANCE_MM)} clearance"
    param = next(p for p in block.params if p.name == "deck_height_mm")
    if param.source == "default":
        param.value, param.source, param.rule = rec, "derived", rule
        ctx.values[block.id]["deck_height_mm"] = rec
        ctx.warnings.append(f"part '{block.id}': deck_height_mm raised to {S.fmt(rec)} so the pistons stay below the deck at top dead centre")
        return
    ctx.gap(block.id, "deck_height_mm", "conflict",
            f"活塞在上止点时顶面高 {S.fmt(round(top, 1))} mm，超出缸体高度 {S.fmt(deck)} mm，会顶到缸盖", True,
            ("缸体高度改为多少？", rule, [(f"{S.fmt(rec)} mm", S.fmt(rec), True)]))


FLANGE_CLEARANCE_MM = 2.0


def _crank_tail_rule(ctx: Ctx) -> None:
    """The crank's rear flange must sit outside the block and pan end walls. A tail length the model
    guessed is derived; a stated one is a conflict. Runs after the flange thickness is final."""
    blocks = [p for p in ctx.design.parts if ctx.families.get(p.id) == "engine_block"]
    cranks = [p for p in ctx.design.parts if ctx.families.get(p.id) == "crankshaft"]
    if len(blocks) != 1 or len(cranks) != 1:
        return
    crank = cranks[0]
    v = ctx.values.get(crank.id, {})
    try:
        end = engine_layout(ctx.values.get(blocks[0].id, {})).length / 2
        face = crank_flange_inner_face(v)
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        return
    short = end + FLANGE_CLEARANCE_MM - face
    if short <= 1e-6:
        return
    spacing = float(v["cylinder_spacing_mm"])
    tail = face - float(v["cylinders"]) * spacing / 2 + float(v.get("flange_thickness_mm") or 0.12 * spacing)
    rec = S.round_up(tail + short, 1)
    param = next((p for p in crank.params if p.name == "tail_length_mm"), None)
    rule = f"rear flange inner face {S.fmt(FLANGE_CLEARANCE_MM)} mm outside the block end wall at {S.fmt(round(end, 2))}"
    if param is None or param.source in ("default", "derived", "missing"):
        crank.params = [p for p in crank.params if p.name != "tail_length_mm"] + [
            Param(name="tail_length_mm", label="tail_length_mm", value=rec, source="derived", rule=rule)]
        ctx.values[crank.id]["tail_length_mm"] = rec
        ctx.warnings.append(f"part '{crank.id}': tail_length_mm set to {S.fmt(rec)} so the rear flange clears the block and pan end walls")
        return
    ctx.gap(crank.id, "tail_length_mm", "conflict",
            f"{crank.name} 后端轴伸 {S.fmt(float(param.value))} mm 太短，飞轮法兰会伸进缸体/油底壳端墙", True,
            (f"{crank.name} 后端轴伸改为多少？", rule, [(f"{S.fmt(rec)} mm", S.fmt(rec), True)]))


def _fill_positions(ctx: Ctx) -> None:
    """A custom part mated to an interface with several positions (main bearing saddles, crank
    pins, cam axes) gets one copy per position, so fastener counts derived from it come out right."""
    def frames(iid: str, iface: str) -> int:
        part = ctx.parts[ctx.inst_part[iid]]
        if part.kind != "custom" or part.id not in ctx.families:
            return 0
        try:
            return len(part_frames(ctx.families[part.id], ctx.values.get(part.id, {})).get(iface, ("", []))[1])
        except (KeyError, TypeError, ValueError, ZeroDivisionError):
            return 0

    sharing: dict[tuple[str, str], set[str]] = {}  # target interface -> instances mated to it
    for m in ctx.design.assembly.mates:
        for target, free in ((m.a, m.b), (m.b, m.a)):
            sharing.setdefault((target.instanceId, target.interface), set()).add(free.instanceId)
    for m in ctx.design.assembly.mates:
        if m.type == "fastened":
            continue
        na, nb = frames(m.a.instanceId, m.a.interface), frames(m.b.instanceId, m.b.interface)
        for target, free, n in ((m.a, m.b, na), (m.b, m.a, nb)):
            other = nb if target is m.a else na
            # several instances on one interface (intake and exhaust camshafts) share its positions
            if n > 1 and other == 1 and len(sharing[(target.instanceId, target.interface)]) == 1:
                need = n * ctx.inst_qty[target.instanceId]
                if ctx.inst_qty[free.instanceId] < need:
                    ctx.warnings.append(f"instance '{free.instanceId}': qty {ctx.inst_qty[free.instanceId]} raised to {need}, one per position of {target.instanceId}.{target.interface}")
                    _set_qty(ctx, free.instanceId, need)


def _same_value(a: Any, b: Any) -> bool:
    try:
        return abs(float(a) - float(b)) < 1e-6
    except (TypeError, ValueError):
        return str(a) == str(b)


def _hole_info(ctx: Ctx, link: Link) -> dict[str, Any]:
    """Hole size, type and clamp thickness of a link: typed mechanism holes, else the part's hole params."""
    hv = ctx.values.get(link.hole_part, {})
    hs = hole_sets(ctx.families.get(link.hole_part), hv).get(link.hole_iface)
    if not hs:
        fam = ctx.families.get(link.hole_part)
        tp = FAMILIES[fam].thickness_param if fam else None
        return {"hole_size": hv.get("hole_size"), "hole_type": hv.get("hole_type"), "hole_pattern": hv.get("hole_pattern"),
                "thick": hv.get(tp) if tp else None, "cb_depth": hv.get("counterbore_depth_mm")}
    return {"hole_size": hs.size, "hole_type": hs.type, "hole_pattern": "typed", "thick": hs.depth, "cb_depth": hs.seat}


def _head_standard_for(ctx: Ctx, part_id: str) -> str | None:
    for link in ctx.links:
        if link.hole_part == part_id:
            fp = ctx.parts[link.fastener_part]
            if _std_kind(fp) == "screw":
                return fp.standard.standard
    return None


def _survey_param(ctx: Ctx, part: PartDef, target: Param) -> Param:
    value, rule, issue = ctx.surveys[part.id, target.name]
    if issue:
        reason = ("Image measurements disagree beyond their uncertainty." if issue == "survey.conflict" else
                  "Confirm the image measurement: perspective or pixel uncertainty exceeds the survey tolerance.")
        options = sorted({round(s.valueMm, 3) for s in target.measurement.samples})
        ctx.gap(part.id, target.name, "conflict", reason, True,
                (f"{part.name}: {target.label or target.name} (mm)?", reason,
                 [(str(v), str(v), i == 0) for i, v in enumerate(options[:4])]), issue)
    return target.model_copy(update={"value": value, "rule": rule,
                                     "source": "missing" if value is None else "derived" if rule else "measured"})


def _custom_part(ctx: Ctx, part: PartDef) -> None:
    fam_name = ctx.families[part.id]
    fam = FAMILIES[fam_name]
    pb = Params(part)
    if ctx.estimated:
        # An unscaled photo gives no real size, so ignore any dimension or hole thread the model
        # guessed and let the family's typical values below decide them; feature counts and layout stay.
        pb.user = {k: v for k, v in pb.user.items() if v.source == "user" or not (k.endswith("_mm") or k == "hole_size")}
    typical = TYPICAL_SIZES.get(fam_name, {}) if ctx.estimated else {}
    known = {p.name for p in fam.params}
    for name in pb.user:
        if name not in known and name not in ("clearance_diameter_mm", "counterbore_diameter_mm", "counterbore_depth_mm", "countersink_diameter_mm", "countersink_depth_mm"):
            ctx.warnings.append(f"part '{part.id}': param '{name}' is not used by family '{fam_name}' and was dropped")

    targets = {p.name: p for p in part.params if p.measurement and (part.id, p.name) in ctx.surveys}
    refused = {p.name: p for p in part.params if not p.evidence and p.source == 'missing' and p.measurement and p.measurement.rejected}
    for dimension, selector in (("clearance_diameter_mm", "hole_size"), ("pitch_mm", "chain_number")):
        # Use an observed diameter/pitch only when no known designation or mating fastener decides it.
        if selector not in known or selector in pb.user or dimension not in targets or dimension in pb.user:
            continue
        if selector == 'hole_size' and (any(l.hole_part == part.id for l in ctx.links) or
                                        any(p.name == 'hole_type' and p.value == 'tapped' for p in part.params)):
            continue
        measured = _survey_param(ctx, part, targets[dimension])
        pb.put(dimension, measured.label or dimension, measured.value, measured.source, rule=measured.rule)
        if measured.rule:
            sizes = survey.designations(dimension, measured.value)
            if len(sizes) == 1:
                pb.user[selector] = Param(name=selector, value=sizes[0], source="derived", rule=f"{measured.rule} -> {sizes[0]}")

    for spec in fam.params:
        given = pb.user.get(spec.name)
        if not given and spec.name in refused:
            target = refused[spec.name]
            pb.put(spec.name, spec.label, None, 'missing', spec.unit, required=spec.is_required(pb.values))
            pb.out[-1].measurement = target.measurement
            ctx.gap(part.id, spec.name, 'missing', '; '.join(target.measurement.rejected), pb.out[-1].required,
                    _missing_question(ctx, part, spec, pb.values))
            continue
        if spec.name in targets and spec.unit == 'mm' and (not given or given.source == 'default'):
            p = _survey_param(ctx, part, targets[spec.name])
            pb.put(spec.name, spec.label, p.value, p.source, spec.unit, p.rule, spec.is_required(pb.values))
            pb.out[-1].measurement = p.measurement
            continue
        if given is not None:
            try:
                value = _coerce(spec.kind, given.value)
            except (TypeError, ValueError):
                pb.put(spec.name, spec.label, given.value, "user", spec.unit, required=spec.is_required(pb.values))
                # Keep the raw text visible in the param list, but out of the values later rules compute with.
                pb.values.pop(spec.name, None)
                ctx.gap(part.id, spec.name, "conflict", f"{spec.label} 的值 '{given.value}' 不是有效的数值", True,
                        (f"{part.name} 的{spec.label}是多少？", "当前值无法解析为数值", spec.options(pb.values) if spec.options else []))
                continue
            if spec.choices and value not in spec.choices:
                ctx.gap(part.id, spec.name, "conflict", f"{spec.label} '{value}' 不在可选范围 {spec.choices}", True,
                        (f"{part.name} 的{spec.label}选哪种？", "取值不在支持范围内", [(c, c, i == 0) for i, c in enumerate(spec.choices)]))
            pb.put(spec.name, spec.label, value, given.source, spec.unit, given.rule, spec.is_required(pb.values))
            continue
        required = spec.is_required(pb.values)
        if spec.default is not None and not required:
            pb.put(spec.name, spec.label, spec.default, "default", spec.unit, "family default", False)
            if spec.name == "hole_type" and pb.values.get("hole_pattern") not in (None, "none"):
                ctx.gap(part.id, spec.name, "assumption", f"{part.name} 孔类型未指定，按通孔（{spec.default}）处理", False)
            continue
        if required:
            if spec.name in typical:
                # Reverse survey without scale: fill the required dimension with the family typical
                # instead of asking, so the build proceeds and repeated runs match.
                pb.put(spec.name, spec.label, _coerce(spec.kind, typical[spec.name]), "default", spec.unit, "typical reverse-survey estimate", False)
                continue
            pb.put(spec.name, spec.label, None, "missing", spec.unit, required=True)
            options_values = pb.values
            if spec.name == "hole_size" and "clearance_diameter_mm" in pb.user:
                options_values = {**pb.values, "clearance_diameter_mm": pb.user["clearance_diameter_mm"].value}
            question = _missing_question(ctx, part, spec, options_values)
            ctx.gap(part.id, spec.name, "missing", f"{part.name} 缺少必填参数：{spec.label}", True, question)
        elif any(p.name == spec.name and p.evidence for p in part.params):
            pb.put(spec.name, spec.label, None, 'missing', spec.unit)

    if fam.hole_interfaces:
        _hole_rules(ctx, part, fam_name, pb)
    _shape_rules(ctx, part, fam_name, pb)
    _pin_hole_rules(ctx, part, fam_name, pb)

    if not part.material:
        part.material = DEFAULT_MATERIAL
        ctx.gap(part.id, "material", "assumption", f"{part.name} 材料未指定，按 {DEFAULT_MATERIAL} 假设", False)
    if not part.process:
        part.process = "machined"
    part.params = pb.out
    ctx.values[part.id] = pb.values
    part.interfaces = [i for i in _interfaces_safe(fam_name, pb.values)]


def _interfaces_safe(fam: str, values: dict[str, Any]):
    from .spec import PartInterface

    try:
        return [PartInterface(**i) for i in interfaces(fam, values)]
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        return []


def _feature_diameter(values: dict[str, Any]) -> float | None:
    for key in ("counterbore_diameter_mm", "clearance_diameter_mm", "tap_drill_diameter_mm"):
        if values.get(key):
            return float(values[key])
    return None


def _max_edge(values: dict[str, Any], feature: float, wall: float) -> float:
    """Largest corner edge distance that still leaves `wall` between adjacent holes."""
    sides = [float(values[k]) for k in ("length_mm", "width_mm") if values.get(k)]
    return (min(sides) - feature - wall) / 2 if sides else 1e9


def _edge_options(values: dict[str, Any], min_edge: float, d: float, feature: float) -> list[tuple[str, str, bool]]:
    """Edge distances inside the feasible range; empty when no edge distance can work."""
    wall = min_edge - feature / 2
    lo = S.round_up(min_edge, 1)
    hi = math.floor(_max_edge(values, feature, wall))
    if lo > hi:
        return []
    rec = min(max(S.round_up(feature / 2 + 0.75 * d, 1), lo), hi)
    candidates = sorted({c for c in (rec - 2, rec, rec + 2) if lo <= c <= hi})
    return [(f"{c:g} mm" + ("（推荐：留 {:g} mm 壁厚）".format(c - feature / 2) if c == rec else ""), f"{c:g}", c == rec) for c in candidates]


def _corner_holes_need_bigger_part(ctx: Ctx, part: PartDef, values: dict[str, Any], min_edge: float, feature: float, wall: float) -> bool:
    """When no edge distance fits, report the too-small sides instead of asking for an edge distance."""
    if min_edge <= math.floor(_max_edge(values, feature, wall)) or not values.get("length_mm") or not values.get("width_mm"):
        return False
    need = S.round_up(2 * min_edge + feature + wall, 5)
    for name, label in (("length_mm", "长度"), ("width_mm", "宽度")):
        side = float(values[name])
        if side < need:
            ctx.gap(part.id, name, "conflict",
                    f"{part.name} {label} {S.fmt(side)} mm 放不下四角 {_feature_text(values, feature)}：至少需要 {S.fmt(need)} mm", True,
                    (f"{part.name} 的{label}改为多少？", f"孔径加两侧壁厚和孔间距，{label}至少 {S.fmt(need)} mm；也可以改用更小的螺钉或减少孔数",
                     [(f"{S.fmt(need)} mm（推荐）", S.fmt(need), True), (f"{S.fmt(need + 10)} mm", S.fmt(need + 10), False)]))
    return True


def _nice(value: float) -> float:
    """Rounds to a preferred engineering number (1, 1.2, 1.5, 2, 2.5, 3, 4, 5, 6, 8 x 10^n)."""
    if value <= 0:
        return 1.0
    exp = 10 ** math.floor(math.log10(value))
    return min((m * exp for m in (1, 1.2, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10)), key=lambda c: abs(c - value))


def _design_scale(ctx: Ctx) -> float:
    """Median of the dimensions the user or the standards already fixed; 100 mm when none."""
    known = sorted(
        float(p.value)
        for part in ctx.design.parts
        for p in part.params
        if p.source in ("user", "standard") and (p.name.endswith("_mm")) and isinstance(p.value, (int, float)) and p.value >= 5
    )
    return known[len(known) // 2] if known else 100.0


def _generic_options(ctx: Ctx, spec, values: dict[str, Any]) -> list[tuple[str, str, bool]]:
    """Three candidate values with a recommendation for a required param that has no rule of its own.

    Workaround: the values are a scale heuristic from the dimensions already known, labelled as an
    estimate, so that every required question offers a choice and "accept recommended" makes progress.
    """
    if spec.kind == "int":
        return [(f"{n}", f"{n}", n == 4) for n in (2, 4, 6)]
    if spec.kind != "num":
        return []
    scale = _design_scale(ctx)
    name = spec.name
    ratio = 0.06 if "thickness" in name else 0.3 if "diameter" in name else 0.5 if "height" in name else 1.0
    rec = _nice(min(max(scale * ratio, 2.0), 2000.0))
    picks = sorted({_nice(rec * 0.67), rec, _nice(rec * 1.5)})
    return [(f"{c:g} mm" + ("（推荐，按已知尺寸估算）" if c == rec else ""), f"{c:g}", c == rec) for c in picks]


def _missing_question(ctx: Ctx, part: PartDef, spec, values: dict[str, Any]):
    text = f"{part.name} 的{spec.label}是多少？"
    why = f"{spec.label} 是建模必需的尺寸，原始需求里没有给出。"
    options = spec.options(values) if spec.options else []
    if not options and spec.name != "edge_distance_mm":
        options = _generic_options(ctx, spec, values)
        why += " 选项是按装配中已知尺寸估算的常用值，请按实际需要确认。"
    if spec.name == "edge_distance_mm":
        size = values.get("hole_size")
        t = S.thread(size) if size else None
        if t:
            feat = _derived_feature(ctx, part.id, values)
            min_edge = feat / 2 + max(WALL_MIN_MM, 0.25 * t["d"])
            text = f"{part.name} 四角 {size} 孔的孔心距边多少？"
            why = f"决定孔位。{_feature_text(values, feat)}，孔心距边至少 {min_edge:g} mm 才能保留 {max(WALL_MIN_MM, 0.25 * t['d']):g} mm 壁厚。"
            options = _edge_options(values, min_edge, t["d"], feat)
    if not options:
        options = _generic_options(ctx, spec, values)
    return text, why, options


def _derived_feature(ctx: Ctx, part_id: str, values: dict[str, Any]) -> float:
    size = values.get("hole_size")
    hole_type = values.get("hole_type")
    if hole_type == "counterbore":
        cb = S.counterbore(size)
        if cb:
            return cb[0]
    if hole_type == "tapped":
        t = S.thread(size)
        return t["d"] if t else 0
    return S.clearance_hole(size) or 0


def _feature_text(values: dict[str, Any], feat: float) -> str:
    kind = {"counterbore": "沉孔", "tapped": "螺纹孔", "clearance": "通孔"}.get(values.get("hole_type"), "孔")
    return f"{values.get('hole_size')} {kind}直径 Ø{feat:g}"


def _hole_rules(ctx: Ctx, part: PartDef, fam: str, pb: Params) -> None:
    v = pb.values
    if v.get("hole_pattern") in (None, "none"):
        return
    size = v.get("hole_size")
    if not size:
        # Keep a stated hole diameter while the size is open: it decides the recommended size.
        if "clearance_diameter_mm" in pb.user:
            pb.put("clearance_diameter_mm", "通孔直径", float(pb.user["clearance_diameter_mm"].value), "user")
        return
    t = S.thread(size)
    if not t:
        ctx.gap(part.id, "hole_size", "conflict", f"孔规格 {size} 不在螺纹表中", True,
                (f"{part.name} 的孔对应哪种螺纹规格？", "螺纹规格决定通孔和沉孔尺寸", [(s, s, s == "M6") for s in S.nearest_sizes("ISO 4762", size)]))
        return
    d = t["d"]
    hole_type = v.get("hole_type", "clearance")
    if hole_type in ("clearance", "counterbore", "countersink"):
        clr = S.clearance_hole(size)
        if "clearance_diameter_mm" not in pb.user and clr is None:
            pb.put("clearance_diameter_mm", "通孔直径", None, "missing", required=True)
            ctx.gap(part.id, "clearance_diameter_mm", "missing", f"ISO 273 通孔表没有 {size}，{part.name} 需给出通孔直径", True,
                    ("通孔直径用多少？", f"通孔需大于螺纹公称直径 {S.fmt(d)} mm（地脚螺栓按其 base_hole_mm）", []))
            return
        if "clearance_diameter_mm" not in pb.user:
            pb.put("clearance_diameter_mm", "通孔直径", clr, "derived", rule=f"ISO 273 medium: {size} -> {S.fmt(clr)}")
        else:
            pb.put("clearance_diameter_mm", "通孔直径", float(pb.user["clearance_diameter_mm"].value), "user")
            if v["clearance_diameter_mm"] < d:
                ctx.gap(part.id, "clearance_diameter_mm", "conflict", f"通孔 Ø{S.fmt(v['clearance_diameter_mm'])} 小于螺纹公称直径 {S.fmt(d)}", True,
                        ("通孔直径用多少？", "通孔必须大于螺钉直径", [(f"Ø{S.fmt(clr)}（ISO 273 medium）", S.fmt(clr), True)]))
    if hole_type == "counterbore":
        head_std = _head_standard_for(ctx, part.id) or "ISO 4762"
        if head_std != "ISO 4762":
            ctx.gap(part.id, "hole_type", "conflict", f"{head_std} 六角头螺栓没有沉孔规则（DIN 974-1 仅覆盖 ISO 4762 内六角螺钉）", True,
                    (f"{part.name} 的孔改成哪种？", "沉孔尺寸表只覆盖内六角圆柱头螺钉", [("通孔", "clearance", True), ("沉孔（改用 ISO 4762 螺钉）", "counterbore", False)]))
        else:
            cb_d, cb_h = S.counterbore(size)
            head = S.size_entry("ISO 4762", size)
            for name, label, value, rule in (
                ("counterbore_diameter_mm", "沉孔直径", cb_d, f"DIN 974-1 for ISO 4762 {size}: Ø{S.fmt(cb_d)}"),
                ("counterbore_depth_mm", "沉孔深度", cb_h, f"ISO 4762 {size} head height k={S.fmt(head['head_height'])} + 0.5 = {S.fmt(cb_h)}"),
            ):
                if name in pb.user:
                    pb.put(name, label, float(pb.user[name].value), "user")
                else:
                    pb.put(name, label, value, "derived", rule=rule)
            if v["counterbore_diameter_mm"] < head["head_diameter"] + 0.5:
                ctx.gap(part.id, "counterbore_diameter_mm", "conflict", f"沉孔 Ø{S.fmt(v['counterbore_diameter_mm'])} 放不下 {size} 螺钉头 Ø{S.fmt(head['head_diameter'])}", True,
                        ("沉孔直径用多少？", "沉孔需比螺钉头大至少 0.5 mm", [(f"Ø{S.fmt(cb_d)}（DIN 974-1）", S.fmt(cb_d), True)]))
            if v["counterbore_depth_mm"] < head["head_height"]:
                ctx.gap(part.id, "counterbore_depth_mm", "conflict", f"沉孔深 {S.fmt(v['counterbore_depth_mm'])} 小于螺钉头高 {S.fmt(head['head_height'])}，螺钉头会露出", True,
                        ("沉孔深度用多少？", "沉孔深度需不小于螺钉头高度", [(f"{S.fmt(cb_h)} mm", S.fmt(cb_h), True)]))
    if hole_type == "countersink":
        head_std = _head_standard_for(ctx, part.id) or "GB/T 70.3"
        sink = S.countersink(head_std, size)
        if sink is None:
            ctx.gap(part.id, "hole_type", "conflict", f"沉头孔需配 GB/T 68 或 GB/T 70.3 沉头螺钉，{head_std} {size} 没有沉头尺寸", True,
                    (f"{part.name} 的孔改成哪种？", "沉头孔按沉头螺钉头部 dk、k 加工", [("通孔", "clearance", True), ("沉孔（ISO 4762）", "counterbore", False)]))
        else:
            for name, label, value in (("countersink_diameter_mm", "沉头孔直径", sink[0]), ("countersink_depth_mm", "沉头孔深度", sink[1])):
                pb.put(name, label, value, "derived", rule=f"{head_std} {size}: head dk {S.fmt(sink[0])}, k {S.fmt(sink[1])}, 90°")
            thick = v.get(FAMILIES[fam].thickness_param) if FAMILIES[fam].thickness_param else None
            if thick is not None and float(thick) < sink[1] + 0.5 * d:
                ctx.gap(part.id, FAMILIES[fam].thickness_param, "conflict",
                        f"{part.name} 厚 {S.fmt(thick)} mm，{size} 沉头深 {S.fmt(sink[1])} mm，沉头下方不足 0.5d 材料", True,
                        ("零件厚度要加到多少？", "沉头孔下方需保留至少 0.5d 的材料承受螺钉预紧力",
                         [(f"{S.fmt(S.round_up(sink[1] + d, 1))} mm", S.fmt(S.round_up(sink[1] + d, 1)), True)]))
    if hole_type == "tapped":
        tap = round(d - t["pitch"], 2)
        pb.put("tap_drill_diameter_mm", "螺纹底孔直径", tap, "derived", rule=f"{size}: d - P = {S.fmt(d)} - {S.fmt(t['pitch'])} = {S.fmt(tap)}")
    if v.get("hole_pattern") == "corners" and fam in ("block", "plate"):
        pb.put("hole_count", "孔数", 4, "derived", None, "corners pattern -> 4 holes")

    feat = _feature_diameter(v) or d
    wall = max(WALL_MIN_MM, 0.25 * d)
    thick = v.get(FAMILIES[fam].thickness_param) if FAMILIES[fam].thickness_param else None
    if hole_type == "counterbore" and thick and v.get("counterbore_depth_mm"):
        remaining = float(thick) - float(v["counterbore_depth_mm"])
        if remaining < max(2.0, 0.5 * d):
            ctx.gap(part.id, FAMILIES[fam].thickness_param, "conflict",
                    f"{part.name} 厚 {S.fmt(thick)} mm，沉孔深 {S.fmt(v['counterbore_depth_mm'])} mm 后只剩 {S.fmt(remaining)} mm 夹紧厚度", True,
                    ("零件厚度要加到多少？", "沉孔下方需保留至少 0.5d 的材料承受螺钉预紧力",
                     [(f"{S.fmt(S.round_up(float(v['counterbore_depth_mm']) + d, 5))} mm", S.fmt(S.round_up(float(v["counterbore_depth_mm"]) + d, 5)), True)]))

    if v.get("hole_pattern") == "corners" and fam in ("block", "plate"):
        min_edge = feat / 2 + wall
        if _corner_holes_need_bigger_part(ctx, part, v, min_edge, feat, wall):
            ctx.drop_gap(part.id, "edge_distance_mm")
        elif v.get("edge_distance_mm") is not None:
            e = float(v["edge_distance_mm"])
            if e < min_edge - 1e-9:
                ctx.gap(part.id, "edge_distance_mm", "conflict",
                        f"孔心距边 {S.fmt(e)} mm 太小：{_feature_text(v, feat)}，至少需要 {S.fmt(min_edge)} mm（壁厚 {S.fmt(wall)} mm）", True,
                        (f"{part.name} 孔心距边改为多少？", f"{_feature_text(v, feat)}，孔边到外缘需保留 {S.fmt(wall)} mm 壁厚", _edge_options(v, min_edge, d, feat)))
            elif e > _max_edge(v, feat, wall) + 1e-9:
                ctx.gap(part.id, "edge_distance_mm", "conflict",
                        f"孔心距边 {S.fmt(e)} mm 太大：相邻孔之间不足 {S.fmt(feat + wall)} mm", True,
                        (f"{part.name} 孔心距边改为多少？", "孔距过近会让相邻孔连通", _edge_options(v, min_edge, d, feat)))

    if v.get("hole_pattern") == "bolt_circle" and v.get("bolt_circle_diameter_mm") and v.get("hole_count"):
        import math

        pcd = float(v["bolt_circle_diameter_mm"])
        n = int(v["hole_count"])
        outer = float(v.get("outer_diameter_mm") or min(float(v.get("length_mm") or 0), float(v.get("width_mm") or 0)))
        bore = float(v.get("bore_diameter_mm") or v.get("center_bore_diameter_mm") or 0)
        chord = pcd * math.sin(math.pi / n) if n > 1 else 1e9
        problems = []
        if chord < feat + wall:
            problems.append(f"{n} 个孔在 Ø{S.fmt(pcd)} 圆上间距 {chord:.1f} mm，小于 {S.fmt(feat + wall)} mm")
        if outer and (outer - pcd) / 2 < feat / 2 + wall:
            problems.append(f"孔到外缘距离 {(outer - pcd) / 2:.1f} mm 不足 {S.fmt(feat / 2 + wall)} mm")
        if bore and (pcd - bore) / 2 < feat / 2 + wall:
            problems.append(f"孔到中心孔距离 {(pcd - bore) / 2:.1f} mm 不足 {S.fmt(feat / 2 + wall)} mm")
        if problems:
            lo = bore + feat + 2 * wall
            hi = outer - feat - 2 * wall if outer else pcd * 2
            rec = S.round_up((lo + hi) / 2, 1)
            ctx.gap(part.id, "bolt_circle_diameter_mm", "conflict", "；".join(problems), True,
                    ("孔分布圆直径改为多少？", f"可行范围约 Ø{lo:.1f} - Ø{hi:.1f} mm", [(f"Ø{S.fmt(rec)} mm", S.fmt(rec), True)]))


def _pin_hole_rules(ctx: Ctx, part: PartDef, fam: str, pb: Params) -> None:
    """Locating pin holes take a GB/T 117 diameter and must clear the corner screw holes."""
    v = pb.values
    if fam not in ("block", "plate") or not v.get("pin_diameter_mm") or not v.get("length_mm"):
        return
    dp = float(v["pin_diameter_mm"])
    sizes = sorted({float(s.split("x")[0]) for s in S.available_sizes("GB/T 117")})
    if dp not in sizes:
        near = sorted(sizes, key=lambda x: abs(x - dp))[:3]
        ctx.gap(part.id, "pin_diameter_mm", "conflict", f"GB/T 117 圆锥销没有小端直径 {S.fmt(dp)} mm", True,
                ("定位销直径用多少？", "GB/T 117 圆锥销小端直径系列", [(f"{S.fmt(x)} mm", S.fmt(x), i == 0) for i, x in enumerate(near)]))
        return
    if v.get("hole_pattern") != "corners" or v.get("edge_distance_mm") is None or not v.get("width_mm"):
        return
    wall = max(WALL_MIN_MM, 0.25 * dp)
    gap = float(v["width_mm"]) / 2 - float(v["edge_distance_mm"])
    feat = _feature_diameter(v) or (S.thread(v.get("hole_size") or "") or {"d": 0})["d"]
    need = (feat + dp) / 2 + wall
    if gap < need - 1e-9:
        rec = S.round_up(2 * (float(v["edge_distance_mm"]) + need), 5)
        ctx.gap(part.id, "width_mm", "conflict",
                f"定位销孔（x = ±{S.fmt(pin_hole_x(v))}，中线上）与角部螺钉孔中心距 {S.fmt(round(gap, 2))} mm，小于 {S.fmt(round(need, 2))} mm", True,
                (f"{part.name} 宽度改为多少？", "两个定位销孔在长度方向中线上，与角部螺钉孔同一 x 位置，孔间需留壁厚", [(f"{S.fmt(rec)} mm", S.fmt(rec), True)]))


def _shape_rules(ctx: Ctx, part: PartDef, fam: str, pb: Params) -> None:
    v = pb.values
    for p in pb.out:
        if p.unit == "mm" and isinstance(p.value, (int, float)) and p.value < 0:
            ctx.gap(part.id, p.name, "conflict", f"{p.label} 不能为负数", True)
    positive = [s.name for s in FAMILIES[fam].params if s.is_required(v) and s.unit == "mm"]
    for name in positive:
        if v.get(name) is not None and float(v[name]) <= 0:
            ctx.gap(part.id, name, "conflict", f"{name} 必须大于 0", True)
    mech = FAMILIES[fam].mechanism
    if mech and mech.conflicts:
        for name, message, options in mech.conflicts(v):
            label = next((s.label for s in mech.params if s.name == name), name)
            ctx.gap(part.id, name, "conflict", message, True, (f"{label}改为多少？", "按标准表取值", options) if options else None)
    if mech and mech.looked_up and not any(g.partId == part.id and g.required for g in ctx.gaps):
        for name, label, value, unit, rule in mech.looked_up(v):
            if name not in pb.user:
                pb.put(name, label, value, "standard", unit, rule, False)
    if fam == "spacer" and v.get("inner_diameter_mm") and v.get("outer_diameter_mm"):
        if float(v["inner_diameter_mm"]) >= float(v["outer_diameter_mm"]) - 1:
            ctx.gap(part.id, "inner_diameter_mm", "conflict", "内径必须比外径至少小 1 mm", True)
    if fam == "flange" and v.get("bore_diameter_mm") and v.get("outer_diameter_mm"):
        if float(v["bore_diameter_mm"]) >= float(v["outer_diameter_mm"]):
            ctx.gap(part.id, "bore_diameter_mm", "conflict", "中心孔直径必须小于外径", True)
        hub = float(v.get("hub_diameter_mm") or 0)
        if hub and not (float(v["bore_diameter_mm"]) < hub <= float(v["outer_diameter_mm"])):
            ctx.gap(part.id, "hub_diameter_mm", "conflict", "凸台直径需大于中心孔、不大于外径", True)
    if fam == "engine_block" and v.get("main_caps", "yes") != "no" and all(v.get(k) for k in ("cylinders", "bore_diameter_mm", "bore_spacing_mm", "width_mm")):
        L = engine_layout(v)
        need = max(abs(y) for _, y in L.pan_bolt_xy) + 0.85 * S.thread(L.pan_bolt)["d"] + 3
        if float(v["width_mm"]) < 2 * need - 1e-6:
            rec = S.fmt(S.round_up(2 * need, 10))
            ctx.gap(part.id, "width_mm", "conflict",
                    f"缸体宽 {S.fmt(float(v['width_mm']))} mm 放不下曲轴箱（半径 {S.fmt(L.trench_r)} mm，由行程和连杆大头决定）外侧的油底壳螺栓，至少需要 {S.fmt(round(2 * need, 1))} mm", True,
                    ("缸体宽度改为多少？", "连杆大头回转半径决定曲轴箱大小，油底壳螺栓要落在它外侧", [(f"{rec} mm", rec, True)]))
    if fam == "shaft" and v.get("chamfer_mm") and v.get("diameter_mm"):
        if float(v["chamfer_mm"]) >= float(v["diameter_mm"]) / 4:
            ctx.gap(part.id, "chamfer_mm", "conflict", "倒角不能超过直径的 1/4", True)
    if fam == "bracket" and v.get("thickness_mm"):
        t = float(v["thickness_mm"])
        for name in ("height_mm", "base_length_mm"):
            if v.get(name) and float(v[name]) <= t:
                ctx.gap(part.id, name, "conflict", f"{name} 必须大于板厚 {S.fmt(t)} mm", True)
        if v.get("hole_pattern") == "per_leg" and v.get("edge_distance_mm") and v.get("width_mm") and v.get("hole_size"):
            feat = _feature_diameter(v) or 0
            d = (S.thread(v["hole_size"]) or {"d": 0})["d"]
            min_edge = feat / 2 + max(WALL_MIN_MM, 0.25 * d)
            if float(v["edge_distance_mm"]) < min_edge:
                ctx.gap(part.id, "edge_distance_mm", "conflict", f"孔心距侧边至少 {S.fmt(min_edge)} mm", True,
                        ("孔心距侧边改为多少？", "保留壁厚", _edge_options(v, min_edge, d, feat)))


def _std_param_name(key: str) -> str:
    return "thread_d_mm" if key == "d" else f"{key}_mm"


def _answered_size(part: PartDef) -> str | None:
    """A size set as a param by the user or model (e.g. answering "use a bigger screw"); it replaces
    the designation's size. Sizes the analysis wrote back carry a rule and do not count."""
    p = next((p for p in part.params if p.name == "size" and p.source == "user" and not p.rule and p.value not in (None, "")), None)
    return S.parse_designation(str(p.value))[0] if p else None


def _standard_part(ctx: Ctx, part: PartDef) -> None:
    ref = part.standard
    std = ref.standard
    entry = S.table()["standards"][std]
    kind = entry["kind"]
    pb = Params(part)
    size, des_len = S.parse_designation(ref.designation)
    if _answered_size(part) not in (None, size):
        size, des_len = _answered_size(part), None
        ref.designation = size
    if any(p.name == "length_mm" and p.source in ("derived", "missing") for p in part.params):
        des_len = None  # the length in the designation was written by an earlier analysis, not the user
    row = S.size_entry(std, size)
    dropped = [n for n in pb.user if n not in ("length_mm", "thread_into", "size")]
    if dropped:
        ctx.warnings.append(f"part '{part.id}': standard dimensions come from the {std} table; ignored {', '.join(dropped)}")
    attrs = dict(entry.get("default_attributes", {}))
    attrs.update(ref.attributes or {})
    ref.attributes = attrs
    grade = attrs.get("grade")
    if grade and entry.get("grades") and grade not in entry["grades"]:
        ctx.gap(part.id, "grade", "assumption", f"{std} 性能等级 {grade} 不在常用等级 {entry['grades']} 中", False)
    if row is None:
        pb.put("size", "规格", size, "user", None, required=True)
        ctx.gap(part.id, "size", "conflict", f"{std} 表中没有规格 {size}", True,
                (f"{part.name} 用哪个规格？", f"{std} 表中可用规格：{', '.join(S.available_sizes(std))}",
                 [(s, s, i == 0) for i, s in enumerate(S.nearest_sizes(std, size))]))
        part.params = pb.out
        return
    pb.size_default = _model_chosen_size(ctx, part, pb, std)
    pb.put("size", "规格", size, "default" if pb.size_default else "user", None, rule=f"{std} designation", required=True)
    for key, value in row.items():
        if key == "lengths" or (kind == "pin" and key == "length"):
            continue
        name = _std_param_name(key)
        pb.put(name, S.PARAM_LABELS.get(key, key), value, "standard", "mm" if key != "pitch" else "mm", rule=f"{std} {size}")
    if kind == "pin":
        pb.put("length_mm", "长度", row["length"], "standard", rule=f"{std} {size}")
    if kind == "screw":
        _screw_length(ctx, part, std, size, row, des_len, pb)
    elif kind in ("nut", "washer"):
        for link in ctx.links:
            if link.fastener_part == part.id:
                hole_size = ctx.values.get(link.hole_part, {}).get("hole_size")
                if hole_size and hole_size != size:
                    ctx.gap(link.hole_part, "hole_size", "conflict", f"{part.name} 规格 {size} 与孔规格 {hole_size} 不一致", True,
                            ("孔规格用哪个？", "螺母/垫圈必须与孔和螺钉同规格", [(size, size, True), (hole_size, hole_size, False)]))
    part.params = pb.out
    part.interfaces = []
    from .spec import PartInterface

    for name, typ in STANDARD_INTERFACES.get(kind, []):
        part.interfaces.append(PartInterface(name=name, type=typ, value=row.get("d") or row.get("inner_diameter") or row.get("diameter"), rule=f"{std} {size}"))
    if not part.material:
        part.material = attrs.get("material") or f"steel, grade {grade}" if grade else attrs.get("material")
    ctx.values[part.id] = pb.values


def _screw_length(ctx: Ctx, part: PartDef, std: str, size: str, row: dict[str, Any], des_len: float | None, pb: Params) -> None:
    user_len = None
    len_source = "default" if getattr(pb, "size_default", False) else "user"
    if "length_mm" in pb.user:
        try:
            user_len = float(pb.user["length_mm"].value)
        except (TypeError, ValueError):
            user_len = None
    elif des_len is not None:
        user_len = des_len
    lengths = row["lengths"]
    links = [l for l in ctx.links if l.fastener_part == part.id] + _partner_links(ctx, part)
    clamp_link = None
    clamp = None
    tapped_material = None
    tapped_link = None
    stack: list[Link] = []
    for link in links:
        hv = _hole_info(ctx, link)
        hole_size = hv.get("hole_size")
        if hole_size and hole_size != size:
            ctx.gap(link.hole_part, "hole_size", "conflict", f"螺钉 {size} 与 {ctx.parts[link.hole_part].name} 的孔规格 {hole_size} 不一致", True,
                    ("孔和螺钉统一用哪个规格？", "螺钉必须与通孔/沉孔规格一致", [(size, size, True), (hole_size, hole_size, False)]))
        if hv.get("hole_type") == "tapped":
            tapped_material = _material_class(ctx.parts[link.hole_part].material) or "steel"
            tapped_link = link
        else:
            stack.append(link)
    # Head-side part: the first clamped part with its own hole pattern; "match" parts follow it.
    own = [l for l in stack if _hole_info(ctx, l).get("hole_pattern") != "match"]
    clamp_link = (own or stack or [None])[0]
    if clamp_link is not None:
        clamp = 0.0
        for link in stack:
            hi = _hole_info(ctx, link)
            if hi["thick"] is None:
                clamp = None
                break
            clamp += float(hi["thick"])
            if link is clamp_link and hi.get("hole_type") == "counterbore":
                clamp -= float(hi.get("cb_depth") or 0)
        hv = ctx.values.get(clamp_link.hole_part, {})
        fam = ctx.families.get(clamp_link.hole_part)
        expected = len(hole_frames_safe(fam, hv).get(clamp_link.hole_iface, [])) * _inst_qty_of_part(ctx, clamp_link.hole_part) if fam else 0
        if expected:
            _derive_fastener_qty(ctx, part, pb, clamp_link, expected)
        for link in own[1:]:
            ov = ctx.values.get(link.hole_part, {})
            ofam = ctx.families.get(link.hole_part)
            n_other = len(hole_frames_safe(ofam, ov).get(link.hole_iface, []))
            n_head = len(hole_frames_safe(fam, hv).get(clamp_link.hole_iface, []))
            if n_other != n_head:
                other = ctx.parts[link.hole_part].name
                ctx.gap(link.hole_part, "hole_pattern", "conflict",
                        f"{other} 有 {n_other} 个孔，{ctx.parts[clamp_link.hole_part].name} 有 {n_head} 个孔，同一组螺钉穿过两者，孔位无法对齐", True,
                        (f"{other} 的孔位怎么定？", "同一组螺钉穿过的零件孔位必须重合",
                         [(f"跟随 {ctx.parts[clamp_link.hole_part].name} 的孔位开孔", "match", True), ("保持现有孔布局", str(ov.get("hole_pattern")), False)]))
    nuts, washers = _paired_nuts(ctx, part, {l.hole_part for l in stack})

    def designation(length: float | None) -> None:
        part.standard.designation = f"{size}x{S.fmt(length)}" if length else size

    if clamp is None:
        if user_len is None:
            pb.put("length_mm", "公称长度", None, "missing", required=True)
            ctx.gap(part.id, "length_mm", "missing", f"{part.name} 缺少公称长度", True,
                    (f"{part.name} 用多长？", f"{std} {size} 可选长度：{', '.join(S.fmt(x) for x in lengths)}", [(f"{size}x{S.fmt(x)}", S.fmt(x), False) for x in lengths[:5]]))
        else:
            _put_user_length(ctx, part, std, size, user_len, lengths, pb, len_source)
        designation(user_len)
        return

    materials = S.engagement_materials()
    if nuts and not tapped_material:
        t = S.thread(size)
        nut_m = float(S.size_entry(nuts[0].standard.standard, size)["thickness"]) if S.size_entry(nuts[0].standard.standard, size) else 0.8 * t["d"]
        washer_h = sum(float((S.size_entry(w.standard.standard, size) or {}).get("thickness", 0)) for w in washers)
        need = clamp + washer_h + nut_m + 2 * t["pitch"]
        rule = f"through bolt: clamp {S.fmt(clamp)} + washers {S.fmt(washer_h)} + nut m {S.fmt(nut_m)} + 2P {S.fmt(2 * t['pitch'])} = {S.fmt(need)}"
        _finish_length(ctx, part, std, size, user_len, lengths, pb, len_source, clamp, need, rule, clamp_link, designation)
        return
    if tapped_material:
        mat = tapped_material
        mat_rule = f"拧入同装配中的螺纹孔件（{materials[mat]['label']}）"
    else:
        raw = pb.user.get("thread_into")
        mat = _match_material(raw.value) if raw else None
        mat_rule = None
        if raw and mat:
            pb.put("thread_into", "螺钉拧入件材料", mat, "user", None, required=True)
        elif user_len is None:
            pb.put("thread_into", "螺钉拧入件材料", None, "missing", None, required=True)
            options = []
            for key, m in materials.items():
                need = clamp + S.min_engagement(size, key)
                length = S.pick_length(std, size, need)
                label = f"{m['label']}制螺纹件 → {size}x{S.fmt(length)}" if length else f"{m['label']}制螺纹件（无足够长的标准长度）"
                options.append((label, key, key == "steel"))
            ctx.gap(part.id, "thread_into", "missing",
                    f"{part.name} 拧入什么零件未知，决定螺钉长度（夹紧长度 {S.fmt(clamp)} mm + 旋合长度）", True,
                    (f"{part.name} 拧进什么材料的螺纹件？",
                     f"螺钉穿过 {ctx.parts[clamp_link.hole_part].name} 的夹紧长度 {S.fmt(clamp)} mm，旋合长度按拧入件材料取 1.0d（钢）到 2.0d（铝），决定螺钉长度。",
                     options))
        else:
            mat = "steel"
            pb.put("thread_into", "螺钉拧入件材料", mat, "default", None, "assumed steel (1.0d engagement)")
            ctx.gap(part.id, "thread_into", "assumption", f"{part.name} 拧入件材料未指定，按钢件（旋合 1.0d）校核长度", False)
    if mat is None:
        pb.put("length_mm", "公称长度", None, "missing", rule="depends on thread_into", required=True)
        designation(None)
        return
    engagement = S.min_engagement(size, mat)
    need = clamp + engagement
    rule = f"clamp {S.fmt(clamp)} + engagement {S.fmt(materials[mat]['factor'])}d={S.fmt(engagement)} ({materials[mat]['label']}) = {S.fmt(need)}"
    if mat_rule:
        rule = f"{mat_rule}; {rule}"
    _finish_length(ctx, part, std, size, user_len, lengths, pb, len_source, clamp, need, rule, clamp_link, designation)
    if tapped_link is not None and pb.values.get("length_mm") is not None:
        _tapped_depth_rule(ctx, part, tapped_link, float(pb.values["length_mm"]) - clamp)


def _tapped_depth_rule(ctx: Ctx, screw: PartDef, link: Link, into: float) -> None:
    """The threaded-in length must fit the tapped hole; a screw that would run out of the back of a
    flange hits whatever is behind it. Only holes whose depth is a free param (rules: bolted_joint depth_param)."""
    name = RL.tapped_depth_params().get((ctx.families.get(link.hole_part, ""), link.hole_iface))
    depth = _hole_info(ctx, link)["thick"]
    if name is None or depth is None or float(depth) >= into - 1e-6:
        return
    hole = ctx.parts[link.hole_part]
    rec = S.round_up(into + 2, 1)
    param = next((p for p in hole.params if p.name == name), None)
    if param is None or param.source in ("default", "derived", "missing"):
        hole.params = [p for p in hole.params if p.name != name] + [
            Param(name=name, label=name, value=rec, source="derived", rule=f"{screw.name} threads {S.fmt(round(into, 2))} mm in, + 2 mm")]
        ctx.values.setdefault(hole.id, {})[name] = rec
        ctx.warnings.append(f"part '{hole.id}': {name} raised to {S.fmt(rec)} so {screw.id} does not run out of its tapped holes")
        return
    ctx.gap(hole.id, name, "conflict", f"{hole.name} 的螺纹孔深 {S.fmt(float(depth))} mm，{screw.name} 拧入 {S.fmt(round(into, 2))} mm，会从背面穿出", True,
            (f"{hole.name} 的 {name} 改为多少？", "螺纹孔深度需不小于螺钉拧入长度", [(f"{S.fmt(rec)} mm", S.fmt(rec), True)]))


def _finish_length(ctx, part, std, size, user_len, lengths, pb, len_source, clamp, need, rule, clamp_link, designation) -> None:
    """Validate a stated length or pick the preferred length >= need; record clamp and minimum length."""
    pb.put("clamp_length_mm", "夹紧长度", clamp, "derived", rule=f"clamped parts from {ctx.parts[clamp_link.hole_part].name} down, minus counterbore depth")
    pb.put("min_length_mm", "最小螺钉长度", round(need, 3), "derived", rule=rule)
    if user_len is not None and len_source == "default" and ("length_mm" not in pb.user or pb.user["length_mm"].source == "default"):
        user_len = None  # the length in a designation the model picked is a guess: derive it from the joint
    if user_len is not None:
        _put_user_length(ctx, part, std, size, user_len, lengths, pb, len_source)
        if user_len < clamp:
            ctx.gap(part.id, "length_mm", "conflict", f"螺钉长 {S.fmt(user_len)} mm 小于夹紧长度 {S.fmt(clamp)} mm", True,
                    (f"{part.name} 改用多长？", rule, _length_options(std, size, need)))
        elif user_len < need - 1e-6:
            ctx.gap(part.id, "length_mm", "conflict",
                    f"螺钉长 {S.fmt(user_len)} mm 短于所需 {S.fmt(need)} mm（夹紧 {S.fmt(clamp)} mm，{rule}）", True,
                    (f"{part.name} 改用多长？", rule, _length_options(std, size, need)))
        designation(user_len)
        return
    length = S.pick_length(std, size, need)
    if length is None:
        pb.put("length_mm", "公称长度", None, "missing", required=True)
        ctx.gap(part.id, "size", "conflict", f"{std} {size} 的标准长度最长 {S.fmt(max(lengths))} mm，不够所需 {S.fmt(need)} mm", True,
                (f"{part.name} 改用哪个规格？", f"{rule}；更大规格的标准长度更长（拧入深度随直径增加）", _bigger_size_options(std, size, need)))
        designation(None)
        return
    pb.put("length_mm", "公称长度", length, "derived", rule=f"{rule} -> {std} preferred length {S.fmt(length)}", required=True)
    designation(length)


def _put_user_length(ctx, part, std, size, user_len, lengths, pb, source):
    pb.put("length_mm", "公称长度", user_len, source, required=True, rule=f"{std} {size} preferred lengths")
    if user_len not in lengths:
        ctx.gap(part.id, "length_mm", "conflict", f"{std} {size} 没有 {S.fmt(user_len)} mm 这个标准长度", True,
                (f"{part.name} 用哪个标准长度？", f"可选：{', '.join(S.fmt(x) for x in lengths)}", _length_options(std, size, user_len)))


def _bigger_size_options(std: str, size: str, need: float) -> list[tuple[str, str, bool]]:
    """Larger sizes whose longest standard length covers the need, which grows with the engagement (about 2d)."""
    d0 = (S.thread(size) or {"d": 0})["d"]
    out = []
    for other in S.available_sizes(std):
        t = S.thread(other)
        lengths = (S.size_entry(std, other) or {}).get("lengths", [])
        if t and t["d"] > d0 and lengths and max(lengths) >= need + 2 * (t["d"] - d0):
            out.append((other, other, not out))
    return out[:3]


def _length_options(std: str, size: str, need: float) -> list[tuple[str, str, bool]]:
    entry = S.size_entry(std, size) or {}
    ok = [x for x in entry.get("lengths", []) if x >= need - 1e-6][:3]
    return [(f"{size}x{S.fmt(x)}", S.fmt(x), i == 0) for i, x in enumerate(ok)]


def _match_material(value: Any) -> str | None:
    text = str(value).strip().lower()
    mats = S.engagement_materials()
    if text in mats:
        return text
    for key, m in mats.items():
        if m["label"] in text:
            return key
    return _material_class(text)


def hole_frames_safe(fam: str | None, values: dict[str, Any]) -> dict[str, list]:
    try:
        return hole_frames(fam, values) if fam else {}
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        return {}


def _inst_qty_of_part(ctx: Ctx, part_id: str) -> int:
    return sum(q for iid, q in ctx.inst_qty.items() if ctx.inst_part[iid] == part_id) or 1


def _layout_axis_offsets(ctx: Ctx) -> None:
    """Parts on an axis the engine layout places (rules: layout_axis) take no offset along it."""
    for m in ctx.design.assembly.mates:
        if not m.offset:
            continue
        for end in (m.a, m.b):
            pid = ctx.inst_part.get(end.instanceId, "")
            if (ctx.families.get(pid), end.interface) in RL.layout_axes():
                ctx.warnings.append(f"mate '{m.id}': offset {S.fmt(float(m.offset))} dropped, {pid}.{end.interface} positions come from the engine layout")
                m.offset = 0
                break


def _check_mates(ctx: Ctx) -> None:
    names = {pid: {i.name for i in p.interfaces} for pid, p in ctx.parts.items()}
    for mate in ctx.design.assembly.mates:
        for end in (mate.a, mate.b):
            pid = ctx.inst_part.get(end.instanceId)
            part = ctx.parts.get(pid)
            if not part:
                continue
            if end.interface in names[pid]:
                continue
            if part.kind == "standard" and (end.interface.lower() in FASTENER_IFACE_ALIASES or _std_kind(part) in ("screw", "nut", "washer", "pin")):
                canonical = {"screw": "thread", "nut": "thread", "washer": "bore"}.get(_std_kind(part) or "", "axis")
                end.interface = canonical if canonical in names[pid] else next(iter(names[pid]), end.interface)
                continue
            if part.kind == "custom" and end.interface.lower() in HOLE_ALIASES:
                holes = [n for n in names[pid] if n.endswith("holes")]
                if holes:
                    end.interface = holes[0]
                    continue
            if any(g.required and g.partId == pid for g in ctx.gaps):
                continue  # interfaces appear once the part's required params are known
            ctx.errors.append(
                f"mate '{mate.id}': instance '{end.instanceId}' has no interface '{end.interface}' (available: {', '.join(sorted(names[pid])) or 'none'})"
            )


# ---- assembly rules: locating, fastener quantities, through bolts, limits ------------------

COUNT_LIMITS = {"blade_count": (2, 120), "cylinders": (1, 16), "hole_count": (1, 200), "lobe_count": (1, 32), "holes_per_leg": (1, 20)}
MAX_SIZE_MM = 5000.0
MAX_THICKNESS_MM = 500.0
LOCATING_HINT = (
    "Add a locating mate for each: fastened into a part's holes, coincident to a face (top/bottom/left/right/front/back), "
    "coaxial or revolute to an axis or bore (with offset/angle), prismatic for slides."
)


def _is_hole_link(ctx: Ctx, mate, fast: list[int]) -> bool:
    """A coaxial mate between a fastener and a custom part's hole interface behaves like fastened."""
    if len(fast) != 1:
        return False
    end = [mate.a, mate.b][1 - fast[0]]
    part = ctx.parts[ctx.inst_part[end.instanceId]]
    fam = ctx.families.get(part.id)
    if part.kind != "custom" or not fam or not FAMILIES[fam].hole_interfaces:
        return False
    return end.interface in FAMILIES[fam].hole_interfaces or end.interface.lower() in HOLE_ALIASES


def _instances_of(ctx: Ctx, part_id: str) -> list[str]:
    return [iid for iid, pid in ctx.inst_part.items() if pid == part_id]


def _direct_partners(ctx: Ctx, iids: list[str], kinds: tuple[str, ...]) -> list[str]:
    """Instances of the given standard kinds joined to any of iids by a fastened or coaxial mate."""
    out: list[str] = []
    for m in ctx.design.assembly.mates:
        if m.type not in ("fastened", "coaxial"):
            continue
        for end, other in ((m.a, m.b), (m.b, m.a)):
            if end.instanceId in iids and other.instanceId in ctx.inst_part:
                if _std_kind(ctx.parts[ctx.inst_part[other.instanceId]]) in kinds and other.instanceId not in out:
                    out.append(other.instanceId)
    return out


def _partner_links(ctx: Ctx, part: PartDef) -> list[Link]:
    """Holes clamped through a nut or washer that is mated directly to this screw."""
    iids = _instances_of(ctx, part.id)
    own = {l.hole_part for l in ctx.links if l.fastener_part == part.id}
    out: list[Link] = []
    for partner in _direct_partners(ctx, iids, ("nut", "washer")):
        for l in ctx.links:
            if l.fastener_inst == partner and l.hole_part not in own:
                own.add(l.hole_part)
                out.append(Link(l.mate_id, iids[0], part.id, l.hole_inst, l.hole_part, l.hole_iface))
    return out


def _paired_nuts(ctx: Ctx, part: PartDef, clamped: set[str]) -> tuple[list[PartDef], list[PartDef]]:
    """Nuts and washers on this screw: mated to it directly or fastened to the same clamped part."""
    iids = set(_direct_partners(ctx, _instances_of(ctx, part.id), ("nut", "washer")))
    for l in ctx.links:
        if l.fastener_part != part.id and l.hole_part in clamped and _std_kind(ctx.parts[l.fastener_part]) in ("nut", "washer"):
            iids.add(l.fastener_inst)
    nuts: list[PartDef] = []
    washers: list[PartDef] = []
    for iid in sorted(iids):
        p = ctx.parts[ctx.inst_part[iid]]
        bucket = nuts if _std_kind(p) == "nut" else washers
        if p not in bucket:
            bucket.append(p)
    return nuts, washers


def _set_qty(ctx: Ctx, iid: str, qty: int) -> None:
    ctx.inst_qty[iid] = qty
    for inst in ctx.design.assembly.instances:
        if inst.id == iid:
            inst.qty = qty


def _derive_fastener_qty(ctx: Ctx, part: PartDef, pb: Params, link: Link, expected: int) -> None:
    """One screw per hole of the head-side part; the model's count is replaced, not trusted."""
    qty = ctx.inst_qty.get(link.fastener_inst, 1)
    hole_part = ctx.parts[link.hole_part]
    if qty != expected:
        ctx.warnings.append(f"part '{part.id}': qty {qty} replaced by {expected}, one per hole of {hole_part.id}.{link.hole_iface}")
        _set_qty(ctx, link.fastener_inst, expected)
    pb.put("qty", "数量", expected, "derived", None, rule=f"one per hole: {hole_part.name}.{link.hole_iface} has {expected}")


def _derive_companion_qty(ctx: Ctx) -> None:
    """Nuts and washers take the quantity of the screws they pair with."""
    for iid, pid in list(ctx.inst_part.items()):
        part = ctx.parts[pid]
        if _std_kind(part) not in ("nut", "washer"):
            continue
        screws = _direct_partners(ctx, [iid], ("screw",))
        if not screws:
            holes = {l.hole_part for l in ctx.links if l.fastener_inst == iid}
            screws = [l.fastener_inst for l in ctx.links if l.hole_part in holes and _std_kind(ctx.parts[l.fastener_part]) == "screw"]
        if not screws:
            continue
        qty = ctx.inst_qty[screws[0]]
        if ctx.inst_qty[iid] != qty:
            ctx.warnings.append(f"instance '{iid}': qty {ctx.inst_qty[iid]} replaced by {qty} to match screws '{screws[0]}'")
            _set_qty(ctx, iid, qty)
        part.params = [p for p in part.params if p.name != "qty"] + [
            Param(name="qty", label="数量", value=qty, source="derived", rule=f"one per screw of {screws[0]}", required=False)
        ]


def _bore_fit_rules(ctx: Ctx) -> None:
    """A screw through a spacer needs a bore larger than its thread."""
    for link in ctx.links:
        if ctx.families.get(link.hole_part) != "spacer" or _std_kind(ctx.parts[link.fastener_part]) != "screw":
            continue
        sv, hv = ctx.values.get(link.fastener_part, {}), ctx.values.get(link.hole_part, {})
        d, inner, size = sv.get("thread_d_mm"), hv.get("inner_diameter_mm"), sv.get("size")
        if d is None or inner is None:
            continue
        clr = S.clearance_hole(size) or round(float(d) * 1.1, 1)
        if float(inner) < float(d) + 0.1:
            name = ctx.parts[link.hole_part].name
            ctx.gap(link.hole_part, "inner_diameter_mm", "conflict",
                    f"{name} 内径 Ø{S.fmt(float(inner))} 穿不过 {size} 螺钉（Ø{S.fmt(float(d))}），需要通孔间隙", True,
                    (f"{name} 的内径改为多少？", f"{size} 通孔按 ISO 273 中等系列为 Ø{S.fmt(clr)}",
                     [(f"Ø{S.fmt(clr)}（ISO 273 medium）", S.fmt(clr), True), (f"Ø{S.fmt(S.clearance_hole(size, 'coarse') or clr + 0.5)}（coarse）", S.fmt(S.clearance_hole(size, "coarse") or clr + 0.5), False)]))


def _limit_rules(ctx: Ctx, part: PartDef) -> None:
    """Per-family range limits: ForgeSpec builds machine parts, not kilometre plates."""
    fam = ctx.families.get(part.id, part.family)
    for p in part.params:
        if (p.source not in ("user", "default", "measured") and not p.measurement) or isinstance(p.value, bool) or not isinstance(p.value, (int, float)):
            continue
        value = float(p.value)
        if p.name in COUNT_LIMITS:
            lo, hi = COUNT_LIMITS[p.name]
            unit = ""
        elif p.unit == "mm":
            if value == 0 and not p.required:
                continue  # 0 means "none" for optional features such as a center bore
            lo, hi = 0.1, MAX_THICKNESS_MM if ("thickness" in p.name or p.name.startswith("wall")) else MAX_SIZE_MM
            unit = " mm"
        else:
            continue
        if lo <= value <= hi:
            continue
        fixed = hi if value > hi else lo
        ctx.gap(part.id, p.name, "conflict",
                f"{part.name} 的{p.label or p.name} {S.fmt(value)}{unit} 超出 {fam} 支持的范围 {S.fmt(lo)}–{S.fmt(hi)}{unit}", True,
                (f"{part.name} 的{p.label or p.name}改为多少？", f"{fam} 支持 {S.fmt(lo)}–{S.fmt(hi)}{unit}",
                 [(f"{S.fmt(fixed)}{unit}（上限）" if value > hi else f"{S.fmt(fixed)}{unit}（下限）", S.fmt(fixed), True)]))


def _model_chosen_size(ctx: Ctx, part: PartDef, pb: Params, std: str) -> bool:
    """A size the model picked (size param with source default) stays a default and is flagged."""
    given = pb.user.get("size")
    if given is None or given.source != "default":
        return False
    ctx.gap(part.id, "size", "assumption",
            f"{part.name} 的规格 {std} {part.standard.designation} 是模型选定的，需求里没有给出，请确认", False)
    return True


def _check_locating(ctx: Ctx, *, candidate=False) -> None:
    """Every instance must reach the root instance through mates, so placement never guesses."""
    if ctx.errors:
        return
    instances = ctx.design.assembly.instances
    if len(instances) < 2:
        return
    root = next((i.id for i in instances if ctx.parts[i.partId].kind == "custom"), instances[0].id)
    adj: dict[str, set[str]] = {i.id: set() for i in instances}
    for m in ctx.design.assembly.mates:
        if m.a.instanceId in adj and m.b.instanceId in adj:
            adj[m.a.instanceId].add(m.b.instanceId)
            adj[m.b.instanceId].add(m.a.instanceId)
    seen, todo = {root}, [root]
    while todo:
        for nxt in adj[todo.pop()] - seen:
            seen.add(nxt)
            todo.append(nxt)
    # A cited unresolved part is already blocked from building; do not demand an invented mate.
    unresolved = {g.partId for g in ctx.design.imageGaps or []}
    missing = [i.id for i in instances if i.id not in seen and i.partId not in unresolved]
    if missing:
        for iid in missing:
            part = ctx.parts[ctx.inst_part[iid]]
            candidates = []
            for target in sorted(seen):
                for src in part.interfaces:
                    for dst in ctx.parts[ctx.inst_part[target]].interfaces:
                        if src.type == dst.type == "plane":
                            kind = "coincident"
                        elif src.type == "axis" and dst.type in ("axis", "hole"):
                            kind = "coaxial"
                        else:
                            continue
                        specific = dst.name.rstrip("s") in (part.family or "").split("_")
                        candidates.append((not specific, f"{kind}: {iid}.{src.name} to {target}.{dst.name}"))
            hints = "; ".join(hint for _, hint in sorted(candidates)[:3])
            message = (f"Instance '{iid}' is not located: no mate chain connects it to the root instance '{root}'. "
                       + (f"Check these frame-compatible candidates against the design intent: {hints}." if hints else LOCATING_HINT))
            if candidate:
                ctx.gap(None, f"placement:{iid}", "missing", message, True)
            else:
                ctx.errors.append(message)
    _check_shared_positions(ctx)


def _check_shared_positions(ctx: Ctx) -> None:
    """Copies of an instance go to the frames of the interface they mate to; with fewer frames than
    copies, several copies land in one place (two bearings on one shaft axis)."""
    from .placement import resolve_interface  # placement imports this package's families; import late

    qty = {i.id: i.qty for i in ctx.design.assembly.instances}
    for i in ctx.design.assembly.instances:
        part = ctx.parts[i.partId]
        if i.qty < 2 or _std_kind(part) in ("screw", "nut", "washer", "retaining_ring", "pin"):
            continue
        mates = [m for m in ctx.design.assembly.mates if i.id in (m.a.instanceId, m.b.instanceId)]
        if any(m.type == "fastened" for m in mates):
            continue
        frames = []
        for m in mates:
            other = m.b if m.a.instanceId == i.id else m.a
            if other.instanceId not in qty:
                continue
            target = ctx.parts[ctx.inst_part[other.instanceId]]
            frames.append(len(resolve_interface(dump(target), other.interface)) * qty[other.instanceId])
        if frames and max(frames) < i.qty:
            ctx.errors.append(
                f"instance '{i.id}' has qty {i.qty} but its mates give only {max(frames)} position(s), so the copies overlap. "
                f"Use one instance per position (e.g. '{i.id}_1', '{i.id}_2') with its own mate and offset along the axis."
            )


def _default_param_assumptions(ctx: Ctx, part: PartDef) -> None:
    """Sizes the model proposed for a concept brief (source default, not a family default) are
    listed in one assumption gap per part so the user sees what to confirm."""
    fam = FAMILIES[ctx.families[part.id]]
    family_defaults = {p.name: p.default for p in fam.params}
    proposed = [p for p in part.params if p.source == "default" and p.value is not None and family_defaults.get(p.name) != p.value]
    if proposed:
        listed = ", ".join(f"{p.label or p.name} {S.fmt(float(p.value)) if isinstance(p.value, (int, float)) else p.value}" for p in proposed)
        source = "照片无比例尺，按常见比例估算" if ctx.estimated else "模型按常见比例假设"
        ctx.gap(part.id, "dimensions", "assumption", f"{part.name} 的 {len(proposed)} 个尺寸{source}：{listed}；可在参数面板修改", False)


BORE_PARAMS = {"blade_disk": "bore_diameter_mm", "wheel": "bore_diameter_mm", "spur_gear": "bore_diameter_mm",
               "worm_wheel": "bore_diameter_mm", "bevel_gear": "bore_diameter_mm"}
BORE_CLEARANCE_MM = 0.5


def _shaft_diameter(ctx: Ctx, part: PartDef) -> float | None:
    v = ctx.values.get(part.id, {})
    fam = ctx.families.get(part.id)
    if fam == "shaft":
        return v.get("diameter_mm")
    if fam == "spacer":  # a hollow shaft (e.g. a high-pressure spool around a low-pressure shaft)
        return v.get("outer_diameter_mm")
    if fam == "motor" and v.get("diameter_mm"):
        return v.get("shaft_diameter_mm") or 0.2 * float(v["diameter_mm"])
    return None


def _rod_big_end_fit(ctx: Ctx) -> None:
    """A rod big end bore at the crank pin's nominal size gets a running clearance; a smaller one is a conflict."""
    for m in ctx.design.assembly.mates:
        for end, other in ((m.a, m.b), (m.b, m.a)):
            rod = ctx.parts.get(ctx.inst_part.get(end.instanceId, ""))
            crank = ctx.parts.get(ctx.inst_part.get(other.instanceId, ""))
            if not rod or not crank or ctx.families.get(rod.id) != "connecting_rod" or ctx.families.get(crank.id) != "crankshaft" or end.interface != "big_end":
                continue
            pin, bore = ctx.values.get(crank.id, {}).get("pin_diameter_mm"), ctx.values.get(rod.id, {}).get("big_end_diameter_mm")
            if pin is None or bore is None or float(bore) > float(pin) + 1e-6:
                continue
            fit = round(float(pin) + BORE_CLEARANCE_MM, 2)
            if float(bore) < float(pin) - 1e-6:
                ctx.gap(rod.id, "big_end_diameter_mm", "conflict", f"{rod.name} 大头孔 Ø{S.fmt(float(bore))} 小于曲轴连杆轴颈 Ø{S.fmt(float(pin))}", True,
                        (f"{rod.name} 大头孔改为多少？", "大头孔需大于连杆轴颈", [(f"Ø{S.fmt(fit)}", S.fmt(fit), True)]))
                continue
            for p in rod.params:
                if p.name == "big_end_diameter_mm":
                    p.value, p.source, p.rule = fit, "derived", f"crank pin Ø{S.fmt(float(pin))} (nominal) + {S.fmt(BORE_CLEARANCE_MM)} running clearance"
            ctx.values[rod.id]["big_end_diameter_mm"] = fit


def _derive_bores(ctx: Ctx) -> None:
    """A rotor or wheel mated onto a shaft gets a bore of shaft diameter + running clearance,
    unless the user gave one."""
    pairs = [(e, o) for m in ctx.design.assembly.mates if m.type in ("coaxial", "revolute") for e, o in ((m.a.instanceId, m.b.instanceId), (m.b.instanceId, m.a.instanceId))]
    pairs += list(ctx.on_axis.items())
    for end_id, other_id in pairs:
        part = ctx.parts.get(ctx.inst_part.get(end_id, ""))
        shaft = ctx.parts.get(ctx.inst_part.get(other_id, ""))
        if not part or not shaft or part.kind != "custom":
            continue
        name = BORE_PARAMS.get(ctx.families.get(part.id, ""))
        d = _shaft_diameter(ctx, shaft)
        if not name or d is None:
            continue
        given = next((p for p in part.params if p.name == name), None)
        if given is not None and given.source == "user" and given.value:
            if float(given.value) < float(d):
                ctx.gap(part.id, name, "conflict", f"{part.name} 的轴孔 Ø{S.fmt(float(given.value))} 小于 {shaft.name} 的轴径 Ø{S.fmt(float(d))}", True,
                        (f"{part.name} 的轴孔改为多少？", "轴孔需大于轴径", [(f"Ø{S.fmt(float(d) + BORE_CLEARANCE_MM)}", S.fmt(float(d) + BORE_CLEARANCE_MM), True)]))
            continue
        bore = round(float(d) + BORE_CLEARANCE_MM, 2)
        part.params = [p for p in part.params if p.name != name] + [
            Param(name=name, label="轴孔直径", value=bore, unit="mm", source="derived", rule=f"{shaft.name} Ø{S.fmt(float(d))} + {S.fmt(BORE_CLEARANCE_MM)} running clearance")
        ]
        ctx.values.setdefault(part.id, {})[name] = bore
