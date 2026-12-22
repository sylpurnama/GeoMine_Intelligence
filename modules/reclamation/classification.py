# -*- coding: utf-8 -*-
"""Block-level reclamation classification (pure Python, no QGIS dependency).

All thresholds are user-defined screening criteria. They are NOT regulatory
standards and must be justified/calibrated by the user for the site.
"""
from collections import OrderedDict

EPS = 1e-9

# Combined status labels (trend x target attainment).
ST_ACH_IMP = "Achieved & improving"
ST_ACH_STA = "Achieved & stable"
ST_ACH_DEC = "Achieved but declining"
ST_NOT_IMP = "Not achieved, improving"
ST_NOT_STA = "Not achieved, stable"
ST_NOT_DEC = "Not achieved & declining"
ST_INSUFF = "Insufficient data"

STATUS_ORDER = [ST_ACH_IMP, ST_ACH_STA, ST_ACH_DEC, ST_NOT_IMP, ST_NOT_STA, ST_NOT_DEC, ST_INSUFF]

# Suggested follow-up priority for each status.
PRIORITY = {
    ST_ACH_IMP: "OK",
    ST_ACH_STA: "OK",
    ST_ACH_DEC: "Medium",
    ST_NOT_IMP: "Monitor",
    ST_NOT_STA: "Medium",
    ST_NOT_DEC: "High",
    ST_INSUFF: "Review",
}

STATUS_COLORS = {
    ST_ACH_IMP: "#1b7837",
    ST_ACH_STA: "#7fbf7b",
    ST_ACH_DEC: "#f2c94c",
    ST_NOT_IMP: "#fdb863",
    ST_NOT_STA: "#e66101",
    ST_NOT_DEC: "#b2182b",
    ST_INSUFF: "#9e9e9e",
}


class EvalParams(object):
    """User-defined evaluation parameters (index units, e.g. 0.05 or 5 for %)."""

    def __init__(self, min_change=0.05, target_mean=0.30, pixel_threshold=0.30,
                 min_cover_pct=0.0, min_pixels=5, min_valid_pct=50.0):
        self.min_change = float(min_change)
        self.target_mean = float(target_mean)
        self.pixel_threshold = float(pixel_threshold)
        self.min_cover_pct = float(min_cover_pct)   # 0 disables the cover criterion
        self.min_pixels = int(min_pixels)
        self.min_valid_pct = float(min_valid_pct)


def classify_trend(delta, min_change):
    if delta is None:
        return "NoData"
    if delta >= min_change - EPS:
        return "Improving"
    if delta <= -min_change + EPS:
        return "Declining"
    return "Stable"


def classify_target(mean, cover_pct, params):
    """Return (label, note). Meets target only if the mean criterion and, when
    enabled, the minimum-cover criterion are both satisfied."""
    if mean is None:
        return "NoData", "no valid monitoring pixels"
    reasons = []
    if mean < params.target_mean - EPS:
        reasons.append("mean {:.3f} < target {:.3f}".format(mean, params.target_mean))
    if params.min_cover_pct > 0:
        if cover_pct is None or cover_pct < params.min_cover_pct - EPS:
            reasons.append("cover {} < {:.0f}%".format(
                "n/a" if cover_pct is None else "{:.0f}%".format(cover_pct), params.min_cover_pct))
    if reasons:
        return "Below target", "; ".join(reasons)
    return "Meets target", ""


def _quality_issue(stats, params):
    if not stats or not stats.get("n_total") or not stats.get("n_valid"):
        return "NoData"
    if stats["n_valid"] < params.min_pixels:
        return "Low pixel count"
    if stats["valid_pct"] < params.min_valid_pct - EPS:
        return "Low valid coverage"
    return None


def quality_flag(base, curr, params):
    """'OK' or a description of the data-quality problem and affected date(s)."""
    b, c = _quality_issue(base, params), _quality_issue(curr, params)
    if not b and not c:
        return "OK"
    if b and c:
        return b + " (both dates)" if b == c else "{} (baseline); {} (monitoring)".format(b, c)
    return "{} ({})".format(b or c, "baseline" if b else "monitoring")


def combined_status(trend, target, quality):
    if quality != "OK" or trend == "NoData" or target == "NoData":
        return ST_INSUFF
    met = target == "Meets target"
    table = {
        (True, "Improving"): ST_ACH_IMP, (True, "Stable"): ST_ACH_STA, (True, "Declining"): ST_ACH_DEC,
        (False, "Improving"): ST_NOT_IMP, (False, "Stable"): ST_NOT_STA, (False, "Declining"): ST_NOT_DEC,
    }
    return table[(met, trend)]


def _g(stats, key):
    return None if not stats else stats.get(key)


def evaluate_block(base, curr, params):
    """Evaluate one block from baseline/monitoring pixel statistics."""
    bm, cm = _g(base, "mean"), _g(curr, "mean")
    delta = (cm - bm) if (bm is not None and cm is not None) else None
    bmed, cmed = _g(base, "median"), _g(curr, "median")
    delta_med = (cmed - bmed) if (bmed is not None and cmed is not None) else None
    trend = classify_trend(delta, params.min_change)
    target, note = classify_target(cm, _g(curr, "cover_pct"), params)
    quality = quality_flag(base, curr, params)
    status = combined_status(trend, target, quality)
    if quality != "OK":
        note = (note + "; " if note else "") + "data: " + quality
    return OrderedDict([
        ("gm_delta", delta), ("gm_delta_med", delta_med),
        ("gm_trend", trend), ("gm_target", target),
        ("gm_status", status), ("gm_priority", PRIORITY[status]),
        ("gm_quality", quality), ("gm_note", note),
    ])


def summarize(records):
    """records: list of dicts with keys gm_status, gm_trend, gm_target, gm_priority,
    gm_quality, gm_area_ha. Returns an aggregate dictionary."""
    s = {
        "blocks": len(records), "area_ha": 0.0,
        "by_status": OrderedDict((k, {"n": 0, "ha": 0.0}) for k in STATUS_ORDER),
        "by_priority": {}, "reliable_blocks": 0, "reliable_ha": 0.0,
        "target_met": 0, "target_met_ha": 0.0,
    }
    for r in records:
        ha = r.get("gm_area_ha") or 0.0
        s["area_ha"] += ha
        st = r["gm_status"]
        s["by_status"][st]["n"] += 1
        s["by_status"][st]["ha"] += ha
        pr = s["by_priority"].setdefault(r["gm_priority"], {"n": 0, "ha": 0.0})
        pr["n"] += 1
        pr["ha"] += ha
        if r["gm_quality"] == "OK":
            s["reliable_blocks"] += 1
            s["reliable_ha"] += ha
            if r["gm_target"] == "Meets target":
                s["target_met"] += 1
                s["target_met_ha"] += ha
    rel = s["reliable_ha"]
    s["target_met_pct_area"] = (100.0 * s["target_met_ha"] / rel) if rel > 0 else None
    return s


# --------------------------------------------------------------------------
# Planning / cohort metrics
# --------------------------------------------------------------------------
def plan_metrics(area_ha, planned_ha=None, plant_year=None, monitoring_year=None, cover_pct=None):
    """Derived block metrics.

    * age: monitoring year - planting year (None if either is missing or negative)
    * real_pct: mapped block area as % of planned area
    * lowcov_ha: estimated area below the pixel threshold = area x (100 - cover%) / 100.
      This assumes valid pixels are representative of the whole block.
    """
    age = None
    if plant_year and monitoring_year and monitoring_year >= plant_year > 0:
        age = int(monitoring_year - plant_year)
    real = (100.0 * area_ha / planned_ha) if (area_ha is not None and planned_ha and planned_ha > 0) else None
    low = (area_ha * (100.0 - cover_pct) / 100.0) if (area_ha is not None and cover_pct is not None) else None
    return {"gm_age_yr": age, "gm_real_pct": real, "gm_lowcov_ha": low}


def summarize_cohorts(records):
    """Group records by planting year (record['cohort']); area-weighted means for reliable blocks.

    Returns a list of dicts sorted by year (unknown last)."""
    groups = {}
    for r in records:
        groups.setdefault(r.get("cohort"), []).append(r)
    out = []
    for key in sorted(groups, key=lambda k: (k is None, k if k is not None else 0)):
        rs = groups[key]
        area = sum(r.get("gm_area_ha") or 0.0 for r in rs)
        rel = [r for r in rs if r.get("gm_quality") == "OK"]
        rel_area = sum(r.get("gm_area_ha") or 0.0 for r in rel)

        def wmean(field):
            pairs = [(r.get(field), r.get("gm_area_ha") or 0.0) for r in rel if r.get(field) is not None]
            tw = sum(w for _v, w in pairs)
            return (sum(v * w for v, w in pairs) / tw) if tw > 0 else None

        met_ha = sum(r.get("gm_area_ha") or 0.0 for r in rel if r.get("gm_target") == "Meets target")
        out.append({
            "cohort": key, "blocks": len(rs), "area_ha": area, "reliable_blocks": len(rel),
            "curr_mean": wmean("curr_mean"), "curr_cov": wmean("curr_cov"),
            "meets_target_pct_area": (100.0 * met_ha / rel_area) if rel_area > 0 else None,
            "high_priority": sum(1 for r in rs if r.get("gm_priority") == "High"),
        })
    return out
