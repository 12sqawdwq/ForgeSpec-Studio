"""Rule library: design, joint and scheme rules stored as data under data/rules/*.json.

Each rule names its layer, its basis (a GB/T standard first, the ISO equivalent next to it, or a
handbook practice), a priority and examples that run as tests. Code applies the rules; the model
never reads them. See docs/rules-library-plan.md for the layers and the format.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Literal, Union

from pydantic import BaseModel, ConfigDict, Field

from . import expr

RULES_DIR = Path(__file__).resolve().parent.parent / "data" / "rules"

Layer = Literal["standard_data", "standard_part", "custom_part", "joint", "scheme"]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Basis(_Model):
    source: Literal["standard", "handbook", "design_practice"]
    gb: str | None = None  # primary basis, e.g. "GB/T 70.1-2008"
    iso: str | None = None  # equivalent ISO standard, recorded next to the GB/T one
    clause: str | None = None  # table or clause number
    confidence: int = Field(3, ge=1, le=5)  # 5 = checked against the official text
    note: str | None = None


class Example(_Model):
    source: dict[str, Any]
    expect: dict[str, Any]


class _Rule(_Model):
    id: str
    layer: Layer
    summary_zh: str
    basis: Basis
    priority: int = 50  # user value > scheme constraint > standard derivation > model guess


class InheritRule(_Rule):
    """A part takes params from the part it mates with, so shared layouts line up by construction."""

    kind: Literal["inherit"]
    family: str
    from_family: str
    strict: bool = False  # a stated value that differs from the derived one is a conflict
    copy_params: list[str] = Field(default_factory=list)  # params copied under the same name
    copy_group: str | None = None  # a param group (RuleFile.param_groups) copied under the same names
    derive: dict[str, str] = Field(default_factory=dict)  # param -> expression over the source part's values
    examples: list[Example] = Field(min_length=1)

    def expressions(self) -> dict[str, str]:
        """Every derived param and its expression, in application order: copies, the group, then derive."""
        names = [*self.copy_params, *(group(self.copy_group) if self.copy_group else ())]
        return {**{n: n for n in names}, **self.derive}


class JointSide(_Model):
    family: str
    interface: str
    size_param: str  # the param that holds the thread size of the holes
    depth_param: str | None = None  # a free param that sets the tapped depth


class BoltedJointRule(_Rule):
    """Clearance holes in one family line up with tapped holes in the family it bolts onto."""

    kind: Literal["bolted_joint"]
    clearance: JointSide
    tapped: JointSide


class FaceRef(_Model):
    family: str
    interface: str


class MountFaceRule(_Rule):
    """A mounting face with one correct partner face."""

    kind: Literal["mount_face"]
    face: FaceRef
    onto: FaceRef


class LayoutAxisRule(_Rule):
    """An axis whose positions the scheme layout fixes: model offsets along it are dropped."""

    kind: Literal["layout_axis"]
    axis: FaceRef


Rule = Annotated[Union[InheritRule, BoltedJointRule, MountFaceRule, LayoutAxisRule], Field(discriminator="kind")]


class RuleFile(_Model):
    description: dict[str, str] = Field(default_factory=dict)  # zh/en: what the file holds
    source_note: dict[str, str] = Field(default_factory=dict)  # zh/en: where its values come from
    title: str
    param_groups: dict[str, list[str]] = Field(default_factory=dict)
    rules: list[Rule]


@lru_cache(maxsize=1)
def library() -> tuple[dict[str, list[str]], list[Any]]:
    """(param groups, rules) from every rule file, in file and list order."""
    groups: dict[str, list[str]] = {}
    rules: list[Any] = []
    for path in sorted(RULES_DIR.glob("*.json")):
        data = RuleFile.model_validate(json.loads(path.read_text(encoding="utf-8")))
        groups.update(data.param_groups)
        rules.extend(data.rules)
    ids = [r.id for r in rules]
    dupes = {i for i in ids if ids.count(i) > 1}
    if dupes:
        raise ValueError(f"duplicate rule ids: {sorted(dupes)}")
    for r in rules:
        if isinstance(r, InheritRule):
            if r.copy_group and r.copy_group not in groups:
                raise ValueError(f"rule '{r.id}': unknown param group '{r.copy_group}'")
            for text in r.derive.values():
                expr.compile_expr(text)
    return groups, rules


def rules_of(kind: type) -> list[Any]:
    return [r for r in library()[1] if isinstance(r, kind)]


def group(name: str) -> tuple[str, ...]:
    return tuple(library()[0][name])


def inherit_rules(family: str) -> list[InheritRule]:
    return [r for r in rules_of(InheritRule) if r.family == family]


@lru_cache(maxsize=1)
def strict_families() -> frozenset[str]:
    """Families that copy the layout of the part they bolt onto: a differing stated value is a conflict."""
    return frozenset(r.family for r in rules_of(InheritRule) if r.strict)


@lru_cache(maxsize=1)
def thread_partners() -> dict[tuple[str, str], tuple[str, str]]:
    """(clearance family, interface) -> (tapped family, interface) of each bolted joint."""
    return {(r.clearance.family, r.clearance.interface): (r.tapped.family, r.tapped.interface) for r in rules_of(BoltedJointRule)}


@lru_cache(maxsize=1)
def bolt_size_params() -> dict[str, dict[str, str]]:
    """family -> hole interface -> the param holding the thread size of its holes."""
    out: dict[str, dict[str, str]] = {}
    for r in rules_of(BoltedJointRule):
        for side in (r.clearance, r.tapped):
            out.setdefault(side.family, {})[side.interface] = side.size_param
    return out


@lru_cache(maxsize=1)
def tapped_depth_params() -> dict[tuple[str, str], str]:
    return {(r.tapped.family, r.tapped.interface): r.tapped.depth_param for r in rules_of(BoltedJointRule) if r.tapped.depth_param}


@lru_cache(maxsize=1)
def layout_axes() -> frozenset[tuple[str, str]]:
    return frozenset((r.axis.family, r.axis.interface) for r in rules_of(LayoutAxisRule))


@lru_cache(maxsize=1)
def mount_faces() -> dict[tuple[str, str], tuple[str, str]]:
    return {(r.face.family, r.face.interface): (r.onto.family, r.onto.interface) for r in rules_of(MountFaceRule)}


def catalogue() -> list[dict[str, Any]]:
    """Rule summaries for the API: id, layer, kind, basis and what each rule applies to."""
    return [r.model_dump(exclude={"examples"}, exclude_none=True) for r in library()[1]]
