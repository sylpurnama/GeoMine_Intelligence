# -*- coding: utf-8 -*-
"""Per-polygon pixel statistics from a raster (GDAL + numpy, no QGIS objects).

Safe to run in a background thread. Geometries must already be in the raster CRS
(passed as WKT). Pixel membership uses the pixel-centre rule (same as QGIS zonal
statistics), so a polygon smaller than a pixel may contain zero pixels.
"""
import math
import numpy as np
from osgeo import gdal, ogr


def _empty_stats(n_total=0):
    return {"n_total": int(n_total), "n_valid": 0, "valid_pct": 0.0, "mean": None,
            "median": None, "std": None, "p10": None, "p90": None, "cover_pct": None}


def _polygon_only(geom):
    """Keep only polygonal parts (makeValid can return lines/points); flatten Z/M."""
    if geom is None or geom.IsEmpty():
        return None
    geom.FlattenTo2D()
    flat = ogr.GT_Flatten(geom.GetGeometryType())
    if flat in (ogr.wkbPolygon, ogr.wkbMultiPolygon):
        return geom
    if flat == ogr.wkbGeometryCollection:
        multi = ogr.Geometry(ogr.wkbMultiPolygon)
        for i in range(geom.GetGeometryCount()):
            part = _polygon_only(geom.GetGeometryRef(i).Clone())
            if part is None:
                continue
            if ogr.GT_Flatten(part.GetGeometryType()) == ogr.wkbPolygon:
                multi.AddGeometry(part)
            else:
                for j in range(part.GetGeometryCount()):
                    multi.AddGeometry(part.GetGeometryRef(j).Clone())
        return None if multi.IsEmpty() else multi
    return None


def _memory_ogr_datasource():
    for name in ("Memory", "MEM"):
        drv = ogr.GetDriverByName(name)
        if drv is not None:
            ds = drv.CreateDataSource("")
            if ds is not None:
                return ds
    raise RuntimeError("GDAL/OGR in-memory vector driver is not available.")


def _polygon_mask(geom, gt, c0, r0, w, h):
    """Boolean mask (h, w) of pixels whose centre falls inside the polygon."""
    mem = gdal.GetDriverByName("MEM").Create("", w, h, 1, gdal.GDT_Byte)
    mem.SetGeoTransform((gt[0] + c0 * gt[1], gt[1], 0.0, gt[3] + r0 * gt[5], 0.0, gt[5]))
    vds = _memory_ogr_datasource()
    layer = vds.CreateLayer("g", None, ogr.wkbUnknown)
    feat = ogr.Feature(layer.GetLayerDefn())
    feat.SetGeometry(geom)
    layer.CreateFeature(feat)
    err = gdal.RasterizeLayer(mem, [1], layer, burn_values=[1])
    if err != 0:
        raise RuntimeError("GDAL rasterization of a block polygon failed (code {}).".format(err))
    mask = mem.GetRasterBand(1).ReadAsArray().astype(bool)
    mem = None
    vds = None
    return mask


def compute_block_stats(raster_path, geometries, pixel_threshold, band=1,
                        progress=None, is_cancelled=None):
    """Return {key: stats} for each (key, wkt) in *geometries*.

    stats keys: n_total (pixels whose centre is in the polygon), n_valid,
    valid_pct (n_valid / n_total * 100), mean, median, std, p10, p90 and
    cover_pct (% of valid pixels with value >= pixel_threshold).
    A wkt of None yields empty (NoData) statistics.
    """
    ds = gdal.Open(raster_path, gdal.GA_ReadOnly)
    if ds is None:
        raise ValueError("GDAL cannot open raster: {}".format(raster_path))
    try:
        gt = ds.GetGeoTransform()
        if gt[2] != 0 or gt[4] != 0 or gt[1] <= 0 or gt[5] >= 0:
            raise ValueError("Only north-up rasters (no rotation) are supported: {}".format(raster_path))
        if band < 1 or band > ds.RasterCount:
            raise ValueError("Raster has no band {}.".format(band))
        rb = ds.GetRasterBand(band)
        nodata = rb.GetNoDataValue()
        xs, ys = ds.RasterXSize, ds.RasterYSize
        items = list(geometries)
        out = {}
        total = max(len(items), 1)
        for i, (key, wkt) in enumerate(items, 1):
            if is_cancelled and is_cancelled():
                break
            out[key] = _block(rb, gt, xs, ys, nodata, wkt, pixel_threshold)
            if progress and (i % 10 == 0 or i == total):
                progress(100.0 * i / total)
        return out
    finally:
        ds = None


def _block(rb, gt, xs, ys, nodata, wkt, thr):
    if not wkt:
        return _empty_stats()
    geom = _polygon_only(ogr.CreateGeometryFromWkt(wkt))
    if geom is None:
        return _empty_stats()
    minx, maxx, miny, maxy = geom.GetEnvelope()
    c0 = max(int(math.floor((minx - gt[0]) / gt[1])), 0)
    c1 = min(int(math.ceil((maxx - gt[0]) / gt[1])), xs)
    r0 = max(int(math.floor((maxy - gt[3]) / gt[5])), 0)
    r1 = min(int(math.ceil((miny - gt[3]) / gt[5])), ys)
    if c1 <= c0 or r1 <= r0:
        return _empty_stats()
    w, h = c1 - c0, r1 - r0
    mask = _polygon_mask(geom, gt, c0, r0, w, h)
    n_total = int(mask.sum())
    if n_total == 0:
        return _empty_stats()
    data = rb.ReadAsArray(c0, r0, w, h)
    if data is None:
        raise RuntimeError("Could not read raster window.")
    data = data.astype(np.float64)
    valid = mask & np.isfinite(data)
    if nodata is not None and np.isfinite(nodata):
        valid &= ~np.isclose(data, nodata, rtol=1e-9, atol=0.0)
    vals = data[valid]
    stats = _empty_stats(n_total)
    n_valid = int(vals.size)
    stats["n_valid"] = n_valid
    stats["valid_pct"] = 100.0 * n_valid / n_total
    if n_valid:
        p10, p90 = np.percentile(vals, [10, 90])
        stats.update(mean=float(vals.mean()), median=float(np.median(vals)),
                     std=float(vals.std()), p10=float(p10), p90=float(p90),
                     cover_pct=float(100.0 * np.count_nonzero(vals >= thr) / n_valid))
    return stats
