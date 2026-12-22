# -*- coding: utf-8 -*-
"""Change maps between baseline and monitoring index rasters."""
from qgis.core import (
    QgsProcessingException, QgsProcessingParameterBand, QgsProcessingParameterNumber,
    QgsProcessingParameterRasterDestination, QgsProcessingParameterRasterLayer)

from ..modules.raster_tools import change_detection as cd
from ..modules.raster_tools.raster_io import index_name_of
from .common import (NUM_DBL, PERCENT_INDICES, DeltaStyler, GeoMineAlgorithm, PalettedStyler, raster_path,
                     schedule_style)

TRANSITION_COLORS = {cd.T_LOW_LOW: "#b2182b", cd.T_GAIN: "#66bd63", cd.T_LOSS: "#f46d43", cd.T_VEG_VEG: "#1a9850"}
TREND_COLORS = {cd.TR_DECLINE: "#d73027", cd.TR_STABLE: "#ffffbf", cd.TR_IMPROVE: "#1a9850"}


class ChangeMapsAlgorithm(GeoMineAlgorithm):
    GROUP_ID, GROUP_NAME = "monitor", "2 - Monitor change"

    def name(self):
        return "change_maps"

    def displayName(self):
        return self.tr("Change maps (delta, cover transition, trend)")

    def shortHelpString(self):
        return self.tr(
            "Shows WHERE vegetation recovered or declined inside and outside reclamation blocks.\n\n"
            "Outputs (all optional): delta raster (monitoring - baseline), cover transition raster "
            "(persistently low / gained cover / lost cover / persistently vegetated, using the pixel "
            "threshold) and trend raster (declining / stable / improving, using the minimum change).\n\n"
            "Use the same index and comparable season/sensor for both dates. For FVC (percent) enter "
            "thresholds in percent, for example 5 and 30.")

    def initAlgorithm(self, config=None):
        self.addParameter(QgsProcessingParameterRasterLayer("BASELINE", self.tr("Baseline index raster")))
        self.addParameter(QgsProcessingParameterBand("BASELINE_BAND", self.tr("Baseline band"), defaultValue=1,
                                                     parentLayerParameterName="BASELINE"))
        self.addParameter(QgsProcessingParameterRasterLayer("MONITORING", self.tr("Monitoring index raster")))
        self.addParameter(QgsProcessingParameterBand("MONITORING_BAND", self.tr("Monitoring band"), defaultValue=1,
                                                     parentLayerParameterName="MONITORING"))
        self.addParameter(QgsProcessingParameterNumber(
            "MIN_CHANGE", self.tr("Minimum change for improving / declining"), type=NUM_DBL, defaultValue=0.05,
            minValue=0.0))
        self.addParameter(QgsProcessingParameterNumber(
            "PIXEL_THRESHOLD", self.tr("Pixel threshold for vegetated cover"), type=NUM_DBL, defaultValue=0.30))
        self.addParameter(QgsProcessingParameterRasterDestination(
            "OUT_DELTA", self.tr("Delta raster"), optional=True, createByDefault=True))
        self.addParameter(QgsProcessingParameterRasterDestination(
            "OUT_TRANSITION", self.tr("Cover transition raster"), optional=True, createByDefault=True))
        self.addParameter(QgsProcessingParameterRasterDestination(
            "OUT_TREND", self.tr("Trend raster"), optional=True, createByDefault=False))

    def processAlgorithm(self, parameters, context, feedback):
        base = self.parameterAsRasterLayer(parameters, "BASELINE", context)
        curr = self.parameterAsRasterLayer(parameters, "MONITORING", context)
        bp, cp = raster_path(base, "Baseline raster"), raster_path(curr, "Monitoring raster")
        bi, ci = index_name_of(bp), index_name_of(cp)
        if bi and ci and bi != ci:
            raise QgsProcessingException(
                self.tr("Baseline and monitoring use different indices ({} vs {}).").format(bi, ci))
        outs = {}
        for key in ("OUT_DELTA", "OUT_TRANSITION", "OUT_TREND"):
            if parameters.get(key) not in (None, ""):
                outs[key] = self.parameterAsOutputLayer(parameters, key, context)
        if not outs:
            raise QgsProcessingException(self.tr("Choose at least one output raster."))
        min_change = self.parameterAsDouble(parameters, "MIN_CHANGE", context)
        thr = self.parameterAsDouble(parameters, "PIXEL_THRESHOLD", context)
        try:
            res = cd.change_maps(bp, cp, outs.get("OUT_DELTA"), outs.get("OUT_TRANSITION"), outs.get("OUT_TREND"),
                                 min_change, thr, self.parameterAsInt(parameters, "BASELINE_BAND", context),
                                 self.parameterAsInt(parameters, "MONITORING_BAND", context),
                                 feedback.setProgress, feedback.isCanceled)
        except RuntimeError as exc:
            if feedback.isCanceled():
                return {}
            raise QgsProcessingException(str(exc))
        except ValueError as exc:
            raise QgsProcessingException(str(exc))
        if not res["valid_pixels"]:
            feedback.pushWarning(self.tr("No pixel is valid in both rasters. Check extent, CRS and NoData."))
        else:
            feedback.pushInfo(self.tr("Mean change: {:.4f} over {} valid pixels").format(
                res["mean_delta"], res["valid_pixels"]))
        for k, label in cd.TRANSITION_LABELS.items():
            ha = res["transition_ha"][k]
            feedback.pushInfo("  {}: {} px{}".format(label, res["transition_pixels"][k],
                                                     "" if ha is None else " ({:.2f} ha)".format(ha)))
        name = bi or ci
        vmax = 50.0 if name in PERCENT_INDICES else 0.5
        if "OUT_DELTA" in outs:
            schedule_style(context, outs["OUT_DELTA"], DeltaStyler(vmax), self.tr("Change (delta)"))
        if "OUT_TRANSITION" in outs:
            classes = {k: (v, TRANSITION_COLORS[k]) for k, v in cd.TRANSITION_LABELS.items()}
            schedule_style(context, outs["OUT_TRANSITION"], PalettedStyler(classes), self.tr("Cover transition"))
        if "OUT_TREND" in outs:
            classes = {k: (v, TREND_COLORS[k]) for k, v in cd.TREND_LABELS.items()}
            schedule_style(context, outs["OUT_TREND"], PalettedStyler(classes), self.tr("Trend"))
        return dict(outs)
