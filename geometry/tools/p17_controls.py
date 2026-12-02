"""Build the three cold #145 controls with the normal geometry service; export the actual STEP."""

import argparse
import json
from pathlib import Path
from shutil import copyfile

from forgespec_geo.build import DATA_DIR, build, check


def design(control):
    d = json.loads(
        (
            Path(__file__).resolve().parents[1] / "tests/fixtures/p17_spur.json"
        ).read_text()
    )
    parts = {p["id"]: p for p in d["parts"]}
    asm = d["assembly"]
    for half in ("base", "lid"):
        parts[half]["params"].append(
            {"name": "outer_ring_shoulders", "value": "spur", "source": "default"}
        )
    d["parts"].append(
        {
            "id": "packing",
            "name": "Outer race packing",
            "kind": "custom",
            "material": "steel",
            "family": "spacer",
            "params": [
                {"name": k, "value": v, "source": "default"}
                for k, v in [
                    ("length_mm", 1),
                    ("outer_diameter_mm", 72),
                    ("inner_diameter_mm", 66),
                ]
            ],
        }
    )

    def on_case(name, axis, instance, offset, angle=0):
        return {
            "id": name,
            "type": "coaxial",
            "a": {"instanceId": "base", "interface": axis},
            "b": {"instanceId": instance, "interface": "axis"},
            "offset": offset,
            "angle": angle,
        }

    shims = [("fixed_input", "gear_axis", -41), ("fixed_output", "output_axis", -41)]
    if control == "trapped":
        shims.append(("trapped_input", "gear_axis", 40))
    for name, axis, offset in shims:
        asm["instances"].append({"id": name, "partId": "packing", "qty": 1})
        asm["mates"].append(on_case(name + "_seat", axis, name, offset))
    if control == "displaced":
        # Both wheels stay in the cavity. The original mesh relation survives; it no longer locates the wheel.
        next(m for m in asm["mates"] if m["id"] == "pinion_axis")["offset"] = -11
        asm["mates"].insert(
            0, on_case("wheel_position", "output_axis", "wheel", 11, 182.25)
        )
    return d


def export(control, destination):
    out = build(design(control))
    if not out["ok"] or out["notes"]:
        raise ValueError(out.get("errors") or out.get("notes") or out.get("gaps"))
    failures = [c for c in check(out["jobId"]) if c["status"] != "pass"]
    if failures:
        raise ValueError(failures)
    copyfile(DATA_DIR / "jobs" / out["jobId"] / "model.step", destination)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("control", choices=["positive", "trapped", "displaced"])
    parser.add_argument("step", type=Path)
    args = parser.parse_args()
    export(args.control, args.step)
