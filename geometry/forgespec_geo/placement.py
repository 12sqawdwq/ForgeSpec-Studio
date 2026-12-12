"""Assembly placement from mates.

Every interface is a list of frames (origin, z, x) in part-local coordinates. A mate puts the free
instance's first frame of its interface onto the placed instance's frames: copy n of the free
instance goes to the n-th target frame (wrapping around), then the mate's angle rotates it about
the shared z axis and its offset moves it along z. coincident mates flip the free frame so the
two face normals oppose. Nuts and washers are placed on the axis of the screw they pair with.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from build123d import Location, Plane, Vector

from . import gears
from . import standards as S
from .families import hole_frames, hole_sets, part_frames, resolve_family
from .mechanisms import DOWN, PX, UP, Frame

HOLE_ALIASES = {"hole", "holes", "hole_pattern", "counterbore", "counterbores", "clearance_holes", "mounting_holes", "bolt_holes", "tapped_holes"}
LAYOUT_GAP_MM = 20.0


@dataclass
class Placed:
    node: str  # GLB node name: "<instanceId>" or "<instanceId>#<n>"
    instance_id: str
    part_id: str
    copy: int
    loc: Location
    shape: Any = None


def values(part: dict[str, Any]) -> dict[str, Any]:
    return {p["name"]: p.get("value") for p in part.get("params", []) if p.get("value") is not None}


def std_kind(part: dict[str, Any]) -> str | None:
    if part["kind"] != "standard":
        return None
    return S.table()["standards"][part["standard"]["standard"]]["kind"]


def standard_frames(part: dict[str, Any]) -> dict[str, tuple[str, list[Frame]]]:
    v = values(part)
    kind = std_kind(part)
    if kind == "screw":
        length = float(v.get("length_mm") or 0)
        return {
            "head_seat": ("plane", [Frame((0, 0, 0), DOWN, PX)]),
            "axis": ("axis", [Frame((0, 0, 0), UP, PX)]),
            "thread": ("thread", [Frame((0, 0, 0), UP, PX)]),
            "tip": ("plane", [Frame((0, 0, -length), DOWN, PX)]),
        }
    if kind in ("nut", "washer", "retaining_ring"):
        h = float(v.get("thickness_mm") or 0)
        return {
            "seat": ("plane", [Frame((0, 0, 0), DOWN, PX)]),
            "bottom": ("plane", [Frame((0, 0, 0), DOWN, PX)]),
            "top": ("plane", [Frame((0, 0, h), UP, PX)]),
            "axis": ("axis", [Frame((0, 0, 0), UP, PX)]),
            "thread": ("thread", [Frame((0, 0, 0), UP, PX)]),
            "bore": ("hole", [Frame((0, 0, h), UP, PX)]),
        }
    if kind == "bearing":
        w = float(v.get("width_mm") or 0)
        return {
            "axis": ("axis", [Frame((0, 0, w / 2), UP, PX)]),
            "bore": ("hole", [Frame((0, 0, w / 2), UP, PX)]),
            "outer": ("axis", [Frame((0, 0, w / 2), UP, PX)]),
            "bottom": ("plane", [Frame((0, 0, 0), DOWN, PX)]),
            "top": ("plane", [Frame((0, 0, w), UP, PX)]),
        }
    if kind == "lip_seal":
        b = float(v.get("width_mm") or 0)
        return {
            "axis": ("axis", [Frame((0, 0, b / 2), UP, PX)]),
            "bore": ("hole", [Frame((0, 0, b / 2), UP, PX)]),
            "bottom": ("plane", [Frame((0, 0, 0), DOWN, PX)]),
            "top": ("plane", [Frame((0, 0, b), UP, PX)]),
        }
    if kind == "o_ring":
        h = float(v.get("cross_section_mm") or 0)
        return {
            "axis": ("axis", [Frame((0, 0, h / 2), UP, PX)]),
            "bore": ("hole", [Frame((0, 0, h / 2), UP, PX)]),
            "bottom": ("plane", [Frame((0, 0, 0), DOWN, PX)]),
            "top": ("plane", [Frame((0, 0, h), UP, PX)]),
        }
    if kind == "pin":
        return {"axis": ("axis", [Frame((0, 0, float(v.get("length_mm") or 0) / 2), UP, PX)])}
    h = float(v.get("height_mm") or 0)
    return {"bottom": ("plane", [Frame((0, 0, 0), DOWN, PX)]), "top": ("plane", [Frame((0, 0, h), UP, PX)])}


def frames_of(part: dict[str, Any]) -> dict[str, tuple[str, list[Frame]]]:
    if part["kind"] == "standard":
        return standard_frames(part)
    try:
        return part_frames(part["family"], values(part))
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        return {}


def resolve_interface(part: dict[str, Any], name: str) -> list[Frame]:
    return resolve_interface_typed(part, name)[1]


def resolve_interface_typed(part: dict[str, Any], name: str) -> tuple[str, list[Frame]]:
    frames = frames_of(part)
    if name in frames:
        return frames[name]
    if part["kind"] == "standard" and std_kind(part) in ("screw", "pin"):
        return frames.get("axis", ("axis", [Frame((0, 0, 0), UP, PX)]))  # any other name on a screw means its axis
    if name.lower() in HOLE_ALIASES:
        holes = [(t, f) for t, f in frames.values() if t in ("hole", "thread")]
        if holes:
            return holes[0]
    if "axis" in frames:
        return frames["axis"]
    return next(iter(frames.values()), ("axis", [Frame((0, 0, 0), UP, PX)]))


def frame_loc(f: Frame) -> Location:
    return Location(Plane(origin=f.origin, x_dir=f.x, z_dir=f.z))


def joint_loc(mate: dict[str, Any], placed_is_a: bool, src_type: str = "axis") -> Location:
    """Transform from a target frame to the free instance's frame. Face and plane frames point out
    of their part, so a free face always mounts face to face (flipped), whatever the mate type."""
    offset = float(mate.get("offset") or 0)
    angle = float(mate.get("angle") or 0)
    if mate["type"] == "coincident" or src_type in ("plane", "face"):
        return Location((0, 0, offset)) * Location((0, 0, 0), (0, 0, angle)) * Location((0, 0, 0), (180, 0, 0))
    sign = 1 if placed_is_a else -1
    return Location((0, 0, sign * offset)) * Location((0, 0, 0), (0, 0, sign * angle))


def _screw_targets(part: dict[str, Any], iface: str) -> list[Frame] | None:
    """Seat frames for a screw in a custom part's hole interface (counterbore floor or hole entry)."""
    v = values(part)
    try:
        holes = hole_frames(part["family"], v).get(iface)
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        return None
    if not holes:
        return None
    out = []
    for h in holes:
        drop = h.seat or (float(v.get("counterbore_depth_mm") or 0) if v.get("hole_type") == "counterbore" and h.dir == (0, 0, -1) else 0.0)
        origin = tuple(p + d * drop for p, d in zip(h.pos, h.dir))
        out.append(Frame(origin, tuple(-d for d in h.dir), PX if abs(h.dir[2]) > 0.5 else UP))
    return out


def place(design: dict[str, Any], shapes: dict[str, Any]) -> tuple[list[Placed], list[str]]:
    parts = {p["id"]: p for p in design["parts"]}
    instances = design["assembly"]["instances"]
    inst = {i["id"]: i for i in instances}
    mates = list(design["assembly"]["mates"]) + _screw_through_nut_mates(design, parts, inst)
    locs: dict[tuple[str, int], Location] = {}
    notes: list[str] = []

    def part_of(iid: str) -> dict[str, Any]:
        return parts[inst[iid]["partId"]]

    def node(iid: str, k: int) -> str:
        return iid if inst[iid]["qty"] == 1 else f"{iid}#{k + 1}"

    root = next((i for i in instances if parts[i["partId"]]["kind"] == "custom"), instances[0])
    locs[(root["id"], 0)] = Location()

    # A prismatic mate is a sliding joint: its position comes from the rest of the mechanism (a piston
    # from its rod), so it only locates an instance that no other mate reaches.
    sliders = [m for m in mates if m["type"] == "prismatic"]
    locators = [m for m in mates if m["type"] != "prismatic"]
    used: dict[tuple[str, str], int] = {}  # target interface -> frames taken by instances placed on it
    active = locators
    progress = True
    while progress or active is locators:
        if not progress:
            active = locators + sliders  # locators are exhausted: let sliding joints place what is left
        progress = False
        for mate in active:
            a, b = mate["a"], mate["b"]
            if a["instanceId"] not in inst or b["instanceId"] not in inst:
                continue
            a_placed, b_placed = (a["instanceId"], 0) in locs, (b["instanceId"], 0) in locs
            if a_placed == b_placed:
                continue
            placed_end, free_end = (a, b) if a_placed else (b, a)
            p_iid, u_iid = placed_end["instanceId"], free_end["instanceId"]
            p_part, u_part = part_of(p_iid), part_of(u_iid)
            if std_kind(u_part) in ("nut", "washer") and (mate["type"] == "fastened" or _paired_screw(design, parts, inst, u_iid)):
                continue  # placed from the paired screw below; model offsets on nut/washer chains are unreliable
            if mate["type"] == "fastened" and p_part["kind"] == "standard" and u_part["kind"] == "custom":
                continue  # a holed part is located by its own mates, not by the screw through it
            targets_local = None
            if std_kind(u_part) in ("screw", "pin") and p_part["kind"] == "custom":
                if values(p_part).get("hole_pattern") == "match":
                    continue  # match holes follow the screws; locate the screws from the other part
                if _tapped(p_part, placed_end["interface"]) and _has_clearance_link(design, parts, inst, u_iid, p_iid):
                    continue  # the head seats on the clearance part; the tapped part only receives the thread
                targets_local = _screw_targets(p_part, placed_end["interface"])
            if targets_local is None:
                targets_local = resolve_interface(p_part, placed_end["interface"])
            src_type, src_frames = resolve_interface_typed(u_part, free_end["interface"])
            src = src_frames[0]
            targets = [locs[(p_iid, pc)] * frame_loc(f) for pc in range(inst[p_iid]["qty"]) if (p_iid, pc) in locs for f in targets_local]
            if not targets:
                continue
            if mate["type"] in ("belt", "chain"):
                # b sits at the centre distance (offset) from a, in a's groove plane, towards angle
                ang, s = math.radians(float(mate.get("angle") or 0)), 1 if placed_end is a else -1
                c = float(mate.get("offset") or 0)
                j = Location((s * c * math.cos(ang), s * c * math.sin(ang), 0))
            elif mate["type"] == "mesh":
                j = gears.mesh_joint(resolve_family(p_part.get("family") or ""), values(p_part), resolve_family(u_part.get("family") or ""), values(u_part), float(mate.get("angle") or 0))
            else:
                j = joint_loc(mate, placed_end is a, src_type)
            inv = frame_loc(src).inverse()
            qty = inst[u_iid]["qty"]
            # a second instance on the same interface (exhaust after intake camshaft) takes the next frames
            # (instances on a single-frame axis are told apart by their offsets instead)
            start = used.get((p_iid, placed_end["interface"]), 0) if len(targets) > 1 else 0
            used[(p_iid, placed_end["interface"])] = start + qty
            for k in range(qty):
                locs[(u_iid, k)] = targets[(start + k) % len(targets)] * j * inv
            if start + qty > len(targets):
                notes.append(f"{u_iid}: {qty} copies but {p_iid}.{placed_end['interface']} has {len(targets)} frames; copies share frames")
            progress = True
        progress = _place_nuts(design, parts, inst, locs, shapes) or progress

    placed: list[Placed] = []
    for i in instances:
        for k in range(i["qty"]):
            if (i["id"], k) in locs:
                placed.append(Placed(node(i["id"], k), i["id"], i["partId"], k, locs[(i["id"], k)]))
    cursor = max((shapes[p.part_id].moved(p.loc).bounding_box().max.X for p in placed), default=None)
    for i in instances:
        for k in range(i["qty"]):
            if (i["id"], k) in locs:
                continue
            # Safety net only: the analysis rejects designs with unlocated instances.
            bb = shapes[i["partId"]].bounding_box()
            x = (cursor if cursor is not None else bb.min.X) + LAYOUT_GAP_MM - bb.min.X
            cursor = x + bb.max.X
            placed.append(Placed(node(i["id"], k), i["id"], i["partId"], k, Location((x, 0, 0))))
            notes.append(f"{node(i['id'], k)} has no locating mate; laid out along +X")
    for p in placed:
        p.shape = shapes[p.part_id].moved(p.loc)
    order = [x["id"] for x in instances]
    placed.sort(key=lambda p: (order.index(p.instance_id), p.copy))
    return placed, notes


def _tapped(part: dict[str, Any], iface: str) -> bool:
    if part["kind"] != "custom":
        return False
    h = hole_sets(part["family"], values(part)).get(iface)
    return h.type == "tapped" if h else values(part).get("hole_type") == "tapped"


def _has_clearance_link(design, parts, inst, screw: str, other: str) -> bool:
    for m in design["assembly"]["mates"]:
        for end, far in ((m["a"], m["b"]), (m["b"], m["a"])):
            if end["instanceId"] == screw and far["instanceId"] not in (other, screw) and far["instanceId"] in inst:
                p = parts[inst[far["instanceId"]]["partId"]]
                if p["kind"] == "custom" and not _tapped(p, far["interface"]):
                    return True
    return False


def _screw_through_nut_mates(design, parts, inst) -> list[dict[str, Any]]:
    """A screw joined only to a nut goes into the holes that nut is fastened to."""
    mates = design["assembly"]["mates"]

    def kind(iid):
        return std_kind(parts[inst[iid]["partId"]]) if iid in inst else None

    def hole_ends(iid):
        out = []
        for m in mates:
            for end, other in ((m["a"], m["b"]), (m["b"], m["a"])):
                if end["instanceId"] == iid and other["instanceId"] in inst and parts[inst[other["instanceId"]]["partId"]]["kind"] == "custom":
                    out.append(other)
        return out

    extra = []
    for m in mates:
        for end, other in ((m["a"], m["b"]), (m["b"], m["a"])):
            sid, nid = end["instanceId"], other["instanceId"]
            if kind(sid) == "screw" and kind(nid) in ("nut", "washer") and not hole_ends(sid):
                for h in hole_ends(nid):
                    extra.append({"id": f"{m['id']}:via:{nid}", "a": dict(h), "b": {"instanceId": sid, "interface": "head_seat"}, "type": "fastened"})
    return extra


def _partners(design, iid: str) -> set[str]:
    """Instances mated to iid by any mate type: models pair nuts and washers with coaxial and coincident mates too."""
    out = set()
    for m in design["assembly"]["mates"]:
        for end, other in ((m["a"], m["b"]), (m["b"], m["a"])):
            if end["instanceId"] == iid:
                out.add(other["instanceId"])
    return out


def _paired_screw(design, parts, inst, iid: str) -> str | None:
    """The screw a nut or washer sits on: mated directly, or through a washer or nut mated to it."""
    def kind(x):
        return std_kind(parts[inst[x]["partId"]]) if x in inst else None

    near = _partners(design, iid)
    direct = next((x for x in near if kind(x) == "screw"), None)
    if direct:
        return direct
    return next((y for x in near if kind(x) in ("nut", "washer") for y in _partners(design, x) if kind(y) == "screw"), None)


def _place_nuts(design, parts, inst, locs, shapes) -> bool:
    """Washers, then a nut, go on each screw's axis below the clamped stack."""
    fastened = [m for m in design["assembly"]["mates"] if m["type"] in ("fastened", "coaxial")]
    kind = {iid: std_kind(parts[i["partId"]]) for iid, i in inst.items()}

    def partners(iid: str) -> set[str]:
        out = set()
        for m in fastened:
            for end, other in ((m["a"], m["b"]), (m["b"], m["a"])):
                if end["instanceId"] == iid:
                    out.add(other["instanceId"])
        return out

    def holes_of(iid: str) -> set[str]:
        return {o for o in partners(iid) if o in inst and parts[inst[o]["partId"]]["kind"] == "custom"}

    screws = [iid for iid in inst if kind[iid] == "screw" and (iid, 0) in locs]
    moved = False
    for which in ("washer", "nut"):
        for iid in inst:
            if kind[iid] != which or (iid, 0) in locs:
                continue
            paired = _paired_screw(design, parts, inst, iid)
            screw = (paired if paired in screws else None) or next((s for s in screws if holes_of(s) & holes_of(iid)), None)
            if not screw:
                continue
            offset = float(values(parts[inst[screw]["partId"]]).get("clamp_length_mm") or 0)
            if which == "nut":
                for w in inst:
                    # a washer counts when it is on this screw, or on the holes this nut or screw passes through
                    if kind[w] == "washer" and (_paired_screw(design, parts, inst, w) == screw or holes_of(w) & (holes_of(iid) | holes_of(screw))):
                        pid = inst[w]["partId"]
                        bb = shapes[pid].bounding_box() if pid in shapes else None
                        # bd_warehouse washers are max-material, thicker than the nominal param
                        offset += max(float(values(parts[pid]).get("thickness_mm") or 0), bb.max.Z - bb.min.Z if bb else 0)
            phase = 0.0
            fastener = parts[inst[screw]["partId"]]
            if (which == "nut" and fastener["standard"]["standard"] in S.SCREW_STANDARDS
                    and parts[inst[iid]["partId"]]["standard"]["standard"] == "ISO 4032"):
                phase = -360 * offset / S.thread(values(fastener)["size"])["pitch"]
            for k in range(inst[iid]["qty"]):
                base = locs.get((screw, k % inst[screw]["qty"]))
                if base is not None:
                    # screw local -Z runs down the shank; flip so the nut/washer stacks along it
                    locs[(iid, k)] = base * Location((0, 0, -offset), (0, 0, phase)) * Location((0, 0, 0), (180, 0, 0))
                    moved = True
    return moved


__all__ = ["Placed", "place", "frames_of", "resolve_interface", "values", "std_kind", "Vector"]
