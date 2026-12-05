"""Compare catalog rows on disposable designs before accepting a session edit."""

import hashlib
import json
import re
from copy import deepcopy

from . import brakes, candidates, fits, housings, linear_guides, standards
from .analysis import analyze, catalog_inputs


def dimensions(fields, brief, labels):
    for key, label in labels.items():
        measure = r"(?P<value>[+-]?\d+(?:\.\d+)?)\s*(?P<unit>mm|cm|inch(?:es)?|in\b|毫米|degrees?|deg|°)?"
        for pattern in (rf"(?:{label})\s*[:=ØøΦ]?\s*{measure}", rf"{measure}\s*(?:{label})"):
            if m := re.search(pattern, brief, re.I):
                fields[key] = {"value": m["value"], "unit": m["unit"] or ("mm" if key.endswith("_mm") else None), "source": m[0]}
                break


def stated(brief):
    fields = {}

    def take(key, pattern, unit=None):
        if m := re.search(pattern, brief, re.I):
            fields[key] = {"value": m[1], "source": m[0], "unit": unit}

    take("standard", r"((?:GB(?:/T)?|ISO|DIN|JB/T)\s*\d+(?:[.-]\d+)*)")
    take("housing", r"((?:UC|UEL)(?:FLU|FU|P)\s*\d{3})")
    for m in re.finditer(r"(?<![a-z0-9.])(6[0-4]\d\d)(?![\d.])", brief, re.I):
        if standards.size_entry("ISO 15", m[1]) and m[1] not in fields.get("standard", {}).get("value", ""):
            fields["bearing"] = {"value": m[1], "source": m[0]}
            break
    take("thread", r"(?<![a-z0-9])(M\d+(?:\.\d+)?)(?![\d.])")
    take("length_mm", r"M\d+(?:\.\d+)?\s*[x×*]\s*(\d+(?:\.\d+)?)", "mm")
    take("grade", r"(?:grade|class)\s*([0-9]+\.[0-9]+)")
    take("grade", r"([0-9]+\.[0-9]+)\s*级")
    dimensions(
        fields,
        brief,
        {
            "centre_height_mm": "中心高|cent(?:re|er) height",
            "inner_diameter_mm": "内径|bore",
            "outer_diameter_mm": "外径|(?:outer|outside) diameter",
            "width_mm": "轴承宽度|bearing width",
        },
    )
    return fields


def compare_design(raw, brief, images=None, affected=None, choice=None, slide_offset=None, *, target_id=None):
    req = stated(brief)
    parts = raw.get("parts", [])
    unit, bearing = (req.get(k, {}).get("value") for k in ("housing", "bearing"))
    named = req.get("standard", {}).get("value")
    rail = re.search(r"guide[ -]rail|直线导轨", brief, re.I)
    standards_parts = [p for p in parts if p.get("standard")]
    generator = None
    if named and standards._norm(named) == standards._norm(fits.SPLINE):
        generator = "spline_joint"
        row_id = re.search(r"\d+(?:[x×]\d+){3}", brief, re.I)
        if match := re.search(r"(light|medium) series", brief, re.I):
            req["series"] = {"value": match[1], "source": match[0]}
        if match := re.search(r"(中|轻)系列", brief):
            req["series"] = {"value": "medium" if match[1] == "中" else "light", "source": match[0]}
        if "outer_diameter_mm" in req:
            req["hub_outer_diameter_mm"] = req.pop("outer_diameter_mm")
        catalog = fits.SPLINE
    elif named and standards._norm(named) == standards._norm(linear_guides.STANDARD):
        generator = "linear_rail" if re.search(r"rail|导轨", brief, re.I) else "linear_carriage"
        row_id = re.search(r"(?<=size )\d+|(?<=规格)\d+", brief, re.I)
        catalog = linear_guides.STANDARD
    elif row_id := re.search(r"YWZ\d+-\d+/E\d+", brief, re.I):
        generator, catalog = "shoe_brake", "YWZ4 drum brake"
    dimensions(
        req,
        brief,
        {
            "spline_joint": {"shaft_length_mm": "shaft length|轴长", "hub_length_mm": "hub length|毂长"},
            "linear_rail": {
                "length_mm": "rail[, ]*length|导轨长",
                "rail_height_mm": "height|轨高",
                "carriage_length_mm": "carriage length|long carriage",
                "bottom_clearance_mm": "bottom clearance",
            },
            "shoe_brake": {
                "diameter_mm": "wheel(?: diameter)?",
                "stock_mm": "stock",
                "spring_turns": "spring turns",
                "shoe_angle_deg": "shoe arc",
                "thruster_x_mm": "thruster x",
            },
        }.get(generator, {}),
    )
    if generator:
        targets = [p for p in parts if p.get("family") == generator]
        designation = row_id[0].lower().replace("×", "x") if row_id and generator == "spline_joint" else row_id[0] if row_id else None
        hits = candidates.lookup(standard=catalog, designation=designation)
        if row_id:
            req["designation"] = {"value": designation, "source": row_id[0]}
        for hit in hits["exact"]:
            hit.update(family=generator, has_generator=hit["review_status"] != "unverified")
    elif unit:
        designation = re.sub(r"\s*(\d+)$", r" \1", unit.upper())
        hits = candidates.lookup(standard=housings.UNITS, designation=designation)
        for h in hits["exact"]:
            h.update(family="bearing_unit", has_generator=h["review_status"] != "unverified")
        targets = [p for p in parts if p.get("family") == "bearing_unit"]
    elif bearing:
        hits = candidates.lookup(designation=bearing)
        targets = [
            p
            for p in standards_parts
            if p["standard"].get("designation") == bearing
            or "bearing"
            in standards.table()["standards"].get(standards.exact_standard(p["standard"].get("standard", "")), {}).get("family", "")
        ]
    elif rail and not named:
        hits = candidates.lookup(query="guide rail")
        targets = [p for p in parts if p.get("family") in {h["family"] for h in hits["approximate"]}]
        req["component"] = {"value": rail[0], "source": rail[0]}
        for port in ("slide", "bolt_holes", "transverse"):
            if re.search(rf"\b{port}\b", brief, re.I):
                req["interface:" + port] = {"value": port, "source": port}
    elif named or (len(parts) == 1 and standards_parts and "thread" in req):
        targets = [
            p
            for p in standards_parts
            if not named or standards.exact_standard(p["standard"]["standard"]) == standards.exact_standard(named)
        ]
        identified = [p for p in standards_parts if re.search(rf"(?<!\w){re.escape(p['id'])}(?!\w)", brief, re.I)]
        if target_id is not None:
            targets = [p for p in standards_parts if p["id"] == target_id]
        else:
            scope_unknown = not identified and not targets
            targets = identified or targets or standards_parts
            if len(targets) > 1:
                collective = not scope_unknown and bool(
                    re.search(r"\b(?:all|bolts|screws|nuts|washers|fasteners)\b|所有|全部", brief, re.I)
                )
                return compare_parts(raw, brief, images, affected, choice, targets, collective)
        size = req.get("thread", {}).get("value")
        if len(targets) == 1:
            proposed = next(
                (
                    p["value"]
                    for p in targets[0].get("params", [])
                    if p["name"] == "size" and p.get("source") == "user" and not p.get("rule")
                ),
                targets[0]["standard"]["designation"],
            )
            size = standards.parse_designation(str(proposed))[0]
        hits = candidates.lookup(standard=targets[0]["standard"]["standard"] if len(targets) == 1 else named, designation=size)
    else:
        return analyze(raw, images, affected)

    target = targets[0] if len(targets) == 1 else None
    trials, reports = {}, []
    for hit in hits["exact"] + hits["approximate"]:
        key = " ".join(filter(None, [hit.get("standard"), hit.get("row_key")])) or hit["family"]
        draft = deepcopy(raw)
        part = next((p for p in draft["parts"] if target and p["id"] == target["id"]), None)
        if part and hit["has_generator"]:
            if unit or generator == "spline_joint":
                fields = catalog_inputs(hit["family"], hit["standard"], hit["dimensions"])
                if unit:
                    fields = {
                        k: v
                        for k, v in fields.items()
                        if not any(p["name"] == k and p.get("value") is not None for p in part.get("params", []))
                    }
                rule = f"Catalog row: {hit['standard']}:{hit['row_key']}"
                part["params"] = [p for p in part.get("params", []) if p["name"] not in fields] + [
                    {"name": k, "value": v, "source": "standard", "rule": rule} for k, v in fields.items()
                ]
            elif generator:
                if generator == "linear_rail" and slide_offset is not None and (mate := slide_mate(draft)):
                    mate["offset"] = slide_offset
            elif "standard" in hit:
                ref = part["standard"]
                ref["standard"] = hit["standard"]
                if bearing:
                    ref["designation"] = hit["designation"]
            else:
                part["family"] = hit["family"]
        trial = analyze(draft, images, affected, candidate=True) if part and hit["has_generator"] else None
        normalized = next((p for p in trial["design"]["parts"] if p["id"] == target["id"]), {}) if trial else {}
        params = {p["name"]: p.get("value") for p in normalized.get("params", [])}
        ref = normalized.get("standard") or {}
        values = {
            **params,
            **(ref.get("attributes") or {}),
            "housing": params.get("size"),
            "bearing": ref.get("designation"),
            "standard": ref.get("standard") or hit.get("standard"),
            "thread": params.get("bolt_size") if unit else standards.parse_designation(ref.get("designation", ""))[0] or None,
            "component": rail[0] if rail else None,
        }
        if generator == "shoe_brake" and params.get("diameter_mm") == brakes.shoe_row()["D"]:
            values["designation"] = brakes.shoe_row()["designation"]
        if generator == "linear_rail" and trial:
            carriages = [p for p in trial["design"]["parts"] if p.get("family") == "linear_carriage"]
            if len(carriages) == 1:
                values.update(
                    {
                        p["name"]: p.get("value")
                        for p in carriages[0]["params"]
                        if p["name"] in ("carriage_length_mm", "bottom_clearance_mm")
                    }
                )
        verdicts = []
        for k, r in req.items():
            value = values.get(k)
            if k.startswith("interface:"):
                ports = re.findall(r"\w+", hit.get("interfaces", "")) + hit.get("hole_interfaces", [])
                value = r["value"] if r["value"] in ports else "absent" if ports else None
            want = r["value"]
            if k == "standard":
                want = standards.exact_standard(want) or want
            if k.endswith("_mm"):
                want = float(want) * {"cm": 10, "in": 25.4, "inch": 25.4, "inches": 25.4}.get(r["unit"].lower(), 1)
            elif isinstance(value, (float, int)) and re.fullmatch(r"[+-]?\d+(?:\.\d+)?", str(want)):
                want = float(want)
            status = (
                "unknown"
                if value is None
                else "satisfied"
                if (value == want or standards._norm(str(value)) == standards._norm(str(want)))
                else "contradicted"
            )
            rule = next(
                (p.get("rule") for p in normalized.get("params", []) if p["name"] == ("bolt_size" if unit and k == "thread" else k)),
                None,
            )
            verdicts.append({"constraint": k, "status": status, "value": value, "source": rule or hit["source"]})
        reasons = [
            f"{v['constraint']}: {req[v['constraint']]['source']} → {v['value'] if v['value'] is not None else 'unverified'}"
            for v in verdicts
            if v["status"] != "satisfied"
        ]
        if unit and params.get("bolt_hole_mm"):
            hole = f"Ø{params['bolt_hole_mm']:g} mm"
            reasons = [f"{r} ({hole})" if r.startswith("thread:") else r for r in reasons]
        wrong_row = unit and values["housing"] and standards._norm(str(values["housing"])) != standards._norm(hit["row_key"])
        unsupported = not trial or bool(trial["errors"]) or hit.get("review_status") == "unverified" or wrong_row
        if unsupported:
            reasons.append(
                "No verified generator or matching design part"
                if not trial
                else "; ".join(trial["errors"]) or "design does not verify this catalog row"
            )
        reports.append(
            {
                "key": key,
                "family": hit.get("family", ""),
                "row": hit.get("row_key", ""),
                "source": hit["source"],
                "dimensions": hit.get("dimensions", {}),
                "reviewStatus": hit["review_status"],
                "verdicts": verdicts,
                "reasons": reasons,
            }
        )
        if not unsupported:
            trials[key] = trial
    reports.sort(key=lambda c: c["key"])
    feasible = [c["key"] for c in reports if not c["reasons"]]
    options = feasible or [c["key"] for c in reports if c["key"] in trials and all(v["status"] != "unknown" for v in c["verdicts"])]
    digest = hashlib.sha256(
        json.dumps(
            sorted(
                hits["exact"] + hits["approximate"], key=lambda h: (h.get("standard", ""), h.get("row_key", ""), h.get("family", ""))
            ),
            sort_keys=True,
        ).encode()
    ).hexdigest()[:16]
    qid = "selection:" + hashlib.sha256(json.dumps([req, reports, digest], sort_keys=True).encode()).hexdigest()[:16]
    unresolved = any(c["key"] in trials and {v["status"] for v in c["verdicts"]} - {"satisfied"} == {"unknown"} for c in reports)
    confirmed = choice and choice.get("id") == qid and choice.get("value") in options
    selected = (
        None if hits["truncated"] else choice["value"] if confirmed else feasible[0] if len(feasible) == 1 and not unresolved else None
    )
    evidence = {
        "requirements": [{"constraint": k, **r, "brief": brief} for k, r in req.items()],
        "candidates": reports,
        "chosen": None,
        "catalogVersion": standards.table()["version"] + ":" + digest,
    }
    if selected:
        row = next(c for c in reports if c["key"] == selected)
        evidence["chosen"] = {"family": row["family"], "row": row["row"] or selected}
        if selected not in feasible:
            changes = [v for v in row["verdicts"] if v["status"] == "contradicted"]
            evidence["confirmedSubstitution"] = {
                "original": {v["constraint"]: req[v["constraint"]]["value"] for v in changes},
                "accepted": {v["constraint"]: v["value"] for v in changes},
            }
        trial = trials[selected]
        if generator == "linear_rail" and re.search(r"carriage|滑块", brief, re.I):
            carriage = [p for p in trial["design"]["parts"] if p["family"] == "linear_carriage"]
            if not carriage or not all(
                any(p["name"] == "designation" and str(p.get("value")) == row["row"] for p in c["params"]) for c in carriage
            ):
                assembly_gap(trial, "assembly:matching-carriage", "A matching carriage of the selected rail size is required.")
            mate = slide_mate(trial["design"])
            if slide_offset is None and (offset := re.search(r"(?:offset|偏移)[^.;。；]*?([+-]?\d+(?:\.\d+)?)\s*mm", brief, re.I)):
                slide_offset = float(offset[1])
            actual = mate.get("offset") if mate else None
            evidence["requirements"].append({"constraint": "installed_offset", "value": slide_offset, "unit": "mm", "brief": brief})
            row["verdicts"].append(
                {
                    "constraint": "installed_offset",
                    "status": "unknown"
                    if slide_offset is None or actual is None
                    else "satisfied"
                    if actual == slide_offset
                    else "contradicted",
                    "value": actual,
                    "source": "prismatic mate offset",
                }
            )
            if mate is None or slide_offset is None or mate.get("offset") != slide_offset:
                assembly_gap(
                    trial, "assembly:slide-offset", "What is the installed carriage centre offset from the rail midpoint (mm)?"
                )
        if generator == "shoe_brake" and re.search(r"release clearance|松闸间隙", brief, re.I):
            evidence["requirements"].append({"constraint": "released_pose_clearance", "value": "verified", "brief": brief})
            row["verdicts"].append(
                {"constraint": "released_pose_clearance", "status": "unknown", "value": None, "source": "closed-pose generator"}
            )
            trial["warnings"].append("Release clearance is unverified: the generator represents the closed pose only.")
        return {**trial, "selection": evidence}
    why = "; ".join(f"{c['key']}: {', '.join(c['reasons'])}" for c in reports if c["reasons"]) or "Catalog evidence is incomplete."
    text = (
        "Candidate list truncated; narrow the requirements."
        if hits["truncated"]
        else "Which component is required: " + " or ".join(feasible) + "?"
        if len(feasible) > 1
        else why
    )
    gap = {"id": qid, "kind": "conflict", "message": text, "required": True}
    question = {
        "id": qid,
        "text": text,
        "why": why,
        "gapIds": [qid],
        "allowOther": False,
        "options": []
        if hits["truncated"]
        else [{"label": k if feasible else f"Propose substitution: {k}", "value": k} for k in options],
    }
    return {"design": raw, "errors": [], "warnings": [], "selection": evidence, "ready": False, "gaps": [gap], "questions": [question]}


def compare_parts(raw, brief, images, affected, choice, targets, collective):
    """Verify installed rows in assembly context, retaining each part's identity."""
    reports, versions, trials, substitutions, unsupported = [], [], {}, {}, []
    for part in sorted(targets, key=lambda p: p["id"]):
        pid = part["id"]
        trial = compare_design(raw, brief, images, affected, target_id=pid)
        evidence = trial["selection"]
        versions.append((pid, evidence["catalogVersion"]))
        if not evidence["chosen"]:
            question = trial["questions"][0]
            if len(question["options"]) == 1:
                trial = compare_design(
                    raw, brief, images, affected, {"id": question["id"], "value": question["options"][0]["value"]}, target_id=pid
                )
                evidence = trial["selection"]
        if not evidence["chosen"]:
            unsupported.append(f"{pid}: {part['standard']['standard']} {part['standard']['designation']}")
        for row in evidence["candidates"]:
            key = f"{pid}: {row['key']}"
            reports.append({**row, "key": key, "partId": pid})
            if evidence["chosen"] and row["row"] == evidence["chosen"]["row"]:
                trials[key] = trial
                if sub := evidence.get("confirmedSubstitution"):
                    substitutions[key] = sub
    keys = list(trials)
    group = "; ".join(keys)
    options = ([group] if len(keys) == len(targets) else []) if collective else keys
    version = hashlib.sha256(json.dumps(versions).encode()).hexdigest()[:16]
    qid = "selection:" + hashlib.sha256(json.dumps([brief, reports, version], sort_keys=True).encode()).hexdigest()[:16]
    selected = choice["value"] if choice and choice.get("id") == qid and choice.get("value") in options else None
    if collective and options and not substitutions:
        selected = group
    selection = {
        "requirements": evidence["requirements"],
        "catalogVersion": standards.table()["version"] + ":" + version,
        "candidates": reports,
        "chosen": None,
    }
    if not options:
        error = "Correct the installed designation or assembly constraints before comparing: " + "; ".join(unsupported)
        return {"design": raw, "errors": [error], "warnings": [], "selection": selection, "ready": False, "gaps": [], "questions": []}
    if selected:
        family = "part_set" if collective else next(r["family"] for r in reports if r["key"] == selected)
        selection["chosen"] = {"family": family, "row": selected}
        changes = {k: v for k, v in substitutions.items() if collective or k == selected}
        if changes:
            selection["confirmedSubstitution"] = {
                field: {k: sub[field] for k, sub in changes.items()} for field in ("original", "accepted")
            }
        # Named-standard trials verify installed rows; no individual trial replaces another part.
        return {**trials[keys[0] if collective else selected], "selection": selection}
    text = "Confirm the listed deviations for these parts?" if collective else "Which installed part does this requirement apply to?"
    gap = {"id": qid, "kind": "conflict", "message": text, "required": True}
    question = {
        "id": qid,
        "text": text,
        "why": "; ".join(f"{r['key']}: {', '.join(r['reasons'])}" for r in reports if r.get("reasons")) or text,
        "gapIds": [qid],
        "options": [{"label": k, "value": k} for k in options],
        "allowOther": False,
    }
    return {"design": raw, "errors": [], "warnings": [], "selection": selection, "ready": False, "gaps": [gap], "questions": [question]}


def assembly_gap(trial, key, text):
    trial["ready"] = False
    trial["gaps"].append({"id": key, "kind": "missing", "required": True, "message": text})
    trial["questions"].append({"id": key, "text": text, "why": text, "gapIds": [key], "options": [], "allowOther": True})


def slide_mate(design):
    families = {p["id"]: p["family"] for p in design["parts"]}
    instances = {i["id"]: families.get(i.get("partId")) for i in design["assembly"]["instances"]}
    mates = [
        m
        for m in design["assembly"]["mates"]
        if m["type"] == "prismatic"
        and instances.get(m["a"]["instanceId"]) == "linear_rail"
        and instances.get(m["b"]["instanceId"]) == "linear_carriage"
        and m["a"]["interface"] == m["b"]["interface"] == "slide"
    ]
    return mates[0] if len(mates) == 1 else None


def required_checks(brief, design):
    """Only map a requested test when its scope matches what the geometry check measures."""
    shoes = [p["id"] for p in design.get("parts", []) if p.get("family") == "shoe_brake"]
    requested = {}
    for clause in re.split(r"[.!?;。！？；\n]+", brief):
        obligation = re.search(
            r"\b(?:verify|check|validate|confirm)\s+(.+)|(?:验证|核验|检查|确认)\s*(.+)|"
            r"(.+?)\s+(?:must|shall|should|needs? to)\s+be\s+(?:verified|checked|validated|confirmed)\b",
            clause,
            re.I,
        )
        if not obligation or re.search(r"(?:do not|don't|no need to|无需|不用)\s*$", clause[: obligation.start()], re.I):
            continue
        for term in re.split(r"\s+and\s+|[,，、]|以及", next(group for group in obligation.groups() if group), flags=re.I):
            text = " ".join(term.lower().split())
            if not text:
                continue
            if re.fullmatch(r"(?:the )?closed(?:[- ]pose)? shoe contact|闭合(?:时|状态下)?(?:的)?闸瓦接触", text):
                requested["closed-contact"] = f"{shoes[0]}:shoe_contacts_wheel" if len(shoes) == 1 else None
            elif re.fullmatch(r"(?:the )?release clearance(?: in the released pose)?|松闸间隙|释放间隙", text):
                requested["release-clearance"] = None
            else:
                requested[text] = None
    return [{"requirementId": k, "checkId": v} for k, v in requested.items()]
