# -*- coding: utf-8 -*-
"""Reclamation block analytics: baseline vs monitoring with data-quality rules and status."""
import csv

from qgis.core import (
    QgsCoordinateTransform, QgsCsException, QgsDistanceArea, QgsFeature, QgsFeatureSink, QgsFields,
    QgsGeometry, QgsProcessingException, QgsProcessingParameterBand, QgsProcessingParameterEnum,
    QgsProcessingParameterFeatureSink, QgsProcessingParameterFeatureSource, QgsProcessingParameterField,
    QgsProcessingParameterFileDestination, QgsProcessingParameterNumber, QgsProcessingParameterRasterLayer)

from ..core.qt_compat import make_field
from ..modules.raster_tools.raster_io import index_name_of
from ..modules.reclamation import classification as clf
from ..modules.reclamation.field_plots import to_number
from ..modules.reclamation.reporting import build_html_report
from ..modules.reclamation.zonal_stats import compute_block_stats
from .common import (FIELD_ANY, FIELD_NUMERIC, HECTARES, NUM_DBL, NUM_INT, PERCENT_INDICES, SRC_POLYGON,
                     GeoMineAlgorithm, raster_path, schedule_style, status_styler)

# (suffix, kind, key in the statistics dictionary)
STAT_FIELDS = [("mean", "double", "mean"), ("med", "double", "median"), ("std", "double", "std"),
               ("p10", "double", "p10"), ("p90", "double", "p90"), ("cov", "double", "cover_pct"),
               ("npx", "int", "n_valid"), ("vpct", "double", "valid_pct")]
GM_FIELDS = [("gm_delta", "double"), ("gm_delta_med", "double"), ("gm_trend", "string"), ("gm_target", "string"),
             ("gm_status", "string"), ("gm_priority", "string"), ("gm_quality", "string"), ("gm_note", "string"),
             ("gm_area_ha", "double"), ("gm_lowcov_ha", "double"), ("gm_age_yr", "int"), ("gm_real_pct", "double")]
LANGS = ["en", "id"]


def _geometries(source, raster_layer, context):
    """{fid: WKT in the raster CRS or None}. Invalid geometries are repaired."""
    need_tx = source.sourceCrs() != raster_layer.crs()
    ct = QgsCoordinateTransform(source.sourceCrs(), raster_layer.crs(), context.transformContext()) if need_tx else None
    out = {}
    for f in source.getFeatures():
        g = QgsGeometry(f.geometry())
        if g.isNull() or g.isEmpty():
            out[f.id()] = None
            continue
        if not g.isGeosValid():
            fixed = g.makeValid()
            if fixed is not None and not fixed.isNull():
                g = fixed
        try:
            if ct is not None:
                g.transform(ct)
        except QgsCsException:
            out[f.id()] = None
            continue
        out[f.id()] = g.asWkt()
    return out


class ReclamationAnalyticsAlgorithm(GeoMineAlgorithm):
    GROUP_ID, GROUP_NAME = "monitor", "2 - Monitor change"

    def name(self):
        return "reclamation_analytics"

    def displayName(self):
        return self.tr("Reclamation block analytics (baseline vs monitoring)")

    def shortHelpString(self):
        return self.tr(
            "Compares a vegetation index between a baseline and a monitoring date for every reclamation "
            "block and classifies each block.\n\n"
            "Per block and date: mean, median, standard deviation, P10, P90, valid pixels, valid coverage and "
            "the share of pixels at or above the pixel threshold (cover). Blocks with too few valid pixels or "
            "too little valid coverage are labelled 'Insufficient data'. Trend (improving/stable/declining) and "
            "target attainment combine into a status and a follow-up priority.\n\n"
            "Optional block attributes: planting year (age and cohort summary) and planned area "
            "(realisation %). 'gm_lowcov_ha' estimates the area still below the pixel threshold.\n\n"
            "All thresholds are user-defined screening criteria, not regulatory standards. For FVC (percent) "
            "enter thresholds in percent, for example 5 / 30 / 30. Run quality masking or compositing first "
            "when clouds are present.")

    def initAlgorithm(self, config=None):
        self.addParameter(QgsProcessingParameterFeatureSource("INPUT", self.tr("Reclamation block polygons"),
                                                              [SRC_POLYGON]))
        self.addParameter(QgsProcessingParameterField("ID_FIELD", self.tr("Block ID / name field"), parentLayerParameterName="INPUT",
                                                      type=FIELD_ANY, optional=True))
        self.addParameter(QgsProcessingParameterRasterLayer("BASELINE", self.tr("Baseline index raster")))
        self.addParameter(QgsProcessingParameterBand("BASELINE_BAND", self.tr("Baseline band"), defaultValue=1,
                                                     parentLayerParameterName="BASELINE"))
        self.addParameter(QgsProcessingParameterRasterLayer("MONITORING", self.tr("Monitoring index raster")))
        self.addParameter(QgsProcessingParameterBand("MONITORING_BAND", self.tr("Monitoring band"), defaultValue=1,
                                                     parentLayerParameterName="MONITORING"))
        self.addParameter(QgsProcessingParameterNumber("MIN_CHANGE", self.tr("Minimum change for improving / declining"),
                                                       type=NUM_DBL, defaultValue=0.05, minValue=0.0))
        self.addParameter(QgsProcessingParameterNumber("TARGET", self.tr("Monitoring mean target"), type=NUM_DBL,
                                                       defaultValue=0.30))
        self.addParameter(QgsProcessingParameterNumber("PIXEL_THRESHOLD", self.tr("Pixel threshold for vegetated cover"),
                                                       type=NUM_DBL, defaultValue=0.30))
        self.addParameter(QgsProcessingParameterNumber("MIN_COVER", self.tr("Minimum cover share for 'Meets target' (%, 0 = off)"),
                                                       type=NUM_DBL, defaultValue=50.0, minValue=0.0, maxValue=100.0))
        self.addParameter(QgsProcessingParameterField(
            "PLANT_YEAR", self.tr("Planting year field (optional)"), parentLayerParameterName="INPUT",
            type=FIELD_NUMERIC, optional=True))
        self.addParameter(QgsProcessingParameterField(
            "PLANNED_HA", self.tr("Planned area field, ha (optional)"), parentLayerParameterName="INPUT",
            type=FIELD_NUMERIC, optional=True))
        self.addParameter(QgsProcessingParameterNumber(
            "MONITORING_YEAR", self.tr("Monitoring year (0 = not set; needed for age)"), type=NUM_INT,
            defaultValue=0, minValue=0, maxValue=2200))
        self.add_advanced(QgsProcessingParameterNumber(
            "MIN_PIXELS", self.tr("Minimum valid pixels per block"), type=NUM_INT, defaultValue=5, minValue=1))
        self.add_advanced(QgsProcessingParameterNumber(
            "MIN_VALID", self.tr("Minimum valid coverage of block (%)"), type=NUM_DBL, defaultValue=50.0,
            minValue=0.0, maxValue=100.0))
        self.add_advanced(QgsProcessingParameterEnum(
            "LANG", self.tr("Report language"), options=["English", "Bahasa Indonesia"], defaultValue=0))
        self.addParameter(QgsProcessingParameterFeatureSink("OUTPUT", self.tr("Reclamation performance"), type=SRC_POLYGON))
        self.addParameter(QgsProcessingParameterFileDestination("OUTPUT_CSV", self.tr("CSV table"),
                                                                fileFilter="CSV (*.csv)", optional=True,
                                                                createByDefault=False))
        self.addParameter(QgsProcessingParameterFileDestination("OUTPUT_HTML", self.tr("HTML summary report"),
                                                                fileFilter="HTML (*.html)", optional=True,
                                                                createByDefault=False))

    # ------------------------------------------------------------------
    def processAlgorithm(self, parameters, context, feedback):
        source = self.parameterAsSource(parameters, "INPUT", context)
        if source is None:
            raise QgsProcessingException(self.invalidSourceError(parameters, "INPUT"))
        base_l = self.parameterAsRasterLayer(parameters, "BASELINE", context)
        curr_l = self.parameterAsRasterLayer(parameters, "MONITORING", context)
        bp, cp = raster_path(base_l, "Baseline raster"), raster_path(curr_l, "Monitoring raster")
        if bp == cp:
            raise QgsProcessingException(self.tr("Baseline and monitoring rasters must be different."))
        bi = base_l.customProperty("geomine/index", "") or index_name_of(bp)
        ci = curr_l.customProperty("geomine/index", "") or index_name_of(cp)
        if bi and ci and bi != ci:
            raise QgsProcessingException(
                self.tr("Baseline and monitoring use different indices ({} vs {}).").format(bi, ci))
        index_name = bi or ci or "index"
        params = clf.EvalParams(
            self.parameterAsDouble(parameters, "MIN_CHANGE", context), self.parameterAsDouble(parameters, "TARGET", context),
            self.parameterAsDouble(parameters, "PIXEL_THRESHOLD", context), self.parameterAsDouble(parameters, "MIN_COVER", context),
            self.parameterAsInt(parameters, "MIN_PIXELS", context), self.parameterAsDouble(parameters, "MIN_VALID", context))
        if index_name in PERCENT_INDICES and params.target_mean <= 1.0:
            feedback.pushWarning(self.tr("FVC is in percent (0-100) but the target is <= 1. Check your thresholds."))
        if index_name not in PERCENT_INDICES and index_name != "index" and params.target_mean > 10:
            feedback.pushWarning(self.tr("The target looks like a percent value for a unit-less index."))
        id_field = self.parameterAsString(parameters, "ID_FIELD", context)
        year_field = self.parameterAsString(parameters, "PLANT_YEAR", context)
        plan_field = self.parameterAsString(parameters, "PLANNED_HA", context)
        mon_year = self.parameterAsInt(parameters, "MONITORING_YEAR", context)
        lang = LANGS[self.parameterAsEnum(parameters, "LANG", context)]

        feedback.pushInfo(self.tr("Preparing block geometries..."))
        features = list(source.getFeatures())
        if not features:
            raise QgsProcessingException(self.tr("The block layer has no features."))
        geoms_b = _geometries(source, base_l, context)
        geoms_c = _geometries(source, curr_l, context)
        feedback.setProgress(5)

        def stats(path, geoms, band_param, lo, hi):
            return compute_block_stats(
                path, geoms.items(), params.pixel_threshold, self.parameterAsInt(parameters, band_param, context),
                lambda p: feedback.setProgress(lo + (hi - lo) * p / 100.0), feedback.isCanceled)

        feedback.pushInfo(self.tr("Computing baseline statistics..."))
        base = stats(bp, geoms_b, "BASELINE_BAND", 5, 45)
        if feedback.isCanceled():
            return {}
        feedback.pushInfo(self.tr("Computing monitoring statistics..."))
        curr = stats(cp, geoms_c, "MONITORING_BAND", 45, 90)
        if feedback.isCanceled():
            return {}
        for label, d in ((self.tr("baseline"), base), (self.tr("monitoring"), curr)):
            if all(v["n_total"] == 0 for v in d.values()):
                raise QgsProcessingException(self.tr(
                    "No block overlaps the {} raster. Check the CRS and extent of blocks and raster.").format(label))
            missing = sum(1 for v in d.values() if v["n_total"] == 0)
            if missing:
                feedback.pushWarning(self.tr("{} block(s) have no {} pixels (outside the raster or smaller than a pixel).")
                                     .format(missing, label))

        # ---- output fields
        new_fields = []
        for prefix in ("base_", "curr_"):
            new_fields += [(prefix + s, k) for s, k, _ in STAT_FIELDS]
        new_fields += GM_FIELDS
        new_names = {n.lower() for n, _ in new_fields}
        keep_idx = [i for i, f in enumerate(source.fields()) if f.name().lower() not in new_names]
        fields = QgsFields()
        for i in keep_idx:
            fields.append(source.fields().at(i))
        for name, kind in new_fields:
            fields.append(make_field(name, kind))
        sink, dest_id = self.parameterAsSink(parameters, "OUTPUT", context, fields, source.wkbType(), source.sourceCrs())
        if sink is None:
            raise QgsProcessingException(self.invalidSinkError(parameters, "OUTPUT"))

        area = QgsDistanceArea()
        area.setSourceCrs(source.sourceCrs(), context.transformContext())
        ellipsoid = context.ellipsoid()
        if not ellipsoid or ellipsoid.upper() == "NONE":
            ellipsoid = source.sourceCrs().ellipsoidAcronym() or "WGS84"
        area.setEllipsoid(ellipsoid)

        records, rows, table = [], [], []
        for n, f in enumerate(features):
            b, c = base.get(f.id()), curr.get(f.id())
            rec = clf.evaluate_block(b, c, params)
            geom = f.geometry()
            ha = None
            if geom and not geom.isNull() and not geom.isEmpty():
                ha = abs(area.convertAreaMeasurement(area.measureArea(geom), HECTARES))
            year = to_number(f[year_field]) if year_field else None
            planned = to_number(f[plan_field]) if plan_field else None
            cover = c.get("cover_pct") if c else None
            rec.update(clf.plan_metrics(ha, planned, year, mon_year or None, cover))
            rec["gm_area_ha"] = ha
            label = f[id_field] if id_field else f.id()
            attrs = [f.attributes()[i] for i in keep_idx]
            for stat in (b, c):
                attrs += [(stat.get(key) if stat else None) for _s, _k, key in STAT_FIELDS]
            attrs += [rec[name] for name, _k in GM_FIELDS]
            nf = QgsFeature(fields)
            nf.setGeometry(geom)
            nf.setAttributes(attrs)
            sink.addFeature(nf, QgsFeatureSink.FastInsert)
            table.append(attrs)
            records.append(dict(rec, cohort=int(year) if year else None,
                                curr_mean=c.get("mean") if c else None, curr_cov=cover))
            rows.append({"id": label, "area_ha": ha, "base_mean": b.get("mean") if b else None,
                         "curr_mean": c.get("mean") if c else None, "gm_delta": rec["gm_delta"],
                         "gm_status": rec["gm_status"], "gm_priority": rec["gm_priority"],
                         "gm_lowcov_ha": rec["gm_lowcov_ha"], "note": rec["gm_note"]})
            feedback.setProgress(90 + 8 * (n + 1) / len(features))
        del sink

        summary = clf.summarize(records)
        cohorts = clf.summarize_cohorts(records) if year_field else []
        self._log_summary(feedback, summary)
        results = {"OUTPUT": dest_id}

        csv_path = self.parameterAsFileOutput(parameters, "OUTPUT_CSV", context)
        if csv_path:
            with open(csv_path, "w", newline="", encoding="utf-8-sig") as fh:
                writer = csv.writer(fh)
                writer.writerow([f.name() for f in fields])
                for r in table:
                    writer.writerow(["" if v is None or str(v) == "NULL" else v for v in r])
            results["OUTPUT_CSV"] = csv_path
        html_path = self.parameterAsFileOutput(parameters, "OUTPUT_HTML", context)
        if html_path:
            meta = [(self.tr("Block layer"), source.sourceName() if hasattr(source, "sourceName") else ""),
                    (self.tr("Baseline raster"), base_l.name()), (self.tr("Monitoring raster"), curr_l.name()),
                    (self.tr("Index"), index_name),
                    (self.tr("Minimum change"), params.min_change), (self.tr("Monitoring mean target"), params.target_mean),
                    (self.tr("Pixel threshold"), params.pixel_threshold), (self.tr("Minimum cover %"), params.min_cover_pct),
                    (self.tr("Minimum valid pixels"), params.min_pixels), (self.tr("Minimum valid coverage %"), params.min_valid_pct)]
            html = build_html_report(self.tr("Reclamation monitoring summary"), meta, summary, cohorts, rows,
                                     clf.STATUS_COLORS, lang)
            with open(html_path, "w", encoding="utf-8") as fh:
                fh.write(html)
            results["OUTPUT_HTML"] = html_path

        schedule_style(context, dest_id, status_styler(), self.tr("Reclamation performance"))
        feedback.setProgress(100)
        return results

    def _log_summary(self, feedback, s):
        feedback.pushInfo(self.tr("Blocks: {} | total area {:.2f} ha | reliable data: {} blocks").format(
            s["blocks"], s["area_ha"], s["reliable_blocks"]))
        if s["target_met_pct_area"] is not None:
            feedback.pushInfo(self.tr("Meets target: {} blocks, {:.2f} ha = {:.1f}% of reliable area").format(
                s["target_met"], s["target_met_ha"], s["target_met_pct_area"]))
        for st, v in s["by_status"].items():
            if v["n"]:
                feedback.pushInfo("  {}: {} block(s), {:.2f} ha".format(st, v["n"], v["ha"]))
        feedback.pushInfo(self.tr(
            "Screening statistics only; verify in the field and against the applicable regulation."))
