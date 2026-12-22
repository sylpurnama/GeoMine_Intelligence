# -*- coding: utf-8 -*-
"""Configurable weighted scoring of reclamation blocks (pure Python).

A *profile* (JSON) lists components; each maps a block metric (a field name) to a 0-100
score using bands, a linear ramp or a ratio to a target, and carries a weight. Profiles
ship as examples/templates only: weights and thresholds must come from the user's own
regulation or permit conditions.
"""
import json
import math
import re
from collections import OrderedDict

SCORING_TYPES = ("bands", "linear", "ratio_to_target")
ID_PATTERN = re.compile(r"^[a-z][a-z0-9_]{0,23}$")


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and not math.isnan(v)


def validate_profile(profile):
    """Return a list of human-readable problems (empty list = valid)."""
    errors = []
    if not isinstance(profile, dict):
        return ["Profile must be a JSON object."]
    if not profile.get("name"):
        errors.append("Missing 'name'.")
    comps = profile.get("components")
    if not isinstance(comps, list) or not comps:
        errors.append("'components' must be a non-empty list.")
        comps = []
    mfs = profile.get("min_final_score")
    if not _is_num(mfs) or not 0 <= mfs <= 100:
        errors.append("'min_final_score' must be a number between 0 and 100.")
    seen = set()
    for i, c in enumerate(comps, 1):
        tag = "Component {}".format(c.get("id", i) if isinstance(c, dict) else i)
        if not isinstance(c, dict):
            errors.append("{} must be an object.".format(tag))
            continue
        cid = c.get("id")
        if not isinstance(cid, str) or not ID_PATTERN.match(cid):
            errors.append("{}: 'id' must be lowercase letters/digits/underscore (max 24 chars).".format(tag))
        elif cid in seen:
            errors.append("{}: duplicate id.".format(tag))
        seen.add(cid)
        if not c.get("metric") or not isinstance(c.get("metric"), str):
            errors.append("{}: 'metric' (block field name) is required.".format(tag))
        if not _is_num(c.get("weight")) or c["weight"] <= 0:
            errors.append("{}: 'weight' must be a positive number (currently {!r}).".format(tag, c.get("weight")))
        sc = c.get("scoring")
        if not isinstance(sc, dict) or sc.get("type") not in SCORING_TYPES:
            errors.append("{}: scoring.type must be one of {}.".format(tag, ", ".join(SCORING_TYPES)))
            continue
        if sc["type"] == "bands":
            bands = sc.get("bands")
            ok = isinstance(bands, list) and bands and all(
                isinstance(b, dict) and _is_num(b.get("min")) and _is_num(b.get("score"))
                and 0 <= b["score"] <= 100 for b in bands)
            if not ok:
                errors.append("{}: bands need numeric 'min' and 'score' (0-100) – fill the template.".format(tag))
        elif sc["type"] == "linear":
            za, fa = sc.get("zero_at"), sc.get("full_at")
            if not (_is_num(za) and _is_num(fa)) or za == fa:
                errors.append("{}: linear scoring needs different numeric 'zero_at' and 'full_at'.".format(tag))
        elif sc["type"] == "ratio_to_target":
            if not _is_num(sc.get("target")) or sc["target"] <= 0:
                errors.append("{}: 'target' must be a positive number.".format(tag))
    cats = profile.get("categories")
    if cats is not None:
        if not isinstance(cats, list) or not all(isinstance(c, dict) and _is_num(c.get("min")) and c.get("label")
                                                for c in cats):
            errors.append("'categories' must be a list of {min, label}.")
    return errors


def load_profile(path):
    """Load and validate a profile; raises ValueError listing every problem."""
    try:
        with open(path, "r", encoding="utf-8") as fh:
            profile = json.load(fh)
    except (OSError, ValueError) as exc:
        raise ValueError("Cannot read scoring profile '{}': {}".format(path, exc))
    errors = validate_profile(profile)
    if errors:
        raise ValueError("Scoring profile is incomplete or invalid:\n- " + "\n- ".join(errors))
    return profile


def score_component(comp, value):
    """Score 0-100 for one component, or None when the value is missing."""
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    sc = comp["scoring"]
    if sc["type"] == "bands":
        for band in sorted(sc["bands"], key=lambda b: -b["min"]):
            if value >= band["min"]:
                return float(band["score"])
        return 0.0
    if sc["type"] == "linear":
        za, fa = float(sc["zero_at"]), float(sc["full_at"])
        frac = (value - za) / (fa - za)
        return 100.0 * min(1.0, max(0.0, frac))
    return min(100.0, max(0.0, 100.0 * value / float(sc["target"])))


def categorize(score, profile):
    cats = profile.get("categories") or [
        {"min": profile["min_final_score"], "label": "Meets minimum"}, {"min": -1e9, "label": "Below minimum"}]
    for c in sorted(cats, key=lambda c: -c["min"]):
        if score >= c["min"]:
            return c["label"]
    return cats[-1]["label"]


def score_block(profile, metrics, min_completeness=70.0):
    """Score one block. *metrics* maps field name -> numeric value (or None)."""
    out = OrderedDict()
    total_w = sum(c["weight"] for c in profile["components"])
    got_w = acc = 0.0
    for c in profile["components"]:
        s = score_component(c, metrics.get(c["metric"]))
        out["sc_" + c["id"]] = s
        if s is not None:
            got_w += c["weight"]
            acc += c["weight"] * s
    complete = 100.0 * got_w / total_w
    final = (acc / got_w) if got_w > 0 else None
    out["sc_final"] = final
    out["sc_complete"] = complete
    if final is None:
        out["sc_category"], out["sc_pass"] = "No data", "Incomplete"
    else:
        out["sc_category"] = categorize(final, profile)
        if complete < min_completeness - 1e-9:
            out["sc_pass"] = "Incomplete"
        else:
            out["sc_pass"] = "Pass" if final >= profile["min_final_score"] else "Below minimum"
    return out


def score_field_names(profile):
    """(name, kind) pairs for the output fields of a profile."""
    fields = [("sc_" + c["id"], "double") for c in profile["components"]]
    return fields + [("sc_final", "double"), ("sc_complete", "double"),
                     ("sc_category", "string"), ("sc_pass", "string")]
