# -*- coding: utf-8 -*-
"""Band-name -> semantic-band detection (no QGIS dependency, unit-testable)."""
import re

# Token -> semantic band. Sentinel-2 names are bare "B<n>", Landsat uses "SR_B<n>".
S2_ALIASES = {"B2": "BLUE", "B3": "GREEN", "B4": "RED", "B5": "RED_EDGE",
              "B8": "NIR", "B8A": "NIR_NARROW", "B11": "SWIR1", "B12": "SWIR2"}
LANDSAT_ALIASES = {"SR_B2": "BLUE", "SR_B3": "GREEN", "SR_B4": "RED",
                   "SR_B5": "NIR", "SR_B6": "SWIR1", "SR_B7": "SWIR2"}
# Secondary red-edge bands are used only when B5 (705 nm) is absent.
S2_RED_EDGE_FALLBACK = ("B6", "B7")

# Not preceded/followed by a letter or digit ("_" is allowed so "B4_median" works).
_TOKEN = re.compile(r"(?<![A-Z0-9])(SR_B[1-7]|B8A|B(?:1[0-2]|[1-9]))(?![A-Z0-9])")
_COLOURS = {"BLUE": r"BLUE", "GREEN": r"GREEN", "RED": r"RED(?!\s*[_ ]?EDGE)"}


def _band_text(ds_band):
    parts = [ds_band.GetDescription() or ""]
    try:
        parts.extend(str(v) for v in (ds_band.GetMetadata() or {}).values())
    except Exception:
        pass
    return " ".join(parts).upper()


def detect_band_mapping(source_path, band_count, extra_names=None):
    """Return {semantic_name: band_number} from GDAL band descriptions/metadata."""
    texts = {}
    try:
        from osgeo import gdal
        ds = gdal.Open(source_path, gdal.GA_ReadOnly)
        if ds is not None:
            for n in range(1, ds.RasterCount + 1):
                texts[n] = _band_text(ds.GetRasterBand(n))
            ds = None
    except Exception:
        texts = {}
    for n in range(1, band_count + 1):
        texts[n] = (texts.get(n, "") + " " + str((extra_names or {}).get(n, ""))).upper()

    mapping, fallback_edge = {}, None
    for n in range(1, band_count + 1):
        text = texts.get(n, "")
        for token in _TOKEN.findall(text):
            sem = LANDSAT_ALIASES.get(token) or S2_ALIASES.get(token)
            if sem and sem not in mapping:
                mapping[sem] = n
            elif token in S2_RED_EDGE_FALLBACK and fallback_edge is None:
                fallback_edge = n
    if "RED_EDGE" not in mapping and fallback_edge:
        mapping["RED_EDGE"] = fallback_edge
    # Plain colour names (UAV orthomosaics): only fill what tokens did not.
    for n in range(1, band_count + 1):
        text = texts.get(n, "")
        if "NIR" in text:
            continue
        for sem, pattern in _COLOURS.items():
            if sem not in mapping and re.search(r"(?<![A-Z])" + pattern + r"(?![A-Z])", text):
                mapping[sem] = n
    return mapping
