# -*- coding: utf-8 -*-
"""Shared helpers for GeoMine Processing algorithms (QGIS 3.40 / 4 compatible)."""
import os

from qgis.PyQt.QtCore import QCoreApplication
from qgis.PyQt.QtGui import QColor
from qgis.core import (
    Qgis, QgsCategorizedSymbolRenderer, QgsPalettedRasterRenderer, QgsProcessing,
    QgsProcessingAlgorithm, QgsProcessingException, QgsProcessingLayerPostProcessorInterface,
    QgsProcessingParameterDefinition, QgsProcessingParameterField, QgsProcessingParameterFile,
    QgsProcessingParameterNumber, QgsRasterLayer, QgsRendererCategory, QgsSymbol, QgsUnitTypes,
    QgsVectorLayer, QgsWkbTypes,
)

from ..modules.raster_tools.raster_io import index_name_of
from ..modules.reclamation import classification as clf
from ..modules.spectral_analysis.symbology import (
    INDEX_STYLES, apply_diverging_symbology, apply_index_symbology)


def _first(*getters):
    """Return the first enum value that exists (handles old/new QGIS enum names)."""
    for getter in getters:
        try:
            return getter()
        except AttributeError:
            continue
    raise AttributeError("No matching QGIS enum found")


NUM_INT = _first(lambda: Qgis.ProcessingNumberParameterType.Integer,
                 lambda: QgsProcessingParameterNumber.Integer)
NUM_DBL = _first(lambda: Qgis.ProcessingNumberParameterType.Double,
                 lambda: QgsProcessingParameterNumber.Double)
SRC_POLYGON = _first(lambda: Qgis.ProcessingSourceType.VectorPolygon, lambda: QgsProcessing.TypeVectorPolygon)
SRC_ANY_VECTOR = _first(lambda: Qgis.ProcessingSourceType.Vector, lambda: QgsProcessing.TypeVector)
FIELD_ANY = _first(lambda: Qgis.ProcessingFieldParameterDataType.Any, lambda: QgsProcessingParameterField.Any)
FIELD_NUMERIC = _first(lambda: Qgis.ProcessingFieldParameterDataType.Numeric,
                       lambda: QgsProcessingParameterField.Numeric)
FILE_BEHAVIOR_FILE = _first(lambda: Qgis.ProcessingFileParameterBehavior.File,
                            lambda: QgsProcessingParameterFile.File)
FLAG_ADVANCED = _first(lambda: Qgis.ProcessingParameterFlag.Advanced,
                       lambda: QgsProcessingParameterDefinition.FlagAdvanced)
WKB_MULTIPOLYGON = _first(lambda: Qgis.WkbType.MultiPolygon, lambda: QgsWkbTypes.MultiPolygon)
HECTARES = _first(lambda: Qgis.AreaUnit.Hectares, lambda: QgsUnitTypes.AreaHectares)

INDEX_CHOICES = ["Auto-detect", "NDVI", "EVI", "SAVI", "NDMI", "BSI", "NDRE", "NBR", "FVC",
                 "VARI", "GLI", "ExG", "TGI", "Other (no style)"]
PERCENT_INDICES = {"FVC"}

_KEEP_ALIVE = []   # post-processors must outlive processAlgorithm()


def keep(obj):
    _KEEP_ALIVE.append(obj)
    del _KEEP_ALIVE[:-50]
    return obj


class GeoMineAlgorithm(QgsProcessingAlgorithm):
    """Base class: translation, grouping and instance creation."""
    GROUP_ID = "tools"
    GROUP_NAME = "Tools"

    def tr(self, text):
        return QCoreApplication.translate("GeoMine", text)

    def createInstance(self):
        return self.__class__()

    def group(self):
        return self.tr(self.GROUP_NAME)

    def groupId(self):
        return self.GROUP_ID

    def add_advanced(self, param):
        param.setFlags(param.flags() | FLAG_ADVANCED)
        self.addParameter(param)


# ------------------------------------------------------------------ raster helpers
def raster_path(layer, label="Raster"):
    """File path of a file-based raster layer or raise QgsProcessingException."""
    if layer is None:
        raise QgsProcessingException("{} layer is missing.".format(label))
    path = layer.source().split("|")[0]
    if not os.path.isfile(path):
        raise QgsProcessingException(
            "{} must be a file on disk (GeoTIFF etc.); export the layer to a file first.".format(label))
    return path


def resolve_index(choice, layer=None, path=None):
    """Index name from the enum choice, else from layer property / file metadata, else ''."""
    if 0 < choice < len(INDEX_CHOICES) - 1:
        return INDEX_CHOICES[choice]
    if choice == len(INDEX_CHOICES) - 1:
        return ""
    name = ""
    if layer is not None:
        name = layer.customProperty("geomine/index", "") or ""
    if not name and path:
        name = index_name_of(path)
    return name


# --------------------------------------------------------------- post-processors
class IndexRasterStyler(QgsProcessingLayerPostProcessorInterface):
    """Apply the index pseudocolour style and remember the index on the layer."""

    def __init__(self, index_name):
        super().__init__()
        self.index_name = index_name

    def postProcessLayer(self, layer, context, feedback):
        if isinstance(layer, QgsRasterLayer) and self.index_name in INDEX_STYLES:
            apply_index_symbology(layer, self.index_name)
        if isinstance(layer, QgsRasterLayer) and self.index_name:
            layer.setCustomProperty("geomine/index", self.index_name)
        return True


class DeltaStyler(QgsProcessingLayerPostProcessorInterface):
    def __init__(self, vmax, index_name=""):
        super().__init__()
        self.vmax, self.index_name = vmax, index_name

    def postProcessLayer(self, layer, context, feedback):
        if isinstance(layer, QgsRasterLayer):
            apply_diverging_symbology(layer, self.vmax)
        return True


class PalettedStyler(QgsProcessingLayerPostProcessorInterface):
    """Categorised raster style: {value: (label, '#rrggbb')}."""

    def __init__(self, classes):
        super().__init__()
        self.classes = classes

    def postProcessLayer(self, layer, context, feedback):
        if isinstance(layer, QgsRasterLayer):
            items = [QgsPalettedRasterRenderer.Class(v, QColor(c), lab) for v, (lab, c) in self.classes.items()]
            layer.setRenderer(QgsPalettedRasterRenderer(layer.dataProvider(), 1, items))
            layer.triggerRepaint()
        return True


class CategorizedStyler(QgsProcessingLayerPostProcessorInterface):
    """Categorised polygon style on a text field: [(value, '#rrggbb')]."""

    def __init__(self, field, categories):
        super().__init__()
        self.field, self.categories = field, categories

    def postProcessLayer(self, layer, context, feedback):
        if isinstance(layer, QgsVectorLayer):
            cats = []
            for value, color in self.categories:
                symbol = QgsSymbol.defaultSymbol(layer.geometryType())
                symbol.setColor(QColor(color))
                symbol.setOpacity(0.85)
                cats.append(QgsRendererCategory(value, symbol, value))
            layer.setRenderer(QgsCategorizedSymbolRenderer(self.field, cats))
            layer.triggerRepaint()
        return True


FIELD_STRING = _first(lambda: Qgis.ProcessingFieldParameterDataType.String,
                      lambda: QgsProcessingParameterField.String)


def norm_key(value):
    """Normalise block identifiers so 1, 1.0 and '1' match."""
    if value is None or str(value) == "NULL":
        return None
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    text = str(value).strip()
    return text or None


def status_styler():
    return keep(CategorizedStyler("gm_status", [(s, clf.STATUS_COLORS[s]) for s in clf.STATUS_ORDER]))


def schedule_style(context, layer_id, styler, name=None):
    """Attach a post-processor (and optional display name) when the layer will be loaded."""
    if context.willLoadLayerOnCompletion(layer_id):
        details = context.layerToLoadOnCompletionDetails(layer_id)
        if name:
            details.name = name
        details.setPostProcessor(keep(styler))
