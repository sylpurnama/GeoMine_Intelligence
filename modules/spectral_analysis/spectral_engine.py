"""GeoMine v0.3.9 Spectral Index Engine.

Disk-backed alignment (lazy VRT + warp) and chunked processing. Geographic
(lat/lon) inputs are automatically reprojected to the matching UTM zone so
that the output resolution is always interpreted in metres.
"""
import os
import math
import shutil
import tempfile
import numpy as np
from osgeo import gdal, osr
from .index_catalog import INDEX_CATALOG, SENSOR_STACKS

gdal.UseExceptions()
CHUNK_ROWS = 512
NODATA = -9999.0
MAX_OUTPUT_PIXELS = 2_000_000_000


# --------------------------------------------------------------------------
# Raster inspection / grid definition
# --------------------------------------------------------------------------
def inspect_raster(path):
    ds = gdal.Open(path, gdal.GA_ReadOnly)
    if ds is None:
        raise ValueError("GDAL cannot open: {}".format(path))
    try:
        srs = osr.SpatialReference()
        wkt = ds.GetProjection()
        crs_name, is_geographic = "", False
        if wkt:
            srs.ImportFromWkt(wkt)
            crs_name = srs.GetName() or ""
            is_geographic = bool(srs.IsGeographic())
        return {"bands": ds.RasterCount, "width": ds.RasterXSize, "height": ds.RasterYSize,
                "projection": wkt, "geotransform": ds.GetGeoTransform(),
                "driver": ds.GetDriver().ShortName,
                "crs_name": crs_name, "is_geographic": is_geographic}
    finally:
        ds = None


def _traditional_order(srs):
    if hasattr(srs, "SetAxisMappingStrategy") and hasattr(osr, "OAMS_TRADITIONAL_GIS_ORDER"):
        srs.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    return srs


def _utm_srs_for(lon, lat):
    zone = int((lon + 180.0) // 6.0) % 60 + 1
    epsg = (32600 if lat >= 0 else 32700) + zone
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(epsg)
    return _traditional_order(srs), epsg


def _target_grid(reference_path, target_resolution):
    ds = gdal.Open(reference_path, gdal.GA_ReadOnly)
    if ds is None:
        raise ValueError("Cannot open reference raster.")
    try:
        if not ds.GetProjection():
            raise ValueError("Reference raster has no CRS. Define its CRS before processing.")
        gt = ds.GetGeoTransform()
        if abs(gt[2]) > 1e-10 or abs(gt[4]) > 1e-10:
            raise ValueError("Rotated reference rasters are not supported.")
        src_srs = _traditional_order(osr.SpatialReference())
        src_srs.ImportFromWkt(ds.GetProjection())

        x0, x1 = gt[0], gt[0] + gt[1] * ds.RasterXSize
        y0, y1 = gt[3], gt[3] + gt[5] * ds.RasterYSize
        xmin, xmax = min(x0, x1), max(x0, x1)
        ymin, ymax = min(y0, y1), max(y0, y1)
        source_extent = (xmin, ymin, xmax, ymax)

        reprojected_from = None
        if src_srs.IsGeographic():
            # NOTE: GDAL reports a linear unit of 1.0 for geographic CRSs, so the
            # old "linear unit == 1" test silently accepted degrees and produced a
            # 1x1 grid. Reproject to UTM instead.
            dst_srs, epsg = _utm_srs_for((xmin + xmax) / 2.0, (ymin + ymax) / 2.0)
            ct = osr.CoordinateTransformation(src_srs, dst_srs)
            xs, ys = [], []
            n = 25  # densify the outline so curved edges are covered
            for i in range(n + 1):
                fx = xmin + (xmax - xmin) * i / n
                fy = ymin + (ymax - ymin) * i / n
                for px, py in ((fx, ymin), (fx, ymax), (xmin, fy), (xmax, fy)):
                    tx, ty, _ = ct.TransformPoint(px, py)
                    xs.append(tx); ys.append(ty)
            xmin, xmax, ymin, ymax = min(xs), max(xs), min(ys), max(ys)
            wkt = dst_srs.ExportToWkt()
            reprojected_from = "geographic CRS -> EPSG:{}".format(epsg)
        else:
            if abs(float(src_srs.GetLinearUnits()) - 1.0) > 1e-6:
                raise ValueError(
                    "Output resolution is specified in metres. Reproject the input to a CRS "
                    "whose linear unit is metre (for example UTM) before processing.")
            wkt = ds.GetProjection()

        width = max(1, int(math.ceil((xmax - xmin) / target_resolution)))
        height = max(1, int(math.ceil((ymax - ymin) / target_resolution)))
        if width * height > MAX_OUTPUT_PIXELS:
            raise ValueError(
                "Output grid would be {} x {} pixels at {} m. Increase the output resolution.".format(
                    width, height, target_resolution))
        xmax = xmin + width * target_resolution
        ymin = ymax - height * target_resolution
        return {"xmin": xmin, "ymin": ymin, "xmax": xmax, "ymax": ymax,
                "width": width, "height": height, "wkt": wkt,
                "gt": (xmin, target_resolution, 0, ymax, 0, -target_resolution),
                "source_extent": source_extent, "source_size": (ds.RasterXSize, ds.RasterYSize),
                "reprojected": reprojected_from}
    finally:
        ds = None


def _prepare_aligned_band(source_path, band_number, target_path, grid):
    src = gdal.Open(source_path, gdal.GA_ReadOnly)
    if src is None:
        raise ValueError("Cannot open input raster: {}".format(source_path))
    try:
        if not src.GetProjection():
            raise ValueError("Input raster has no CRS: {}".format(source_path))
        if band_number < 1 or band_number > src.RasterCount:
            raise ValueError("Band {} outside raster band range 1-{}.".format(band_number, src.RasterCount))
        source_nodata = src.GetRasterBand(int(band_number)).GetNoDataValue()
        downsampling = grid["width"] * grid["height"] < src.RasterXSize * src.RasterYSize
        # Lazy single-band VRT: no full-size temporary copy of the mosaic band.
        vrt_path = target_path + ".vrt"
        vrt = gdal.Translate(vrt_path, src, options=gdal.TranslateOptions(
            format="VRT", bandList=[int(band_number)]))
    finally:
        src = None
    if vrt is None:
        raise RuntimeError("Could not extract source band.")
    warp_kwargs = dict(
        format="GTiff", dstSRS=grid["wkt"],
        outputBounds=(grid["xmin"], grid["ymin"], grid["xmax"], grid["ymax"]),
        width=grid["width"], height=grid["height"],
        resampleAlg=gdal.GRA_Average if downsampling else gdal.GRA_Bilinear,
        dstNodata=NODATA, outputType=gdal.GDT_Float32,
        creationOptions=["TILED=YES", "COMPRESS=LZW", "BIGTIFF=IF_SAFER"])
    if source_nodata is not None:
        warp_kwargs["srcNodata"] = float(source_nodata)
    aligned = gdal.Warp(target_path, vrt, options=gdal.WarpOptions(**warp_kwargs))
    vrt = None
    if aligned is None:
        raise RuntimeError("GDAL could not align {}".format(source_path))
    aligned = None
    return target_path


# --------------------------------------------------------------------------
# Maths
# --------------------------------------------------------------------------
def _reflectance(arr, sensor, scaling_mode, custom_scale_factor=10000.0):
    values = arr.astype(np.float32)
    if scaling_mode == "Already reflectance (0-1)":
        return values
    if scaling_mode == "Raw DN / custom scale":
        scale = float(custom_scale_factor)
        if scale <= 0:
            raise ValueError("Custom scale factor must be greater than zero.")
        return values / scale
    if sensor == "Sentinel-2 L2A":
        return values / 10000.0
    if sensor.startswith("Landsat"):
        return values * 0.0000275 - 0.2
    raise ValueError(
        "For UAV/aerial imagery, choose 'Already reflectance (0-1)' or "
        "'Raw DN / custom scale' and enter the correct scale factor. "
        "Do not assume satellite scaling for drone imagery.")


def _ratio(num, den, valid):
    out = np.full(num.shape, NODATA, dtype=np.float32)
    valid = valid & np.isfinite(num) & np.isfinite(den) & (np.abs(den) > 1e-10)
    np.divide(num, den, out=out, where=valid)
    out[~valid] = NODATA
    return out, valid


def _compute_index(name, a, valid, savi_l, ndvi_soil, ndvi_veg):
    """Return (result, ok_mask) for one index from reflectance arrays `a`."""
    if name == "NDVI":
        return _ratio(a["NIR"] - a["RED"], a["NIR"] + a["RED"], valid)
    if name == "EVI":
        den = a["NIR"] + 6 * a["RED"] - 7.5 * a["BLUE"] + 1
        return _ratio(2.5 * (a["NIR"] - a["RED"]), den, valid)
    if name == "SAVI":
        L = float(savi_l)
        return _ratio((1 + L) * (a["NIR"] - a["RED"]), a["NIR"] + a["RED"] + L, valid)
    if name == "NDMI":
        return _ratio(a["NIR"] - a["SWIR1"], a["NIR"] + a["SWIR1"], valid)
    if name == "BSI":
        s = a["SWIR1"] + a["RED"]; v = a["NIR"] + a["BLUE"]
        return _ratio(s - v, s + v, valid)
    if name == "NDRE":
        return _ratio(a["NIR_NARROW"] - a["RED_EDGE"], a["NIR_NARROW"] + a["RED_EDGE"], valid)
    if name == "NBR":
        return _ratio(a["NIR"] - a["SWIR2"], a["NIR"] + a["SWIR2"], valid)
    if name == "FVC":
        ndvi, ok = _ratio(a["NIR"] - a["RED"], a["NIR"] + a["RED"], valid)
        res = np.clip((ndvi - float(ndvi_soil)) / (float(ndvi_veg) - float(ndvi_soil)), 0, 1).astype(np.float32) * 100
        res[~ok] = NODATA
        return res, ok
    g, r, b = a["GREEN"], a["RED"], a["BLUE"]
    if name == "VARI":
        return _ratio(g - r, g + r - b, valid)
    if name == "GLI":
        return _ratio(2 * g - r - b, 2 * g + r + b, valid)
    if name == "ExG":
        return (2 * g - r - b).astype(np.float32), valid.copy()
    if name == "TGI":
        return (g - 0.39 * r - 0.61 * b).astype(np.float32), valid.copy()
    raise ValueError("No implementation for " + name)


def _valid_mask(raw, nodata):
    valid = np.isfinite(raw) & (raw != NODATA)
    if nodata is not None:
        valid &= raw != nodata
    return valid


def _band_diagnostics(path, grid):
    ds = gdal.Open(path, gdal.GA_ReadOnly)
    try:
        rb = ds.GetRasterBand(1)
        nd = rb.GetNoDataValue()
        count, vmin, vmax = 0, None, None
        for y in range(0, grid["height"], CHUNK_ROWS):
            h = min(CHUNK_ROWS, grid["height"] - y)
            block = rb.ReadAsArray(0, y, grid["width"], h)
            vals = block[_valid_mask(block, nd)]
            if vals.size:
                count += int(vals.size)
                lo, hi = float(vals.min()), float(vals.max())
                vmin = lo if vmin is None else min(vmin, lo)
                vmax = hi if vmax is None else max(vmax, hi)
        return {"valid_pixels": count, "min": vmin, "max": vmax, "nodata": nd,
                "size": [grid["width"], grid["height"]]}
    finally:
        rb = None; ds = None


# --------------------------------------------------------------------------
# Main entry point
# --------------------------------------------------------------------------
def calculate_indices(input_mode, sensor, selected_indices, output_dir,
                      multiband_path=None, band_numbers=None, single_band_paths=None,
                      scaling_mode="Automatic by sensor", savi_l=0.5,
                      ndvi_soil=0.2, ndvi_vegetation=0.86,
                      target_resolution=None, progress_callback=None,
                      custom_scale_factor=10000.0):
    if not selected_indices:
        raise ValueError("Select at least one index.")
    unknown = [x for x in selected_indices if x not in INDEX_CATALOG]
    if unknown:
        raise ValueError("Unsupported indices: " + ", ".join(unknown))
    if sensor.startswith("Landsat") and "NDRE" in selected_indices:
        raise ValueError("NDRE is unavailable for Landsat 8/9 because these sensors do not have a red-edge band. Use Sentinel-2.")
    if not (0 <= savi_l <= 1):
        raise ValueError("SAVI L factor must be between 0 and 1.")
    if ndvi_vegetation <= ndvi_soil:
        raise ValueError("FVC vegetation endmember must exceed soil endmember.")
    if input_mode not in ("Multiband raster", "Separate single-band rasters"):
        raise ValueError("Unsupported input mode.")
    os.makedirs(output_dir, exist_ok=True)
    required = sorted(set(b for idx in selected_indices for b in INDEX_CATALOG[idx]["bands"]))

    if input_mode == "Multiband raster":
        if not multiband_path or not os.path.isfile(multiband_path):
            raise ValueError("Select a valid multiband raster.")
        info = inspect_raster(multiband_path)
        mapping = dict(SENSOR_STACKS[sensor])
        if band_numbers:
            mapping.update({k: int(v) for k, v in band_numbers.items() if v is not None})
        missing = [b for b in required if b not in mapping or mapping[b] < 1 or mapping[b] > info["bands"]]
        if missing:
            raise ValueError("Missing/invalid band mapping: {}. Confirm canonical stack order or edit band numbers.".format(", ".join(missing)))
        sources = {b: (multiband_path, mapping[b]) for b in required}
        reference_path = multiband_path
    else:
        if not single_band_paths:
            raise ValueError("Select the required single-band raster files.")
        missing = [b for b in required if not single_band_paths.get(b) or not os.path.isfile(single_band_paths[b])]
        if missing:
            raise ValueError("Missing raster files for: {}".format(", ".join(missing)))
        sources = {b: (single_band_paths[b], 1) for b in required}
        reference_path = single_band_paths.get("RED") or single_band_paths[required[0]]

    resolution = float(target_resolution or (20 if sensor == "Sentinel-2 L2A" else 30))
    if resolution <= 0:
        raise ValueError("Output resolution must be positive.")
    grid = _target_grid(reference_path, resolution)
    warnings = []
    if grid["reprojected"]:
        warnings.append("Input is in a geographic CRS (degrees); output was reprojected ({}) so that the {} m resolution is in metres.".format(grid["reprojected"], resolution))

    tempdir = tempfile.mkdtemp(prefix="geomine_spectral_")
    readers, writers, outputs = {}, {}, {}
    try:
        aligned_paths = {}
        for b in required:
            src_path, band_no = sources[b]
            aligned = os.path.join(tempdir, b.lower() + ".tif")
            _prepare_aligned_band(src_path, band_no, aligned, grid)
            aligned_paths[b] = aligned

        # ---- Diagnostics over the WHOLE aligned grid; fail early and clearly.
        diagnostics = {b: _band_diagnostics(p, grid) for b, p in aligned_paths.items()}
        empty = [b for b, d in diagnostics.items() if d["valid_pixels"] == 0]
        if empty:
            raise ValueError(
                "Band(s) {} have no valid pixels after alignment. Source size {} px, source extent {}, "
                "output grid {} x {} px at {} m (extent {}). Check band mapping, CRS/extent and NoData. "
                "Details: {}".format(
                    ", ".join(empty), grid["source_size"],
                    tuple(round(v, 6) for v in grid["source_extent"]),
                    grid["width"], grid["height"], resolution,
                    tuple(round(v, 1) for v in (grid["xmin"], grid["ymin"], grid["xmax"], grid["ymax"])),
                    diagnostics))
        if grid["width"] < 2 or grid["height"] < 2:
            warnings.append("Output grid is only {} x {} pixels; the resolution is probably too coarse.".format(grid["width"], grid["height"]))
        if scaling_mode == "Automatic by sensor" and (sensor == "Sentinel-2 L2A" or sensor.startswith("Landsat")):
            vmaxes = [d["max"] for d in diagnostics.values() if d["max"] is not None]
            if vmaxes and max(vmaxes) <= 1.5 and sensor == "Sentinel-2 L2A":
                warnings.append("Band values are already between 0 and ~1 but Sentinel-2 /10000 scaling was applied. If this mosaic is already reflectance, choose 'Already reflectance (0-1)'.")

        # ---- Open readers / writers.
        for b, p in aligned_paths.items():
            readers[b] = gdal.Open(p, gdal.GA_ReadOnly)
        tag = "sentinel2" if sensor == "Sentinel-2 L2A" else ("landsat89" if sensor.startswith("Landsat") else "uav_aerial")
        for name in selected_indices:
            out_path = os.path.join(output_dir, "{}_{}.tif".format(name.lower(), tag))
            out = gdal.GetDriverByName("GTiff").Create(
                out_path, grid["width"], grid["height"], 1, gdal.GDT_Float32,
                options=["TILED=YES", "COMPRESS=LZW", "BIGTIFF=IF_SAFER"])
            out.SetGeoTransform(grid["gt"]); out.SetProjection(grid["wkt"])
            out.SetMetadata({"GEOMINE_INDEX": name, "SENSOR": sensor, "FORMULA": INDEX_CATALOG[name]["formula"],
                             "SCALING_MODE": scaling_mode, "OUTPUT_RESOLUTION_M": str(resolution),
                             "NOTE": "Cloud/shadow masking and product-specific scale verification are required before interpretation."})
            ob = out.GetRasterBand(1); ob.SetNoDataValue(NODATA); ob.SetDescription(name)
            writers[name] = (out, ob, out_path)

        valid_counts = {n: 0 for n in selected_indices}
        total_chunks = (grid["height"] + CHUNK_ROWS - 1) // CHUNK_ROWS
        for ci, y in enumerate(range(0, grid["height"], CHUNK_ROWS), 1):
            h = min(CHUNK_ROWS, grid["height"] - y)
            arrays, masks, zero_masks = {}, [], []
            for b, ds in readers.items():
                band = ds.GetRasterBand(1)
                raw = band.ReadAsArray(0, y, grid["width"], h).astype(np.float32)
                masks.append(_valid_mask(raw, band.GetNoDataValue()))
                zero_masks.append(raw == 0)
                arrays[b] = _reflectance(raw, sensor, scaling_mode, custom_scale_factor)
                band = None
            valid = np.logical_and.reduce(masks)
            # Mosaics often encode "outside footprint" as 0 without NoData:
            # mask only pixels where EVERY required band is exactly zero.
            valid &= ~np.logical_and.reduce(zero_masks)
            for name in selected_indices:
                result, ok = _compute_index(name, arrays, valid, savi_l, ndvi_soil, ndvi_vegetation)
                result = result.astype(np.float32, copy=False)
                good = ok & np.isfinite(result)
                result[~good] = NODATA
                valid_counts[name] += int(np.count_nonzero(good))
                writers[name][1].WriteArray(result, 0, y)
            if progress_callback:
                progress_callback(int(ci * 100 / total_chunks))

        skipped = []
        for name, (out, ob, out_path) in writers.items():
            ob.FlushCache()
            if valid_counts[name] == 0:
                skipped.append(name)
                continue
            stats = ob.ComputeStatistics(False)
            if stats and len(stats) >= 4:
                ob.SetStatistics(float(stats[0]), float(stats[1]), float(stats[2]), float(stats[3]))
            out.FlushCache()
            outputs[name] = out_path
        # release output handles before deleting skipped files
        ob = None; out = None
        writers_paths = {n: w[2] for n, w in writers.items()}
        writers.clear()
        for name in skipped:
            try:
                os.remove(writers_paths[name])
            except OSError:
                pass
            warnings.append("{} produced no valid pixels and was not written.".format(name))
        if not outputs:
            raise ValueError("No index produced valid pixels. Details: {}".format(diagnostics))
    finally:
        # Drop every GDAL handle (including band objects) before deleting temp files.
        writers.clear(); readers.clear()
        shutil.rmtree(tempdir, ignore_errors=True)
    return {"outputs": outputs, "grid": grid, "required_bands": required, "sensor": sensor,
            "valid_pixel_counts": valid_counts, "aligned_band_diagnostics": diagnostics,
            "warnings": warnings}
