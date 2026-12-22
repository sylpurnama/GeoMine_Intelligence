# -*- coding: utf-8 -*-
"""Temporal composite (median / mean / maximum) of index rasters, ignoring NoData."""
import warnings

import numpy as np
from osgeo import gdal

from .raster_io import (NODATA, band_nodata, create_output, grid_of, open_aligned, open_raster,
                        strip_rows, valid_mask)

METHODS = ("median", "mean", "max")


def temporal_composite(paths, out_path, method="median", min_obs=1, band=1,
                       progress=None, is_cancelled=None):
    """Combine several co-registered observations into one cleaner raster.

    Output band 1 = composite (NoData -9999), band 2 = number of valid observations.
    The first raster defines the grid; others are resampled onto it (bilinear).
    """
    if method not in METHODS:
        raise ValueError("Method must be one of {}.".format(", ".join(METHODS)))
    paths = [p for p in paths if p]
    if len(paths) < 2:
        raise ValueError("Select at least two rasters to build a composite.")
    min_obs = max(1, int(min_obs))
    ref = open_raster(paths[0])
    grid = grid_of(ref)
    sources = [ref] + [open_aligned(p, grid, "bilinear") for p in paths[1:]]
    bands, nodatas = [], []
    for p, ds in zip(paths, sources):
        if not 1 <= band <= ds.RasterCount:
            raise ValueError("Raster has no band {}: {}".format(band, p))
        b = ds.GetRasterBand(band)
        bands.append(b)
        nodatas.append(band_nodata(b))
    meta = dict(ref.GetMetadata() or {})
    meta.update({"GEOMINE_COMPOSITE": method, "GEOMINE_COMPOSITE_N": str(len(paths))})
    out = create_output(out_path, grid, 2, gdal.GDT_Float32, NODATA, meta,
                        ["composite_" + method, "valid_observations"])
    ob_val, ob_cnt = out.GetRasterBand(1), out.GetRasterBand(2)
    ob_cnt.SetNoDataValue(0)
    w, h, n = grid["w"], grid["h"], len(paths)
    rows = strip_rows(w, n + 2)
    reducer = {"median": np.nanmedian, "mean": np.nanmean, "max": np.nanmax}[method]
    for y0 in range(0, h, rows):
        if is_cancelled and is_cancelled():
            raise RuntimeError("Cancelled")
        y1 = min(h, y0 + rows)
        stack = np.full((n, y1 - y0, w), np.nan, dtype=np.float32)
        for i, (b, nd) in enumerate(zip(bands, nodatas)):
            arr = b.ReadAsArray(0, y0, w, y1 - y0).astype(np.float32)
            arr[~valid_mask(arr, nd)] = np.nan
            stack[i] = arr
        count = np.isfinite(stack).sum(axis=0)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            comp = reducer(stack, axis=0)
        comp = np.where((count >= min_obs) & np.isfinite(comp), comp, NODATA).astype(np.float32)
        ob_val.WriteArray(comp, 0, y0)
        ob_cnt.WriteArray(count.astype(np.int16), 0, y0)
        if progress:
            progress(100.0 * y1 / h)
    out.FlushCache()
    out = None
    return {"observations": n, "method": method}
