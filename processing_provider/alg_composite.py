# -*- coding: utf-8 -*-
"""Temporal composite of several index rasters."""
from qgis.core import (
    QgsProcessingException, QgsProcessingParameterBand, QgsProcessingParameterEnum,
    QgsProcessingParameterMultipleLayers, QgsProcessingParameterNumber,
    QgsProcessingParameterRasterDestination)

from ..modules.raster_tools.composite import METHODS, temporal_composite
from .common import (INDEX_CHOICES, NUM_INT, GeoMineAlgorithm, IndexRasterStyler, raster_path,
                     resolve_index, schedule_style)

try:
    from qgis.core import Qgis
    LAYER_RASTER = Qgis.ProcessingSourceType.Raster
except AttributeError:   # QGIS < 3.36
    from qgis.core import QgsProcessing
    LAYER_RASTER = QgsProcessing.TypeRaster


class CompositeAlgorithm(GeoMineAlgorithm):
    GROUP_ID, GROUP_NAME = "prepare", "1 - Prepare imagery"

    def name(self):
        return "temporal_composite"

    def displayName(self):
        return self.tr("Temporal composite of index rasters")

    def shortHelpString(self):
        return self.tr(
            "Combines several observations (for example masked NDVI scenes from the same season) into one "
            "raster using the median, mean or maximum of the valid values. Compositing reduces cloud gaps and "
            "makes baseline and monitoring periods comparable.\n\n"
            "The first raster defines the output grid; others are resampled to it. Output band 1 is the "
            "composite, band 2 the number of valid observations per pixel (use it to judge reliability). "
            "'Minimum observations' sets pixels with too few valid scenes to NoData.")

    def initAlgorithm(self, config=None):
        self.addParameter(QgsProcessingParameterMultipleLayers(
            "INPUTS", self.tr("Index rasters (same index, same season)"), layerType=LAYER_RASTER))
        self.addParameter(QgsProcessingParameterBand("BAND", self.tr("Band to use (all inputs)"), defaultValue=1))
        self.addParameter(QgsProcessingParameterEnum(
            "METHOD", self.tr("Method"), options=[self.tr("Median"), self.tr("Mean"), self.tr("Maximum")],
            defaultValue=0))
        self.addParameter(QgsProcessingParameterNumber(
            "MIN_OBS", self.tr("Minimum valid observations per pixel"), type=NUM_INT, defaultValue=1, minValue=1))
        self.add_advanced(QgsProcessingParameterEnum(
            "INDEX", self.tr("Index (for display style)"), options=INDEX_CHOICES, defaultValue=0))
        self.addParameter(QgsProcessingParameterRasterDestination("OUTPUT", self.tr("Composite raster")))

    def processAlgorithm(self, parameters, context, feedback):
        layers = self.parameterAsLayerList(parameters, "INPUTS", context)
        paths = [raster_path(lyr, "Input raster") for lyr in layers]
        if len(paths) < 2:
            raise QgsProcessingException(self.tr("Select at least two rasters."))
        out = self.parameterAsOutputLayer(parameters, "OUTPUT", context)
        method = METHODS[self.parameterAsEnum(parameters, "METHOD", context)]
        try:
            temporal_composite(paths, out, method, self.parameterAsInt(parameters, "MIN_OBS", context),
                               self.parameterAsInt(parameters, "BAND", context),
                               feedback.setProgress, feedback.isCanceled)
        except RuntimeError as exc:
            if feedback.isCanceled():
                return {}
            raise QgsProcessingException(str(exc))
        except ValueError as exc:
            raise QgsProcessingException(str(exc))
        feedback.pushInfo(self.tr("Composite of {} rasters ({}). Band 2 holds the valid-observation count.").format(
            len(paths), method))
        name = resolve_index(self.parameterAsEnum(parameters, "INDEX", context), layers[0], paths[0])
        schedule_style(context, out, IndexRasterStyler(name), self.tr("Composite {}").format(name or "index"))
        return {"OUTPUT": out}
