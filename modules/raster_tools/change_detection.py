# -*- coding: utf-8 -*-
"""Change maps between a baseline and a monitoring index raster."""
import numpy as np
from osgeo import gdal

from .raster_io import (NODATA, band_nodata, create_output, grid_of, open_aligned, open_raster,
                        pixel_area_ha, strip_rows, valid_mask)

# Transition classes (pixel threshold separates 'low' from 'vegetated').
T_LOW_LOW, T_GAIN, T_LOSS, T_VEG_VEG = 1, 2, 3, 4
TRANSITION_LABELS = {T_LOW_LOW: "Persistently below threshold", T_GAIN: "Gained cover",
                     T_LOSS: "Lost cover", T_VEG_VEG: "Persistently above threshold"}
# Trend classes (minimum change separates stable from improving/declining).
TR_DECLINE, TR_STABLE, TR_IMPROVE = 1, 2, 3
TREND_LABELS = {TR_DECLINE: "Declining", TR_STABLE: "Stable", TR_IMPROVE: "Improving"}
EPS = 1e-9


def change_maps(base_path, curr_path, out_delta=None, out_transition=None, out_trend=None,
                min_change=0.05, pixel_threshold=0.30, base_band=1, curr_band=1,
                progress=None, is_cancelled=None):
    """Create delta (Float32), transition (Byte) and trend (Byte) rasters.

    The monitoring raster is resampled onto the baseline grid. Returns pixel counts and,
    for projected grids, area in hectares per class.
    """
    if not (out_delta or out_transition or out_trend):
        raise ValueError("Choose at least one output raster.")
    base = open_raster(base_path)
    grid = grid_of(base)
    curr = open_aligned(curr_path, grid, "bilinear")
    for ds, band, label in ((base, base_band, "Baseline"), (curr, curr_band, "Monitoring")):
        if not 1 <= band <= ds.RasterCount:
            raise ValueError("{} raster has no band {}.".format(label, band))
    bb, cb = base.GetRasterBand(base_band), curr.GetRasterBand(curr_band)
    nd_b, nd_c = band_nodata(bb), band_nodata(cb)
    meta = dict(base.GetMetadata() or {})
    outs = {}
    if out_delta:
        outs["delta"] = create_output(out_delta, grid, 1, gdal.GDT_Float32, NODATA, meta, ["delta"])
    if out_transition:
        t = create_output(out_transition, grid, 1, gdal.GDT_Byte, None, meta, ["transition"])
        t.GetRasterBand(1).SetNoDataValue(0)
        outs["transition"] = t
    if out_trend:
        t = create_output(out_trend, grid, 1, gdal.GDT_Byte, None, meta, ["trend"])
        t.GetRasterBand(1).SetNoDataValue(0)
        outs["trend"] = t
    w, h = grid["w"], grid["h"]
    rows = strip_rows(w, 4)
    trans_counts = {k: 0 for k in TRANSITION_LABELS}
    trend_counts = {k: 0 for k in TREND_LABELS}
    delta_sum, delta_n = 0.0, 0
    for y0 in range(0, h, rows):
        if is_cancelled and is_cancelled():
            raise RuntimeError("Cancelled")
        y1 = min(h, y0 + rows)
        a = bb.ReadAsArray(0, y0, w, y1 - y0).astype(np.float64)
        b = cb.ReadAsArray(0, y0, w, y1 - y0).astype(np.float64)
        ok = valid_mask(a, nd_b) & valid_mask(b, nd_c)
        delta = b - a
        low_a, low_b = a < pixel_threshold - EPS, b < pixel_threshold - EPS
        trans = np.zeros(a.shape, dtype=np.uint8)
        trans[ok & low_a & low_b] = T_LOW_LOW
        trans[ok & low_a & ~low_b] = T_GAIN
        trans[ok & ~low_a & low_b] = T_LOSS
        trans[ok & ~low_a & ~low_b] = T_VEG_VEG
        trend = np.zeros(a.shape, dtype=np.uint8)
        trend[ok & (delta >= min_change - EPS)] = TR_IMPROVE
        trend[ok & (delta <= -min_change + EPS)] = TR_DECLINE
        trend[ok & (trend == 0)] = TR_STABLE
        if "delta" in outs:
            d = np.where(ok, delta, NODATA).astype(np.float32)
            outs["delta"].GetRasterBand(1).WriteArray(d, 0, y0)
        if "transition" in outs:
            outs["transition"].GetRasterBand(1).WriteArray(trans, 0, y0)
        if "trend" in outs:
            outs["trend"].GetRasterBand(1).WriteArray(trend, 0, y0)
        for k in trans_counts:
            trans_counts[k] += int((trans == k).sum())
        for k in trend_counts:
            trend_counts[k] += int((trend == k).sum())
        delta_sum += float(delta[ok].sum())
        delta_n += int(ok.sum())
        if progress:
            progress(100.0 * y1 / h)
    for ds in outs.values():
        ds.FlushCache()
    outs.clear()
    px_ha = pixel_area_ha(grid)
    conv = (lambda n: n * px_ha) if px_ha else (lambda n: None)
    return {
        "valid_pixels": delta_n,
        "mean_delta": (delta_sum / delta_n) if delta_n else None,
        "transition_pixels": trans_counts, "trend_pixels": trend_counts,
        "transition_ha": {k: conv(v) for k, v in trans_counts.items()},
        "trend_ha": {k: conv(v) for k, v in trend_counts.items()},
        "pixel_area_ha": px_ha,
    }
