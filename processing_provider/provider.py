# -*- coding: utf-8 -*-
"""GeoMine Processing provider (Processing Toolbox, Graphical Modeler and batch)."""
import os

from qgis.PyQt.QtGui import QIcon
from qgis.core import QgsProcessingProvider

from ..core.config import PLUGIN_NAME, PROVIDER_ID
from .alg_change_maps import ChangeMapsAlgorithm
from .alg_composite import CompositeAlgorithm
from .alg_field_plots import FieldPlotAssessmentAlgorithm
from .alg_quality_mask import QualityMaskAlgorithm
from .alg_reclamation import ReclamationAnalyticsAlgorithm
from .alg_register import CreateRegisterAlgorithm
from .alg_scoring import BlockScoringAlgorithm

ALGORITHMS = (QualityMaskAlgorithm, CompositeAlgorithm, ChangeMapsAlgorithm, ReclamationAnalyticsAlgorithm,
              FieldPlotAssessmentAlgorithm, BlockScoringAlgorithm, CreateRegisterAlgorithm)


class GeoMineProvider(QgsProcessingProvider):
    def id(self):
        return PROVIDER_ID

    def name(self):
        return PLUGIN_NAME

    def longName(self):
        return PLUGIN_NAME

    def icon(self):
        path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "resources", "icons", "geomine.svg")
        return QIcon(path)

    def loadAlgorithms(self):
        for cls in ALGORITHMS:
            self.addAlgorithm(cls())
