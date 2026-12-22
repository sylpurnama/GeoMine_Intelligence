# -*- coding: utf-8 -*-
"""Apply a cloud/shadow/snow quality mask to an index raster."""
from qgis.core import (
    QgsProcessingException, QgsProcessingParameterBand, QgsProcessingParameterBoolean,
    QgsProcessingParameterEnum, QgsProcessingParameterNumber, QgsProcessingParameterRasterDestination,
    QgsProcessingParameterRasterLayer, QgsProcessingParameterString)

from ..modules.raster_tools import quality_mask as qm
from .common import (INDEX_CHOICES, NUM_INT, GeoMineAlgorithm, IndexRasterStyler, raster_path,
                     resolve_index, schedule_style)

TYPES = [qm.SENSOR_S2_SCL, qm.SENSOR_LANDSAT_QA, qm.MASK_NONZERO, qm.MASK_ZERO]


class QualityMaskAlgorithm(GeoMineAlgorithm):
    GROUP_ID, GROUP_NAME = "prepare", "1 - Prepare imagery"

    def name(self):
        return "quality_mask"

    def displayName(self):
        return self.tr("Apply cloud / quality mask to index raster")

    def shortHelpString(self):
        return self.tr(
            "Sets pixels flagged as cloud, shadow, cirrus, snow or defective to NoData so that they do not "
            "bias reclamation statistics.\n\n"
            "Quality layer types: Sentinel-2 L2A SCL (classes 0,1,3,8,9,10,11 masked), Landsat Collection 2 "
            "QA_PIXEL (bits 0-5 masked) or a binary mask raster. The quality layer is resampled "
            "(nearest neighbour) to the index grid. Optionally grow the mask by a few pixels to catch cloud "
            "edges and mask water.\n\n"
            "Always inspect the result: automatic masks miss thin haze and can flag bright bare ground.")

    def initAlgorithm(self, config=None):
        self.addParameter(QgsProcessingParameterRasterLayer("INPUT", self.tr("Index raster (e.g. NDVI)")))
        self.addParameter(QgsProcessingParameterBand("BAND", self.tr("Index band"), defaultValue=1,
                                                     parentLayerParameterName="INPUT"))
        self.addParameter(QgsProcessingParameterRasterLayer("QUALITY", self.tr("Quality layer (SCL / QA_PIXEL / mask)")))
        self.addParameter(QgsProcessingParameterBand("QUALITY_BAND", self.tr("Quality band"), defaultValue=1,
                                                     parentLayerParameterName="QUALITY"))
        self.addParameter(QgsProcessingParameterEnum(
            "TYPE", self.tr("Quality layer type"), defaultValue=0,
            options=[self.tr("Sentinel-2 L2A SCL"), self.tr("Landsat C2 QA_PIXEL"),
                     self.tr("Binary mask (non-zero = masked)"), self.tr("Binary mask (zero = masked)")]))
        self.addParameter(QgsProcessingParameterNumber(
            "DILATE", self.tr("Grow mask by (pixels)"), type=NUM_INT, defaultValue=1, minValue=0,
            maxValue=qm.MAX_DILATION))
        self.addParameter(QgsProcessingParameterBoolean("MASK_WATER", self.tr("Also mask water"), defaultValue=False))
        self.add_advanced(QgsProcessingParameterString(
            "EXTRA", self.tr("Additional class values to mask (comma separated)"), optional=True))
        self.add_advanced(QgsProcessingParameterEnum(
            "INDEX", self.tr("Index (for display style)"), options=INDEX_CHOICES, defaultValue=0))
        self.addParameter(QgsProcessingParameterRasterDestination("OUTPUT", self.tr("Masked index raster")))

    def processAlgorithm(self, parameters, context, feedback):
        layer = self.parameterAsRasterLayer(parameters, "INPUT", context)
        quality = self.parameterAsRasterLayer(parameters, "QUALITY", context)
        index_path, qa_path = raster_path(layer, "Index raster"), raster_path(quality, "Quality layer")
        out = self.parameterAsOutputLayer(parameters, "OUTPUT", context)
        sensor = TYPES[self.parameterAsEnum(parameters, "TYPE", context)]
        try:
            extra = qm.parse_classes(self.parameterAsString(parameters, "EXTRA", context))
            res = qm.apply_quality_mask(
                index_path, qa_path, out, sensor,
                mask_water=self.parameterAsBool(parameters, "MASK_WATER", context), extra_classes=extra,
                dilate_px=self.parameterAsInt(parameters, "DILATE", context),
                index_band=self.parameterAsInt(parameters, "BAND", context),
                qa_band=self.parameterAsInt(parameters, "QUALITY_BAND", context),
                progress=feedback.setProgress, is_cancelled=feedback.isCanceled)
        except RuntimeError as exc:
            if feedback.isCanceled():
                return {}
            raise QgsProcessingException(str(exc))
        except ValueError as exc:
            raise QgsProcessingException(str(exc))
        feedback.pushInfo(self.tr("Valid pixels before: {} | after: {} | masked: {:.1f}%").format(
            res["valid_before"], res["valid_after"], res["masked_pct"]))
        if res["masked_pct"] > 50:
            feedback.pushWarning(self.tr("More than half of the valid pixels were masked; check the quality layer."))
        name = resolve_index(self.parameterAsEnum(parameters, "INDEX", context), layer, index_path)
        schedule_style(context, out, IndexRasterStyler(name), self.tr("Masked {}").format(name or "index"))
        return {"OUTPUT": out}
