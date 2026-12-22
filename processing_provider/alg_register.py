# -*- coding: utf-8 -*-
"""Create an empty reclamation block register (GeoPackage/shapefile/memory) with standard fields."""
from qgis.core import (QgsFields, QgsProcessingException, QgsProcessingParameterCrs,
                       QgsProcessingParameterFeatureSink)

from ..core.qt_compat import make_field
from .common import SRC_POLYGON, WKB_MULTIPOLYGON, GeoMineAlgorithm

REGISTER_FIELDS = [("block_id", "string"), ("block_name", "string"), ("plant_year", "int"), ("planned_ha", "double"),
                   ("veg_type", "string"), ("planted_n", "int"), ("spacing_m", "double"),
                   ("land_status", "string"), ("notes", "string")]


class CreateRegisterAlgorithm(GeoMineAlgorithm):
    GROUP_ID, GROUP_NAME = "setup", "0 - Setup"

    def name(self):
        return "create_block_register"

    def displayName(self):
        return self.tr("Create reclamation block register (template)")

    def shortHelpString(self):
        return self.tr(
            "Creates an empty polygon layer with the standard attributes used by GeoMine: block_id, "
            "block_name, plant_year, planned_ha, veg_type (e.g. cover crop / fast-growing / local species), "
            "planted_n, spacing_m, land_status (e.g. outside forest area / forest area) and notes.\n\n"
            "Digitise or paste your reclamation blocks into it. A consistent register lets the analytics, "
            "field-plot and scoring tools produce cohort summaries and plan-versus-realisation figures. "
            "Use a projected CRS (metres) for reliable areas.")

    def initAlgorithm(self, config=None):
        self.addParameter(QgsProcessingParameterCrs("CRS", self.tr("Coordinate reference system"),
                                                    defaultValue="ProjectCrs"))
        self.addParameter(QgsProcessingParameterFeatureSink("OUTPUT", self.tr("Block register"), type=SRC_POLYGON))

    def processAlgorithm(self, parameters, context, feedback):
        crs = self.parameterAsCrs(parameters, "CRS", context)
        if not crs.isValid():
            raise QgsProcessingException(self.tr("Choose a valid coordinate reference system."))
        fields = QgsFields()
        for name, kind in REGISTER_FIELDS:
            fields.append(make_field(name, kind))
        sink, dest_id = self.parameterAsSink(parameters, "OUTPUT", context, fields, WKB_MULTIPOLYGON, crs)
        if sink is None:
            raise QgsProcessingException(self.invalidSinkError(parameters, "OUTPUT"))
        del sink
        return {"OUTPUT": dest_id}
