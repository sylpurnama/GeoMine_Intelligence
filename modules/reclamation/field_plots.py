# -*- coding: utf-8 -*-
"""Aggregate field sample plots to reclamation blocks (pure Python)."""
import math
import re
from collections import OrderedDict

CLASS_GOOD, CLASS_MODERATE, CLASS_POOR, CLASS_NONE = "Good", "Moderate", "Poor", "No data"


def to_number(value):
    """float or None (handles None, '', NaN, QGIS NULL-like strings, comma decimals)."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return None if (isinstance(value, float) and math.isnan(value)) else float(value)
    text = str(value).strip().replace(",", ".")
    if not text or text.upper() == "NULL":
        return None
    try:
        v = float(text)
    except ValueError:
        return None
    return None if math.isnan(v) else v


def parse_species(value):
    """'Acacia mangium; Samanea saman' -> {'acacia mangium', 'samanea saman'} (case-insensitive)."""
    if value is None:
        return set()
    return {s.strip().lower() for s in re.split(r"[;,|]", str(value)) if s and s.strip()}


def classify_survival(pct, good_min=80.0, moderate_min=60.0):
    """Good / Moderate / Poor from survival percentage. Thresholds are user-defined."""
    if pct is None:
        return CLASS_NONE
    if pct >= good_min:
        return CLASS_GOOD
    if pct >= moderate_min:
        return CLASS_MODERATE
    return CLASS_POOR


def _sd(values):
    n = len(values)
    if n < 2:
        return None
    mean = sum(values) / n
    return math.sqrt(sum((v - mean) ** 2 for v in values) / (n - 1))


def aggregate_plots(plots, good_min=80.0, moderate_min=60.0, min_plots=3):
    """Aggregate plot records to per-block metrics.

    Each plot is a dict: block, planted, alive, healthy, area_m2, species, height.
    Survival and health are ratio-of-sums over valid plots (not means of plot percentages).
    Returns {block: OrderedDict(fp_* metrics)}.
    """
    groups = OrderedDict()
    for p in plots:
        if p.get("block") is None:
            continue
        groups.setdefault(p["block"], []).append(p)
    result = OrderedDict()
    for block, rows in groups.items():
        issues = []
        planted = alive = 0.0
        surv_plots = []
        alive_dens = area_ha = 0.0
        healthy = alive_for_health = 0.0
        species, heights = set(), []
        bad_alive = bad_healthy = bad_neg = 0
        for p in rows:
            pl, al, he = to_number(p.get("planted")), to_number(p.get("alive")), to_number(p.get("healthy"))
            ar, ht = to_number(p.get("area_m2")), to_number(p.get("height"))
            if any(v is not None and v < 0 for v in (pl, al, he, ar, ht)):
                bad_neg += 1
                continue
            species |= parse_species(p.get("species"))
            if ht is not None:
                heights.append(ht)
            if pl is not None and al is not None:
                if al > pl:
                    bad_alive += 1
                elif pl > 0:
                    planted += pl
                    alive += al
                    surv_plots.append(100.0 * al / pl)
            if al is not None and ar is not None and ar > 0:
                alive_dens += al
                area_ha += ar / 10000.0
            if he is not None and al is not None:
                if he > al:
                    bad_healthy += 1
                else:
                    healthy += he
                    alive_for_health += al
        if len(rows) < min_plots:
            issues.append("Few plots (n={} < {})".format(len(rows), min_plots))
        if bad_neg:
            issues.append("{} plot(s) with negative values ignored".format(bad_neg))
        if bad_alive:
            issues.append("{} plot(s) with alive > planted ignored".format(bad_alive))
        if bad_healthy:
            issues.append("{} plot(s) with healthy > alive ignored".format(bad_healthy))
        surv = (100.0 * alive / planted) if planted > 0 else None
        result[block] = OrderedDict([
            ("fp_nplots", len(rows)),
            ("fp_planted", int(planted) if planted else None),
            ("fp_alive", int(alive) if planted else None),
            ("fp_surv_pct", surv),
            ("fp_surv_sd", _sd(surv_plots)),
            ("fp_dens_ha", (alive_dens / area_ha) if area_ha > 0 else None),
            ("fp_health_pct", (100.0 * healthy / alive_for_health) if alive_for_health > 0 else None),
            ("fp_species_n", len(species) if species else None),
            ("fp_height_m", (sum(heights) / len(heights)) if heights else None),
            ("fp_class", classify_survival(surv, good_min, moderate_min)),
            ("fp_flag", "; ".join(issues) if issues else "OK"),
        ])
    return result


FP_FIELDS = [("fp_nplots", "int"), ("fp_planted", "int"), ("fp_alive", "int"),
             ("fp_surv_pct", "double"), ("fp_surv_sd", "double"), ("fp_dens_ha", "double"),
             ("fp_health_pct", "double"), ("fp_species_n", "int"), ("fp_height_m", "double"),
             ("fp_class", "string"), ("fp_flag", "string")]


def empty_block_metrics():
    """Metrics for a block that has no plots."""
    d = OrderedDict((name, None) for name, _ in FP_FIELDS)
    d["fp_nplots"] = 0
    d["fp_class"] = CLASS_NONE
    d["fp_flag"] = "No plots"
    return d
