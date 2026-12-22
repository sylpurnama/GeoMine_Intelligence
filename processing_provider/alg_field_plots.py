# -*- coding: utf-8 -*-
"""Aggregate field sample plots (survival, density, health, species) to reclamation blocks."""
from qgis.core import (
    QgsCoordinateTransform, QgsFeature, QgsFeatureSink, QgsFields, QgsProcessingException,
    QgsProcessingParameterEnum, QgsProcessingParameterFeatureSink, QgsProcessingParameterFeatureSource,
    QgsProcessingParameterField, QgsProcessingParameterNumber, QgsSpatialIndex)

from ..core.qt_compat import make_field
from ..modules.reclamation import field_plots as fp
from .common import (FIELD_ANY, FIELD_NUMERIC, NUM_DBL, NUM_INT, SRC_ANY_VECTOR, SRC_POLYGON, GeoMineAlgorithm,
                     CategorizedStyler, norm_key, schedule_style)

CLASS_COLORS = [(fp.CLASS_GOOD, "#1a9850"), (fp.CLASS_MODERATE, "#fdae61"), (fp.CLASS_POOR, "#d73027"),
                (fp.CLASS_NONE, "#9e9e9e")]


class FieldPlotAssessmentAlgorithm(GeoMineAlgorithm):
    GROUP_ID, GROUP_NAME = "verify", "3 - Field verification and scoring"

    def name(self):
        return "field_plot_assessment"

    def displayName(self):
        return self.tr("Field plot assessment (survival, density, health)")

    def shortHelpString(self):
        return self.tr(
            "Aggregates field sample plots to reclamation blocks. Imagery cannot measure survival or stem "
            "density; sample plots can.\n\n"
            "Per block: number of plots, planted and living stems, survival % (sum of living / sum of "
            "planted), standard deviation between plots, living stems per hectare (needs plot area), healthy "
            "share of living plants, species richness, mean height and a Good/Moderate/Poor class from "
            "user-defined survival thresholds. Plots with impossible values (living > planted, negative) are "
            "ignored and flagged; blocks with few plots are flagged.\n\n"
            "Plots are linked to blocks by a block ID attribute or by location (point inside block). Input "
            "may be a point layer or a table without geometry (CSV). Run this on the output of 'Reclamation "
            "block analytics' to keep remote-sensing and field metrics in one layer.")

    def initAlgorithm(self, config=None):
        self.addParameter(QgsProcessingParameterFeatureSource("INPUT", self.tr("Reclamation blocks"), [SRC_POLYGON]))
        self.addParameter(QgsProcessingParameterField("BLOCK_ID", self.tr("Block ID field (for ID matching)"),
                                                      parentLayerParameterName="INPUT", type=FIELD_ANY, optional=True))
        self.addParameter(QgsProcessingParameterFeatureSource("PLOTS", self.tr("Field plots (points or table)"),
                                                              [SRC_ANY_VECTOR]))
        self.addParameter(QgsProcessingParameterEnum(
            "MATCH", self.tr("Link plots to blocks by"), defaultValue=0,
            options=[self.tr("Block ID attribute"), self.tr("Plot location (point inside block)")]))
        self.addParameter(QgsProcessingParameterField("PLOT_BLOCK", self.tr("Plot field holding the block ID"),
                                                      parentLayerParameterName="PLOTS", type=FIELD_ANY, optional=True))
        self.addParameter(QgsProcessingParameterField("PLANTED", self.tr("Planted stems per plot"),
                                                      parentLayerParameterName="PLOTS", type=FIELD_NUMERIC))
        self.addParameter(QgsProcessingParameterField("ALIVE", self.tr("Living stems per plot"),
                                                      parentLayerParameterName="PLOTS", type=FIELD_NUMERIC))
        self.addParameter(QgsProcessingParameterField("HEALTHY", self.tr("Healthy stems per plot (optional)"),
                                                      parentLayerParameterName="PLOTS", type=FIELD_NUMERIC, optional=True))
        self.addParameter(QgsProcessingParameterField("PLOT_AREA", self.tr("Plot area in m2 (optional, enables stems/ha)"),
                                                      parentLayerParameterName="PLOTS", type=FIELD_NUMERIC, optional=True))
        self.addParameter(QgsProcessingParameterField("SPECIES", self.tr("Species field (optional; separate several with ; or ,)"),
                                                      parentLayerParameterName="PLOTS", type=FIELD_ANY, optional=True))
        self.addParameter(QgsProcessingParameterField("HEIGHT", self.tr("Mean height field, m (optional)"),
                                                      parentLayerParameterName="PLOTS", type=FIELD_NUMERIC, optional=True))
        self.addParameter(QgsProcessingParameterNumber("GOOD_MIN", self.tr("Survival 'Good' from (%)"), type=NUM_DBL,
                                                       defaultValue=80.0, minValue=0.0, maxValue=100.0))
        self.addParameter(QgsProcessingParameterNumber("MODERATE_MIN", self.tr("Survival 'Moderate' from (%)"),
                                                       type=NUM_DBL, defaultValue=60.0, minValue=0.0, maxValue=100.0))
        self.add_advanced(QgsProcessingParameterNumber("MIN_PLOTS", self.tr("Minimum plots per block"), type=NUM_INT,
                                                       defaultValue=3, minValue=1))
        self.addParameter(QgsProcessingParameterFeatureSink("OUTPUT", self.tr("Blocks with field metrics"), type=SRC_POLYGON))

    def processAlgorithm(self, parameters, context, feedback):
        blocks = self.parameterAsSource(parameters, "INPUT", context)
        plots = self.parameterAsSource(parameters, "PLOTS", context)
        if blocks is None:
            raise QgsProcessingException(self.invalidSourceError(parameters, "INPUT"))
        if plots is None:
            raise QgsProcessingException(self.invalidSourceError(parameters, "PLOTS"))
        by_location = self.parameterAsEnum(parameters, "MATCH", context) == 1
        names = {k: self.parameterAsString(parameters, k, context)
                 for k in ("BLOCK_ID", "PLOT_BLOCK", "PLANTED", "ALIVE", "HEALTHY", "PLOT_AREA", "SPECIES", "HEIGHT")}
        good = self.parameterAsDouble(parameters, "GOOD_MIN", context)
        moderate = self.parameterAsDouble(parameters, "MODERATE_MIN", context)
        if moderate > good:
            raise QgsProcessingException(self.tr("'Moderate' threshold cannot exceed the 'Good' threshold."))
        if not by_location and not (names["BLOCK_ID"] and names["PLOT_BLOCK"]):
            raise QgsProcessingException(self.tr("ID matching needs both the block ID field and the plot block-ID field."))

        block_feats = list(blocks.getFeatures())
        key_of_block = {}
        if by_location:
            idx = QgsSpatialIndex()
            geoms = {}
            for f in block_feats:
                if f.hasGeometry():
                    idx.addFeature(f)
                    geoms[f.id()] = f.geometry()
            ct = QgsCoordinateTransform(plots.sourceCrs(), blocks.sourceCrs(), context.transformContext())
        else:
            seen = {}
            for f in block_feats:
                k = norm_key(f[names["BLOCK_ID"]])
                key_of_block[f.id()] = k
                if k is not None:
                    seen[k] = seen.get(k, 0) + 1
            dup = [k for k, n in seen.items() if n > 1]
            if dup:
                feedback.pushWarning(self.tr("Duplicate block IDs: {}. Their plots are assigned to every block with that ID.")
                                     .format(", ".join(dup[:10])))

        records, unmatched, total = [], 0, 0
        for f in plots.getFeatures():
            total += 1
            if by_location:
                if not f.hasGeometry():
                    unmatched += 1
                    continue
                pt = f.geometry().centroid()
                try:
                    pt.transform(ct)
                except Exception:   # noqa: BLE001 - treat as unmatched
                    unmatched += 1
                    continue
                key = next((fid for fid in idx.intersects(pt.boundingBox()) if geoms[fid].intersects(pt)), None)
            else:
                key = norm_key(f[names["PLOT_BLOCK"]])
            if key is None:
                unmatched += 1
                continue
            records.append({
                "block": key, "planted": f[names["PLANTED"]], "alive": f[names["ALIVE"]],
                "healthy": f[names["HEALTHY"]] if names["HEALTHY"] else None,
                "area_m2": f[names["PLOT_AREA"]] if names["PLOT_AREA"] else None,
                "species": f[names["SPECIES"]] if names["SPECIES"] else None,
                "height": f[names["HEIGHT"]] if names["HEIGHT"] else None})
        metrics = fp.aggregate_plots(records, good, moderate, self.parameterAsInt(parameters, "MIN_PLOTS", context))
        if not metrics:
            raise QgsProcessingException(self.tr("No plot could be linked to a block. Check IDs, CRS or location."))
        valid_keys = set(f.id() for f in block_feats) if by_location else set(k for k in key_of_block.values() if k)
        orphan = [k for k in metrics if k not in valid_keys]
        if unmatched or orphan:
            feedback.pushWarning(self.tr("{} of {} plot(s) could not be linked to a block ({} unknown block ID(s)).")
                                 .format(unmatched + sum(metrics[k]["fp_nplots"] for k in orphan), total, len(orphan)))
        feedback.pushInfo(self.tr("{} plot(s) aggregated into {} block(s).").format(len(records), len(metrics) - len(orphan)))

        new_names = {n for n, _ in fp.FP_FIELDS}
        keep_idx = [i for i, f in enumerate(blocks.fields()) if f.name() not in new_names]
        fields = QgsFields()
        for i in keep_idx:
            fields.append(blocks.fields().at(i))
        for name, kind in fp.FP_FIELDS:
            fields.append(make_field(name, kind))
        sink, dest_id = self.parameterAsSink(parameters, "OUTPUT", context, fields, blocks.wkbType(), blocks.sourceCrs())
        if sink is None:
            raise QgsProcessingException(self.invalidSinkError(parameters, "OUTPUT"))
        for n, f in enumerate(block_feats):
            key = f.id() if by_location else key_of_block.get(f.id())
            m = metrics.get(key) or fp.empty_block_metrics()
            nf = QgsFeature(fields)
            nf.setGeometry(f.geometry())
            nf.setAttributes([f.attributes()[i] for i in keep_idx] + [m[name] for name, _ in fp.FP_FIELDS])
            sink.addFeature(nf, QgsFeatureSink.FastInsert)
            feedback.setProgress(100.0 * (n + 1) / len(block_feats))
        del sink
        schedule_style(context, dest_id, CategorizedStyler("fp_class", CLASS_COLORS), self.tr("Blocks with field metrics"))
        return {"OUTPUT": dest_id}
