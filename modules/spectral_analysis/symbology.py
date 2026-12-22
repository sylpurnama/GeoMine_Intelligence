# -*- coding: utf-8 -*-
"""Index-specific pseudocolor styles for GeoMine Intelligence."""
from qgis.PyQt.QtGui import QColor
from qgis.core import (
    Qgis,
    QgsColorRampShader,
    QgsRasterShader,
    QgsSingleBandPseudoColorRenderer,
)

# Fixed, interpretable display ranges for common vegetation and disturbance indices.
# These are visualization ranges, not thresholds for scientific classification.
INDEX_STYLES = {
    "NDVI": {
        "minimum": -1.0, "maximum": 1.0,
        "stops": [
            (-1.0, "#a50026", "Very low / water"),
            (-0.2, "#f46d43", "Low"),
            (0.0, "#fee08b", "Near zero"),
            (0.3, "#a6d96a", "Moderate"),
            (0.6, "#1a9850", "High"),
            (1.0, "#006837", "Very high"),
        ],
    },
    "EVI": {
        "minimum": -1.0, "maximum": 1.0,
        "stops": [
            (-1.0, "#a50026", "Very low"),
            (-0.2, "#f46d43", "Low"),
            (0.0, "#fee08b", "Near zero"),
            (0.3, "#a6d96a", "Moderate"),
            (0.6, "#1a9850", "High"),
            (1.0, "#006837", "Very high"),
        ],
    },
    "SAVI": {
        "minimum": -1.0, "maximum": 1.0,
        "stops": [
            (-1.0, "#a50026", "Very low"),
            (-0.2, "#f46d43", "Low"),
            (0.0, "#fee08b", "Near zero"),
            (0.3, "#a6d96a", "Moderate"),
            (0.6, "#1a9850", "High"),
            (1.0, "#006837", "Very high"),
        ],
    },
    "NDMI": {
        "minimum": -1.0, "maximum": 1.0,
        "stops": [
            (-1.0, "#8c510a", "Very dry"),
            (-0.4, "#d8b365", "Dry"),
            (0.0, "#f6e8c3", "Neutral"),
            (0.3, "#80cdc1", "Moist"),
            (0.6, "#35978f", "Wet"),
            (1.0, "#01665e", "Very wet"),
        ],
    },
    "BSI": {
        "minimum": -1.0, "maximum": 1.0,
        "stops": [
            (-1.0, "#1a9850", "Low bare-soil signal"),
            (-0.3, "#91cf60", "Low"),
            (0.0, "#ffffbf", "Neutral"),
            (0.3, "#fc8d59", "Elevated"),
            (1.0, "#d73027", "High bare-soil signal"),
        ],
    },
    "NDRE": {
        "minimum": -1.0, "maximum": 1.0,
        "stops": [
            (-1.0, "#a50026", "Very low"),
            (-0.2, "#f46d43", "Low"),
            (0.0, "#fee08b", "Near zero"),
            (0.3, "#a6d96a", "Moderate"),
            (0.6, "#1a9850", "High"),
            (1.0, "#006837", "Very high"),
        ],
    },
    "NBR": {
        "minimum": -1.0, "maximum": 1.0,
        "stops": [
            (-1.0, "#67001f", "Strong negative / possible burn signal"),
            (-0.2, "#b2182b", "Low"),
            (0.0, "#ef8a62", "Near zero"),
            (0.3, "#fddbc7", "Moderate"),
            (0.6, "#a6dba0", "High"),
            (1.0, "#1b7837", "Very high"),
        ],
    },
    "FVC": {
        "minimum": 0.0, "maximum": 100.0,
        "stops": [
            (0.0, "#a50026", "0% - No vegetation cover"),
            (20.0, "#f46d43", "20% - Very sparse"),
            (40.0, "#fee08b", "40% - Sparse"),
            (60.0, "#a6d96a", "60% - Moderate"),
            (80.0, "#1a9850", "80% - Dense"),
            (100.0, "#006837", "100% - Very dense"),
        ],
    },
    "VARI": {
        "minimum": -1.0, "maximum": 1.0,
        "stops": [
            (-1.0, "#a50026", "Low greenness"),
            (-0.2, "#f46d43", "Low"),
            (0.0, "#fee08b", "Near zero"),
            (0.2, "#a6d96a", "Moderate"),
            (0.5, "#1a9850", "High"),
            (1.0, "#006837", "Very high"),
        ],
    },
    "GLI": {
        "minimum": -1.0, "maximum": 1.0,
        "stops": [
            (-1.0, "#a50026", "Low greenness"),
            (-0.2, "#f46d43", "Low"),
            (0.0, "#fee08b", "Near zero"),
            (0.2, "#a6d96a", "Moderate"),
            (0.5, "#1a9850", "High"),
            (1.0, "#006837", "Very high"),
        ],
    },
    "ExG": {
        "minimum": -1.0, "maximum": 1.0,
        "stops": [
            (-1.0, "#a50026", "Low excess green"),
            (-0.2, "#f46d43", "Low"),
            (0.0, "#fee08b", "Near zero"),
            (0.2, "#a6d96a", "Moderate"),
            (0.5, "#1a9850", "High"),
            (1.0, "#006837", "Very high"),
        ],
    },
    "TGI": {
        "minimum": -1.0, "maximum": 1.0,
        "stops": [
            (-1.0, "#a50026", "Low greenness"),
            (-0.2, "#f46d43", "Low"),
            (0.0, "#fee08b", "Near zero"),
            (0.2, "#a6d96a", "Moderate"),
            (0.5, "#1a9850", "High"),
            (1.0, "#006837", "Very high"),
        ],
    },
}


def _interpolated():
    """Linear colour-ramp interpolation enum across QGIS 3.34 .. 4.x."""
    try:
        return Qgis.ShaderInterpolationMethod.Linear
    except AttributeError:
        return QgsColorRampShader.Interpolated


def _apply_ramp(layer, minimum, maximum, stops):
    shader = QgsColorRampShader()
    shader.setColorRampType(_interpolated())
    shader.setMinimumValue(float(minimum))
    shader.setMaximumValue(float(maximum))
    shader.setColorRampItemList([
        QgsColorRampShader.ColorRampItem(float(v), QColor(c), str(lab)) for v, c, lab in stops])
    raster_shader = QgsRasterShader()
    raster_shader.setRasterShaderFunction(shader)
    renderer = QgsSingleBandPseudoColorRenderer(layer.dataProvider(), 1, raster_shader)
    renderer.setClassificationMin(float(minimum))
    renderer.setClassificationMax(float(maximum))
    layer.setRenderer(renderer)
    layer.triggerRepaint()


def apply_diverging_symbology(layer, vmax):
    """Red (loss) - white (no change) - green (gain) ramp for change rasters."""
    if not layer or not layer.isValid() or vmax <= 0:
        return False
    stops = [(-vmax, "#b2182b", "Strong decrease"), (-vmax / 2, "#ef8a62", "Decrease"),
             (0.0, "#f7f7f7", "No change"), (vmax / 2, "#91cf60", "Increase"),
             (vmax, "#1a9850", "Strong increase")]
    _apply_ramp(layer, -vmax, vmax, stops)
    return True


def apply_index_symbology(layer, index_name):
    """Apply a continuous pseudocolor renderer; return True when style is applied."""
    style = INDEX_STYLES.get(index_name)
    if not style or not layer or not layer.isValid():
        return False

    _apply_ramp(layer, style["minimum"], style["maximum"], style["stops"])
    return True


def get_index_display_range(index_name):
    """Return the recommended visualization range for an index."""
    style = INDEX_STYLES.get(index_name)
    if not style:
        return None
    return float(style["minimum"]), float(style["maximum"])
