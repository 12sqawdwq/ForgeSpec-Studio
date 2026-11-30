"""Expand subassemblies and stacks into one flat assembly.

A design may define subassemblies (`design.assemblies`). An instance with `assemblyId` places a
copy of that subassembly; its internal instances become `<instanceId>/<inner id>` in the flat
assembly, and mates that name a subassembly instance use one of its ports, which map a port name
to an inner instance interface. A subassembly instance with qty n multiplies its inner
quantities by n, so its copies go to successive frames like any other instance.

A stack lists instances along a shaft axis in order: the first sits with its bottom face at
`offset` mm along the base axis, each next one sits on the previous one's top face. Code writes
these as coincident mates, so the model never computes axial offsets.

Flat designs (no subassemblies, no stacks) pass through unchanged.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .spec import Assembly, DesignSpec, Mate, MateEnd, PartInstance

SEP = "/"
MAX_DEPTH = 3


@dataclass
class Flat:
    design: DesignSpec
    errors: list[str] = field(default_factory=list)
    # flat instance id -> (original instance, multiplier from enclosing subassembly qty)
    origin: dict[str, tuple[PartInstance, int]] = field(default_factory=dict)
    # flat instance id -> subassembly path, "" for top-level instances
    group: dict[str, str] = field(default_factory=dict)
    # stack item -> the instance whose axis the stack runs along (for bores derived from a shaft)
    on_axis: dict[str, str] = field(default_factory=dict)

    def write_back(self) -> None:
        """Copy derived quantities from the flat instances to the hierarchical ones."""
        for inst in self.design.assembly.instances:
            orig, mult = self.origin[inst.id]
            if orig is not inst and inst.qty % mult == 0:
                orig.qty = inst.qty // mult


def is_hierarchical(design: DesignSpec) -> bool:
    asms = [design.assembly, *design.assemblies]
    return bool(design.assemblies) or any(a.stacks for a in asms) or any(i.assemblyId for a in asms for i in a.instances)


def flatten(design: DesignSpec) -> Flat:
    defs = {a.id: a for a in design.assemblies}
    out = Flat(design)
    if len(defs) != len(design.assemblies):
        out.errors.append("duplicate subassembly id in assemblies")
    instances: list[PartInstance] = []
    mates: list[Mate] = []

    def expand(asm: Assembly, prefix: str, mult: int, path: tuple[str, ...]) -> None:
        local = {i.id: i for i in asm.instances}
        for inst in asm.instances:
            fid = prefix + inst.id
            if inst.assemblyId:
                sub = defs.get(inst.assemblyId)
                if sub is None:
                    out.errors.append(f"instance '{fid}' references unknown subassembly '{inst.assemblyId}' (defined: {', '.join(defs) or 'none'})")
                elif sub.id in path:
                    out.errors.append(f"subassembly '{sub.id}' contains itself through '{fid}'")
                elif len(path) >= MAX_DEPTH:
                    out.errors.append(f"instance '{fid}': subassemblies nest at most {MAX_DEPTH} levels deep")
                else:
                    expand(sub, fid + SEP, mult * max(inst.qty, 1), (*path, sub.id))
                continue
            if not inst.partId:
                out.errors.append(f"instance '{fid}' needs partId or assemblyId")
                continue
            flat = PartInstance(id=fid, partId=inst.partId, qty=inst.qty * mult)
            instances.append(flat)
            out.origin[fid] = (inst, mult)
            out.group[fid] = prefix.rstrip(SEP)

        def end(e: MateEnd, where: str) -> MateEnd | None:
            return resolve(local, e, prefix, where)

        for m in asm.mates:
            a, b = end(m.a, f"mate '{prefix}{m.id}'"), end(m.b, f"mate '{prefix}{m.id}'")
            if a and b:
                mates.append(m.model_copy(update={"id": prefix + m.id, "a": a, "b": b}))
        seen_axes: dict[tuple[str, str], str] = {}
        for s in asm.stacks:
            where = f"stack '{prefix}{s.id}'"
            key = (s.base.instanceId, s.base.interface)
            if key in seen_axes:
                out.errors.append(f"stacks '{prefix}{seen_axes[key]}' and '{prefix}{s.id}' both run along {prefix}{s.base.instanceId}.{s.base.interface}, "
                                  "so their items overlap: put every part on that axis in one stack, in axial order")
                continue
            seen_axes[key] = s.id
            base = end(s.base, where)
            items = [end(MateEnd(instanceId=i, interface="bottom"), where) for i in s.items]
            if not base or None in items or not items:
                if not items:
                    out.errors.append(f"{where} has no items")
                continue
            mates.append(Mate(id=f"{prefix}{s.id}#0", a=base, b=items[0], type="coincident", offset=s.offset or 0))
            for it in items:
                out.on_axis[it.instanceId] = base.instanceId
            for k, (prev, nxt) in enumerate(zip(items, items[1:]), start=1):
                mates.append(Mate(id=f"{prefix}{s.id}#{k}", a=MateEnd(instanceId=prev.instanceId, interface="top"), b=nxt,
                                  type="coincident", offset=s.gap or 0))

    def resolve(local: dict[str, PartInstance], e: MateEnd, prefix: str, where: str) -> MateEnd | None:
        inst = local.get(e.instanceId)
        if inst is None:
            out.errors.append(f"{where} references unknown instance '{prefix}{e.instanceId}'")
            return None
        if not inst.assemblyId:
            return MateEnd(instanceId=prefix + inst.id, interface=e.interface)
        sub = defs.get(inst.assemblyId)
        if sub is None:
            return None  # reported by expand
        port = next((p for p in sub.ports if p.name == e.interface), None)
        if port is None:
            names = ", ".join(p.name for p in sub.ports) or "none"
            out.errors.append(f"{where}: subassembly '{sub.id}' has no port '{e.interface}' (ports: {names})")
            return None
        inner = {i.id: i for i in sub.instances}
        if port.instanceId not in inner:
            out.errors.append(f"subassembly '{sub.id}' port '{port.name}' references unknown instance '{port.instanceId}'")
            return None
        return resolve(inner, MateEnd(instanceId=port.instanceId, interface=port.interface), prefix + inst.id + SEP, where)

    expand(design.assembly, "", 1, ())
    top = design.assembly
    out.design = design.model_copy(update={
        "assembly": Assembly(id=top.id, name=top.name, instances=instances, mates=mates),
        "assemblies": [],
    })
    return out


__all__ = ["Flat", "flatten", "is_hierarchical", "SEP"]
