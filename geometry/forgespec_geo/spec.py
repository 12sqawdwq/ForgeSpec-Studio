"""Pydantic models that mirror contract/api.ts field for field."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ParamSource = Literal["user", "standard", "derived", "measured", "default", "missing"]


class _Model(BaseModel):
    model_config = ConfigDict(extra="ignore")


class SurveySample(_Model):
    imageId: str
    box: tuple[float, float, float, float]
    axis: Literal["x", "y"]
    scaleRef: str
    scaleBox: tuple[float, float, float, float]
    scaleAxis: Literal["x", "y"]
    lengthMm: float = Field(gt=0, allow_inf_nan=False)
    valueMm: float = Field(gt=0, allow_inf_nan=False)
    uncertaintyMm: float = Field(gt=0, allow_inf_nan=False)
    lowConfidence: bool
    planeSource: Literal['vision', 'user'] | None = None
    rawSpanPx: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    refinedSpanPx: float | None = Field(default=None, gt=0, allow_inf_nan=False)


class Measurement(_Model):
    samples: list[SurveySample]
    uncertaintyMm: float | None = None
    rejected: list[str] = []  # scale references that failed their image check


class Param(_Model):
    name: str
    label: str = ""
    value: float | int | str | None = None
    unit: str | None = None
    source: ParamSource = "user"
    evidence: list[dict] | None = None
    measurement: Measurement | None = None
    rule: str | None = None
    required: bool = False


class StandardRef(_Model):
    standard: str
    designation: str
    attributes: dict[str, str] | None = None


class PartInterface(_Model):
    name: str
    type: Literal["axis", "plane", "hole", "thread", "face"]
    value: float | list[float] | None = None
    rule: str | None = None


class PartDef(_Model):
    evidence: list[dict] | None = None
    id: str
    name: str
    kind: Literal["standard", "custom"]
    family: str = ""
    standard: StandardRef | None = None
    function: str | None = None
    process: str | None = None
    material: str | None = None
    interfaces: list[PartInterface] = Field(default_factory=list)
    params: list[Param] = Field(default_factory=list)


class MateEnd(_Model):
    instanceId: str
    interface: str


class Mate(_Model):
    evidence: list[dict] | None = None
    id: str
    a: MateEnd
    b: MateEnd
    type: Literal["coaxial", "coincident", "fastened", "revolute", "prismatic", "mesh", "belt", "chain"]
    offset: float | None = None
    angle: float | None = None
    limits: list[float] | None = None


class PartInstance(_Model):
    id: str
    partId: str = ""
    assemblyId: str | None = None  # places a copy of a subassembly instead of a part
    group: str | None = None  # subassembly path of a flattened instance (set by the service)
    qty: int = 1


class Port(_Model):
    """A subassembly interface: mates on the subassembly instance use the inner instance interface."""
    name: str
    instanceId: str
    interface: str


class Stack(_Model):
    """Instances in order along a base axis; code places each on the previous one's top face."""
    id: str
    base: MateEnd
    items: list[str] = Field(default_factory=list)
    offset: float | None = None  # mm along the base axis to the first item's bottom face
    gap: float | None = None  # mm between neighbours


class Assembly(_Model):
    id: str = "asm"
    name: str = "assembly"
    instances: list[PartInstance] = Field(default_factory=list)
    mates: list[Mate] = Field(default_factory=list)
    stacks: list[Stack] = Field(default_factory=list)
    ports: list[Port] = Field(default_factory=list)


class ImageGap(_Model):
    id: str
    partId: str | None = None
    message: str
    evidence: list[dict]


class DesignSpec(_Model):
    imageGaps: list[ImageGap] | None = None
    name: str = "design"
    assembly: Assembly = Field(default_factory=Assembly)
    assemblies: list[Assembly] = Field(default_factory=list)  # subassembly definitions
    parts: list[PartDef] = Field(default_factory=list)
    estimated: bool | None = None  # unscaled photo reverse survey: fill missing dimensions with family typicals


class Gap(_Model):
    evidence: list[dict] | None = None
    id: str
    partId: str | None = None
    param: str | None = None
    kind: Literal["missing", "conflict", "assumption"]
    message: str
    required: bool
    ruleId: str | None = None  # the rule (data/rules/*.json) that raised the gap


class QuestionOption(_Model):
    label: str
    value: str
    recommended: bool | None = None


class Question(_Model):
    id: str
    gapIds: list[str]
    partId: str | None = None
    text: str
    why: str
    options: list[QuestionOption] = Field(default_factory=list)
    allowOther: bool = True


class Check(_Model):
    id: str
    scope: Literal["part", "assembly"]
    partId: str | None = None
    status: Literal["pass", "warn", "fail"]
    message: str


def dump(model: BaseModel) -> dict:
    return model.model_dump(exclude_none=True)
