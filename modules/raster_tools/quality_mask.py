# -*- coding: utf-8 -*-
"""Apply a quality (cloud/shadow/snow) mask to an index raster.

Supported quality layers:
* Sentinel-2 L2A Scene Classification Layer (SCL)
* Landsat Collection 2 Level-2 QA_PIXEL bit flags
* any user-made binary mask raster
"""
import numpy as np
from osgeo import gdal

from .raster_io import (NODATA, band_nodata, create_output, grid_of, open_aligned, open_raster,
                        strip_rows, valid_mask)

SENSOR_S2_SCL = "sentinel2_scl"
SENSOR_LANDSAT_QA = "landsat_qa_pixel"
MASK_NONZERO = "mask_nonzero"
MASK_ZERO = "mask_zero"
SENSORS = (SENSOR_S2_SCL, SENSOR_LANDSAT_QA, MASK_NONZERO, MASK_ZERO)

# SCL classes: 0 no data, 1 saturated/defective, 3 cloud shadow, 8/9 cloud medium/high
# probability, 10 thin cirrus, 11 snow/ice. Class 6 (water) is optional.
S2_DEFAULT_MASKED = (0, 1, 3, 8, 9, 10, 11)
S2_WATER = 6
# Landsat C2 QA_PIXEL bits: 0 fill, 1 dilated cloud, 2 cirrus, 3 cloud, 4 shadow, 5 snow, 7 water
LANDSAT_DEFAULT_BITS = (0, 1, 2, 3, 4, 5)
LANDSAT_WATER_BIT = 7
MAX_DILATION = 5


def parse_classes(text):
    """'2, 7;12' -> (2, 7, 12). Empty -> ()."""
    out = []
    for token in str(text or "").replace(";", ",").split(","):
        token = token.strip()
        if token:
            try:
                out.append(int(token))
            except ValueError:
                raise ValueError("Extra classes must be integers separated by commas: '{}'".format(text))
    return tuple(out)


def invalid_from_qa(qa, sensor, mask_water=False, extra_classes=()):
    """Return a boolean array that is True where the quality layer flags a pixel as unusable."""
    if sensor == SENSOR_S2_SCL:
        classes = set(S2_DEFAULT_MASKED) | set(extra_classes)
        if mask_water:
            classes.add(S2_WATER)
        return np.isin(qa.astype(np.int64), list(classes))
    if sensor == SENSOR_LANDSAT_QA:
        bits = set(LANDSAT_DEFAULT_BITS)
        if mask_water:
            bits.add(LANDSAT_WATER_BIT)
        bitmask = sum(1 << b for b in bits)
        flagged = (qa.astype(np.int64) & bitmask) != 0
        if extra_classes:
            flagged |= np.isin(qa.astype(np.int64), list(extra_classes))
        return flagged
    if sensor == MASK_NONZERO:
        return qa != 0
    if sensor == MASK_ZERO:
        return qa == 0
    raise ValueError("Unknown quality layer type: {}".format(sensor))


def dilate(mask, pixels):
    """Grow True regions by *pixels* (square structuring element)."""
    if pixels <= 0:
        return mask
    h, w = mask.shape
    padded = np.pad(mask, pixels, mode="constant", constant_values=False)
    out = np.zeros_like(mask)
    for dy in range(2 * pixels + 1):
        for dx in range(2 * pixels + 1):
            out |= padded[dy:dy + h, dx:dx + w]
    return out


def apply_quality_mask(index_path, qa_path, out_path, sensor, mask_water=False, extra_classes=(),
                       dilate_px=0, index_band=1, qa_band=1, progress=None, is_cancelled=None):
    """Write a copy of the index raster with flagged pixels set to NoData.

    Returns a dict with valid_before, valid_after and masked_pct (of originally valid pixels).
    """
    if sensor not in SENSORS:
        raise ValueError("Unknown quality layer type: {}".format(sensor))
    dilate_px = int(max(0, min(MAX_DILATION, dilate_px)))
    src = open_raster(index_path)
    if not 1 <= index_band <= src.RasterCount:
        raise ValueError("Index raster has no band {}.".format(index_band))
    grid = grid_of(src)
    qa_ds = open_aligned(qa_path, grid, "near")
    if not 1 <= qa_band <= qa_ds.RasterCount:
        raise ValueError("Quality raster has no band {}.".format(qa_band))
    ib, qb = src.GetRasterBand(index_band), qa_ds.GetRasterBand(qa_band)
    nodata = band_nodata(ib)
    meta = dict(src.GetMetadata() or {})
    meta["GEOMINE_QUALITY_MASK"] = sensor
    out = create_output(out_path, grid, 1, gdal.GDT_Float32, NODATA, meta,
                        [ib.GetDescription() or meta.get("GEOMINE_INDEX", "index")])
    ob = out.GetRasterBand(1)
    w, h = grid["w"], grid["h"]
    rows = strip_rows(w, 3)
    before = after = 0
    for y0 in range(0, h, rows):
        if is_cancelled and is_cancelled():
            raise RuntimeError("Cancelled")
        y1 = min(h, y0 + rows)
        ya, yb = max(0, y0 - dilate_px), min(h, y1 + dilate_px)
        qa = qb.ReadAsArray(0, ya, w, yb - ya)
        bad = invalid_from_qa(qa, sensor, mask_water, extra_classes)
        if dilate_px:
            bad = dilate(bad, dilate_px)[y0 - ya: y0 - ya + (y1 - y0)]
        data = ib.ReadAsArray(0, y0, w, y1 - y0).astype(np.float32)
        ok = valid_mask(data, nodata)
        before += int(ok.sum())
        keep = ok & ~bad
        after += int(keep.sum())
        data[~keep] = NODATA
        ob.WriteArray(data, 0, y0)
        if progress:
            progress(100.0 * y1 / h)
    ob.FlushCache()
    out.FlushCache()
    out = None
    pct = 100.0 * (before - after) / before if before else 0.0
    return {"valid_before": before, "valid_after": after, "masked_pct": pct}
