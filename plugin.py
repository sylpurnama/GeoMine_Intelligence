# -*- coding: utf-8 -*-
"""GeoMine Intelligence - QGIS plugin controller."""
import configparser
import os

from qgis.PyQt.QtGui import QIcon
try:                                    # Qt6 (QGIS 4) moved QAction to QtGui
    from qgis.PyQt.QtGui import QAction
except ImportError:                     # Qt5 (QGIS 3.x)
    from qgis.PyQt.QtWidgets import QAction
from qgis.core import Qgis, QgsApplication, QgsProject, QgsRasterLayer, QgsVectorLayer

from .core.config import PLUGIN_NAME
from .core.qt_compat import tr
from .modules.spectral_analysis.symbology import apply_index_symbology
from .processing_provider.provider import GeoMineProvider
from .ui.main_dialog import GeoMineDashboard
from .ui.spectral_analysis_dialog import SpectralAnalysisDialog


class GeoMineIntelligence:
    """Registers the Processing provider, the toolbar/menu entry and the dashboard."""

    def __init__(self, iface):
        self.iface = iface
        self.plugin_dir = os.path.dirname(__file__)
        self.action = None
        self.dialog = None
        self.provider = None

    # ---------------------------------------------------------------- QGIS hooks
    def initProcessing(self):
        self.provider = GeoMineProvider()
        QgsApplication.processingRegistry().addProvider(self.provider)

    def initGui(self):
        self.initProcessing()
        icon = QIcon(os.path.join(self.plugin_dir, "resources", "icons", "geomine.svg"))
        self.action = QAction(icon, PLUGIN_NAME, self.iface.mainWindow())
        self.action.setToolTip(tr("Mining reclamation monitoring workflow"))
        self.action.triggered.connect(self.run)
        self.iface.addToolBarIcon(self.action)
        self.iface.addPluginToMenu("&" + PLUGIN_NAME, self.action)

    def unload(self):
        if self.action:
            self.iface.removePluginMenu("&" + PLUGIN_NAME, self.action)
            self.iface.removeToolBarIcon(self.action)
            self.action = None
        if self.dialog:
            self.dialog.close()
            self.dialog.deleteLater()
            self.dialog = None
        if self.provider:
            QgsApplication.processingRegistry().removeProvider(self.provider)
            self.provider = None

    # ------------------------------------------------------------------ actions
    def run(self):
        if self.dialog is None:
            self.dialog = GeoMineDashboard(self.iface.mainWindow(), self._homepage())
            self.dialog.open_spectral_requested.connect(self.open_spectral_analysis)
            self.dialog.load_sample_requested.connect(self.load_sample_data)
        self.dialog.show()
        self.dialog.raise_()
        self.dialog.activateWindow()

    def open_spectral_analysis(self):
        dialog = SpectralAnalysisDialog(self.iface.mainWindow())
        dialog.exec()

    def _homepage(self):
        cfg = configparser.ConfigParser(interpolation=None)
        try:
            cfg.read(os.path.join(self.plugin_dir, "metadata.txt"), encoding="utf-8")
            return cfg.get("general", "homepage", fallback="")
        except configparser.Error:
            return ""

    def load_sample_data(self):
        """Add the synthetic test dataset to the project (for trying the workflow)."""
        folder = os.path.join(self.plugin_dir, "sample_data")
        if not os.path.isdir(folder):
            self.iface.messageBar().pushWarning(PLUGIN_NAME, tr("Sample data folder not found."))
            return
        root = QgsProject.instance().layerTreeRoot()
        group = root.addGroup(tr("GeoMine sample data (synthetic)"))
        specs = [("ndvi_2023.tif", "NDVI baseline 2023", "NDVI"), ("ndvi_2025.tif", "NDVI monitoring 2025", "NDVI"),
                 ("scl_2025.tif", "SCL 2025 (quality layer)", None),
                 ("blocks.gpkg|layername=blocks", "Reclamation blocks", None),
                 ("field_plots.gpkg|layername=field_plots", "Field plots", None)]
        for fname, label, index in specs:
            path = os.path.join(folder, fname.split("|")[0])
            if not os.path.exists(path):
                continue
            full = os.path.join(folder, fname)
            if fname.endswith(".tif"):
                layer = QgsRasterLayer(full, label)
            else:
                layer = QgsVectorLayer(full, label, "ogr")
            if not layer.isValid():
                continue
            QgsProject.instance().addMapLayer(layer, False)
            group.addLayer(layer)
            if index:
                apply_index_symbology(layer, index)
                layer.setCustomProperty("geomine/index", index)
        self.iface.messageBar().pushMessage(
            PLUGIN_NAME, tr("Synthetic sample data added. See sample_data/README.txt for the suggested run."),
            level=Qgis.MessageLevel.Info if hasattr(Qgis, "MessageLevel") else Qgis.Info, duration=8)
