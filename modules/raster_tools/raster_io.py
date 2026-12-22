# -*- coding: utf-8 -*-
"""GDAL helpers shared by the raster tools (no QGIS objects; thread safe)."""
import os

import numpy as np
from osgeo import gdal, osr

NODATA = -9999.0
CHUNK_PIXELS = 8_000_000   # target pixels per processing strip (keeps memory bounded)


def open_raster(path):
    """Open a raster read-only, raising ValueError with a clear message on failure."""
    if not path or not os.path.isfile(path):
        raise ValueError("Raster file not found: {}".format(path))
    ds = gdal.Open(path, gdal.GA_ReadOnly)
    if ds is None:
        raise ValueError("GDAL cannot open raster: {}".format(path))
    return ds


def grid_of(ds):
    """Describe a raster grid (geotransform, size, projection)."""
    return {"gt": tuple(ds.GetGeoTransform()), "w": ds.RasterXSize, "h": ds.RasterYSize,
            "wkt": ds.GetProjection()}


def same_grid(ds, grid, tol=1e-6):
    """True when *ds* has exactly the same pixel grid and CRS as *grid*."""
    if ds.RasterXSize != grid["w"] or ds.RasterYSize != grid["h"]:
        return False
    if any(abs(a - b) > tol * max(1.0, abs(b)) for a, b in zip(ds.GetGeoTransform(), grid["gt"])):
        return False
    a, b = osr.SpatialReference(), osr.SpatialReference()
    if a.ImportFromWkt(ds.GetProjection()) != 0 or b.ImportFromWkt(grid["wkt"]) != 0:
        return ds.GetProjection() == grid["wkt"]
    return bool(a.IsSame(b))


def open_aligned(path, grid, resample="bilinear"):
    """Open *path* resampled (lazily, as VRT) onto *grid* when it differs."""
    ds = open_raster(path)
    if same_grid(ds, grid):
        return ds
    gt, w, h = grid["gt"], grid["w"], grid["h"]
    bounds = (gt[0], gt[3] + gt[5] * h, gt[0] + gt[1] * w, gt[3])
    band = ds.GetRasterBand(1)
    nodata = band.GetNoDataValue()
    vrt = gdal.Warp("", ds, format="VRT", outputBounds=bounds, width=w, height=h,
                    dstSRS=grid["wkt"], resampleAlg=resample,
                    srcNodata=nodata, dstNodata=nodata if nodata is not None else NODATA)
    if vrt is None:
        raise ValueError("Could not align raster to the reference grid: {}".format(path))
    return vrt


def band_nodata(band):
    nd = band.GetNoDataValue()
    return nd if nd is not None and np.isfinite(nd) else None


def valid_mask(arr, nodata):
    """Boolean mask of finite, non-NoData values."""
    ok = np.isfinite(arr)
    if nodata is not None:
        ok &= ~np.isclose(arr, nodata, rtol=1e-9, atol=0.0)
    return ok


def create_output(path, grid, bands, dtype, nodata=None, metadata=None, descriptions=None):
    """Create a tiled, compressed GeoTIFF on *grid*."""
    drv = gdal.GetDriverByName("GTiff")
    ds = drv.Create(path, grid["w"], grid["h"], bands, dtype,
                    options=["COMPRESS=DEFLATE", "TILED=YES", "BIGTIFF=IF_SAFER"])
    if ds is None:
        raise ValueError("Cannot create output raster: {}".format(path))
    ds.SetGeoTransform(grid["gt"])
    ds.SetProjection(grid["wkt"])
    if metadata:
        ds.SetMetadata({str(k): str(v) for k, v in metadata.items()})
    for i in range(1, bands + 1):
        b = ds.GetRasterBand(i)
        if nodata is not None and i == 1:
            b.SetNoDataValue(nodata)
        if descriptions and i <= len(descriptions):
            b.SetDescription(descriptions[i - 1])
    return ds


def strip_rows(width, n_layers=1):
    """Rows per processing strip so that strip x layers stays near CHUNK_PIXELS."""
    return max(8, int(CHUNK_PIXELS // max(1, width * max(1, n_layers))))


def pixel_area_ha(grid):
    """Pixel area in hectares for projected metric-ish CRS, else None (geographic CRS)."""
    srs = osr.SpatialReference()
    if srs.ImportFromWkt(grid["wkt"]) != 0 or not srs.IsProjected():
        return None
    unit = srs.GetLinearUnits() or 1.0
    return abs(grid["gt"][1] * grid["gt"][5]) * unit * unit / 10000.0


def index_name_of(path):
    """GeoMine index name stored in the raster metadata (GEOMINE_INDEX), or ''."""
    ds = gdal.Open(path, gdal.GA_ReadOnly)
    if ds is None:
        return ""
    try:
        return (ds.GetMetadata() or {}).get("GEOMINE_INDEX", "")
    finally:
        ds = None


def _report(progress, value):
    if progress:
        progress(float(value))
