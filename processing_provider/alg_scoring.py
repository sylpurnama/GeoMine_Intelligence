# -*- coding: utf-8 -*-
"""Weighted block scoring using an editable JSON profile."""
import os

from qgis.core import (
    QgsFeature, QgsFeatureSink, QgsFields, QgsProcessingException, QgsProcessingParameterEnum,
    QgsProcessingParameterFeatureSink, QgsProcessingParameterFeatureSource, QgsProcessingParameterField,
    QgsProcessingParameterFile, QgsProcessingParameterFileDestination, QgsProcessingParameterNumber)

from ..core.qt_compat import make_field
from ..modules.reclamation import classification as clf
from ..modules.reclamation import scoring as sc
from ..modules.reclamation.field_plots import to_number
from ..modules.reclamation.reporting import build_html_report
from .common import (FIELD_ANY, FIELD_NUMERIC, FILE_BEHAVIOR_FILE, NUM_DBL, SRC_POLYGON, CategorizedStyler,
                     GeoMineAlgorithm, schedule_style)

PROFILE_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "modules", "profiles")
PALETTE = ["#1a9850", "#91cf60", "#fee08b", "#fc8d59", "#d73027"]


def category_colors(profile):
    """[(label, colour)] for the profile categories (best to worst) plus 'No data'."""
    cats = sorted(profile.get("categories") or [{"min": profile["min_final_score"], "label": "Meets minimum"},
                                                   {"min": -1e9, "label": "Below minimum"}], key=lambda c: -c["min"])
    n = len(cats)
    out = [(c["label"], PALETTE[0 if n == 1 else round(i * (len(PALETTE) - 1) / (n - 1))]) for i, c in enumerate(cats)]
    return out + [("No data", "#9e9e9e")]


class BlockScoringAlgorithm(GeoMineAlgorithm):
    GROUP_ID, GROUP_NAME = "verify", "3 - Field verification and scoring"

    def name(self):
        return "block_scoring"

    def displayName(self):
        return self.tr("Weighted block scoring (editable profile)")

    def shortHelpString(self):
        return self.tr(
            "Combines remote-sensing and field metrics stored in the block layer into one weighted score per "
            "block, using a JSON scoring profile (components, weights, bands/ramps and minimum final score).\n\n"
            "The bundled 'example_generic' profile is ILLUSTRATIVE ONLY. The bundled national-matrix template is "
            "incomplete by design: fill in weights and thresholds from the regulation or permit conditions "
            "that apply to you and verify them against the official, current text. Components whose metric "
            "field is missing or empty are skipped and reduce the completeness percentage; blocks below the "
            "minimum completeness are labelled 'Incomplete'.\n\n"
            "Profile folder: {}").format(PROFILE_DIR)

    def initAlgorithm(self, config=None):
        self.addParameter(QgsProcessingParameterFeatureSource("INPUT", self.tr("Blocks with metrics"), [SRC_POLYGON]))
        self.addParameter(QgsProcessingParameterField("ID_FIELD", self.tr("Block ID / name field"), parentLayerParameterName="INPUT",
                                                      type=FIELD_ANY, optional=True))
        self.addParameter(QgsProcessingParameterFile(
            "PROFILE", self.tr("Scoring profile (.json)"), behavior=FILE_BEHAVIOR_FILE, extension="json",
            defaultValue=os.path.join(PROFILE_DIR, "example_generic.json")))
        self.addParameter(QgsProcessingParameterNumber("MIN_COMPLETE", self.tr("Minimum completeness (% of weight with data)"),
                                                       type=NUM_DBL, defaultValue=70.0, minValue=0.0, maxValue=100.0))
        self.addParameter(QgsProcessingParameterField("PLANT_YEAR", self.tr("Planting year field (optional, for report)"),
                                                      parentLayerParameterName="INPUT", type=FIELD_NUMERIC, optional=True))
        self.add_advanced(QgsProcessingParameterEnum("LANG", self.tr("Report language"),
                                                     options=["English", "Bahasa Indonesia"], defaultValue=0))
        self.addParameter(QgsProcessingParameterFeatureSink("OUTPUT", self.tr("Scored blocks"), type=SRC_POLYGON))
        self.addParameter(QgsProcessingParameterFileDestination("OUTPUT_HTML", self.tr("HTML summary report"),
                                                                fileFilter="HTML (*.html)", optional=True,
                                                                createByDefault=False))

    def processAlgorithm(self, parameters, context, feedback):
        source = self.parameterAsSource(parameters, "INPUT", context)
        if source is None:
            raise QgsProcessingException(self.invalidSourceError(parameters, "INPUT"))
        try:
            profile = sc.load_profile(self.parameterAsFile(parameters, "PROFILE", context))
        except ValueError as exc:
            raise QgsProcessingException(str(exc))
        if profile.get("illustrative"):
            feedback.pushWarning(self.tr("Profile '{}' is ILLUSTRATIVE: weights and thresholds are not regulatory values.")
                                 .format(profile["name"]))
        min_complete = self.parameterAsDouble(parameters, "MIN_COMPLETE", context)
        id_field = self.parameterAsString(parameters, "ID_FIELD", context)
        year_field = self.parameterAsString(parameters, "PLANT_YEAR", context)
        lang = ["en", "id"][self.parameterAsEnum(parameters, "LANG", context)]
        names = source.fields().names()
        for comp in profile["components"]:
            if comp["metric"] not in names:
                feedback.pushWarning(self.tr("Metric field '{}' (component '{}') not found; the component is skipped.")
                                     .format(comp["metric"], comp["id"]))

        score_fields = sc.score_field_names(profile)
        new_names = {n for n, _ in score_fields}
        keep_idx = [i for i, f in enumerate(source.fields()) if f.name() not in new_names]
        fields = QgsFields()
        for i in keep_idx:
            fields.append(source.fields().at(i))
        for name, kind in score_fields:
            fields.append(make_field(name, kind))
        sink, dest_id = self.parameterAsSink(parameters, "OUTPUT", context, fields, source.wkbType(), source.sourceCrs())
        if sink is None:
            raise QgsProcessingException(self.invalidSinkError(parameters, "OUTPUT"))

        feats = list(source.getFeatures())
        has_gm = "gm_status" in names
        metric_names = {c["metric"] for c in profile["components"]} & set(names)
        records, rows = [], []
        counts = {}
        for n, f in enumerate(feats):
            metrics = {m: to_number(f[m]) for m in metric_names}
            res = sc.score_block(profile, metrics, min_complete)
            counts[res["sc_category"]] = counts.get(res["sc_category"], 0) + 1
            nf = QgsFeature(fields)
            nf.setGeometry(f.geometry())
            nf.setAttributes([f.attributes()[i] for i in keep_idx] + [res[name] for name, _ in score_fields])
            sink.addFeature(nf, QgsFeatureSink.FastInsert)
            if has_gm:
                def val(name, f=f):
                    return f[name] if name in names and str(f[name]) != "NULL" else None
                year = to_number(val(year_field)) if year_field else None
                records.append({"gm_status": val("gm_status") or clf.ST_INSUFF, "gm_priority": val("gm_priority") or "Review",
                                "gm_quality": val("gm_quality") or "NoData", "gm_target": val("gm_target") or "NoData",
                                "gm_area_ha": to_number(val("gm_area_ha")), "cohort": int(year) if year else None,
                                "curr_mean": to_number(val("curr_mean")), "curr_cov": to_number(val("curr_cov"))})
                rows.append({"id": f[id_field] if id_field else f.id(), "area_ha": to_number(val("gm_area_ha")),
                             "base_mean": to_number(val("base_mean")), "curr_mean": to_number(val("curr_mean")),
                             "gm_delta": to_number(val("gm_delta")), "gm_status": val("gm_status"),
                             "gm_priority": val("gm_priority"), "gm_lowcov_ha": to_number(val("gm_lowcov_ha")),
                             "sc_final": res["sc_final"], "sc_category": res["sc_category"],
                             "note": res["sc_pass"] if res["sc_pass"] != "Pass" else val("gm_note")})
            feedback.setProgress(100.0 * (n + 1) / max(1, len(feats)))
        del sink
        feedback.pushInfo(self.tr("Scored {} block(s) with profile '{}': {}").format(
            len(feats), profile["name"], ", ".join("{} = {}".format(k, v) for k, v in sorted(counts.items()))))
        results = {"OUTPUT": dest_id}
        html_path = self.parameterAsFileOutput(parameters, "OUTPUT_HTML", context)
        if html_path:
            if not has_gm:
                feedback.pushWarning(self.tr("The report needs the output of 'Reclamation block analytics' (gm_* fields); skipped."))
            else:
                meta = [(self.tr("Scoring profile"), profile["name"]), (self.tr("Profile source"), profile.get("source", "")),
                        (self.tr("Minimum final score"), profile["min_final_score"]),
                        (self.tr("Minimum completeness %"), min_complete)]
                html = build_html_report(self.tr("Reclamation scoring summary"), meta, clf.summarize(records),
                                         clf.summarize_cohorts(records) if year_field else [], rows,
                                         clf.STATUS_COLORS, lang)
                with open(html_path, "w", encoding="utf-8") as fh:
                    fh.write(html)
                results["OUTPUT_HTML"] = html_path
        schedule_style(context, dest_id, CategorizedStyler("sc_category", category_colors(profile)), self.tr("Scored blocks"))
        return results
