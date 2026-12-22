# -*- coding: utf-8 -*-
"""GeoMine dashboard: a workflow launcher that follows the native QGIS theme."""
from qgis.PyQt.QtCore import Qt, pyqtSignal
from qgis.PyQt.QtGui import QDesktopServices
from qgis.PyQt.QtCore import QUrl
from qgis.PyQt.QtWidgets import (QDialog, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QMessageBox, QPushButton,
                                 QVBoxLayout)

from ..core.config import DISCLAIMER, PLUGIN_NAME, PROVIDER_ID
from ..core.qt_compat import tr

# (step title, description, [(button text, action key)])
STEPS = [
    ("0  Set up",
     "Create a block register template or load the synthetic sample data to try the workflow.",
     [("Create block register...", "alg:create_block_register"), ("Load sample data", "sample")]),
    ("1  Prepare imagery",
     "Calculate vegetation indices, remove clouds and shadows with a quality layer, and build a "
        "seasonal composite so the two dates are comparable.",
     [("Spectral indices...", "spectral"), ("Cloud / quality mask...", "alg:quality_mask"),
      ("Temporal composite...", "alg:temporal_composite")]),
    ("2  Monitor change",
     "Map where vegetation recovered or declined, then evaluate every reclamation block: pixel statistics, "
        "data-quality flags, trend, target attainment, status and follow-up priority.",
     [("Change maps...", "alg:change_maps"), ("Reclamation block analytics...", "alg:reclamation_analytics")]),
    ("3  Verify in the field and score",
     "Imagery cannot count stems. Add sample-plot data (survival, density, health, species), then combine all "
        "metrics with an editable scoring profile and export a report.",
     [("Field plot assessment...", "alg:field_plot_assessment"), ("Weighted scoring...", "alg:block_scoring")]),
]


class GeoMineDashboard(QDialog):
    """Non-modal launcher. Every tool is also available in the Processing Toolbox."""
    open_spectral_requested = pyqtSignal()
    load_sample_requested = pyqtSignal()

    def __init__(self, parent=None, homepage=""):
        super().__init__(parent)
        self.homepage = homepage
        self.setWindowTitle(PLUGIN_NAME)
        self.setMinimumWidth(640)
        root = QVBoxLayout(self)
        title = QLabel("<h2>{}</h2>".format(PLUGIN_NAME))
        title.setTextFormat(Qt.TextFormat.RichText)
        root.addWidget(title)
        intro = QLabel(tr(
            "Support tool for monitoring and mapping mine reclamation / revegetation. Work through the steps "
            "from top to bottom; each tool also appears under <i>Processing Toolbox - {}</i> for batch use and "
            "Graphical Modeler.").format(PLUGIN_NAME))
        intro.setTextFormat(Qt.TextFormat.RichText)
        intro.setWordWrap(True)
        root.addWidget(intro)
        for heading, text, buttons in STEPS:
            box = QGroupBox(tr(heading))
            grid = QGridLayout(box)
            desc = QLabel(tr(text))
            desc.setWordWrap(True)
            grid.addWidget(desc, 0, 0)
            row = QHBoxLayout()
            for label, key in buttons:
                btn = QPushButton(tr(label))
                btn.clicked.connect(lambda _checked=False, k=key: self._launch(k))
                row.addWidget(btn)
            row.addStretch()
            grid.addLayout(row, 1, 0)
            root.addWidget(box)
        warn = QLabel(DISCLAIMER)
        warn.setWordWrap(True)
        root.addWidget(warn)
        footer = QHBoxLayout()
        help_btn = QPushButton(tr("Help / project page"))
        help_btn.clicked.connect(self._open_help)
        about_btn = QPushButton(tr("About"))
        about_btn.clicked.connect(self._about)
        close_btn = QPushButton(tr("Close"))
        close_btn.clicked.connect(self.close)
        footer.addWidget(help_btn)
        footer.addWidget(about_btn)
        footer.addStretch()
        footer.addWidget(close_btn)
        root.addLayout(footer)

    def _launch(self, key):
        if key == "spectral":
            self.open_spectral_requested.emit()
        elif key == "sample":
            self.load_sample_requested.emit()
        elif key.startswith("alg:"):
            import processing  # imported lazily: the Processing plugin loads after other plugins
            processing.execAlgorithmDialog("{}:{}".format(PROVIDER_ID, key[4:]))

    def _open_help(self):
        if self.homepage:
            QDesktopServices.openUrl(QUrl(self.homepage))
        else:
            QMessageBox.information(self, PLUGIN_NAME, tr("No project page is configured."))

    def _about(self):
        QMessageBox.information(
            self, PLUGIN_NAME,
            tr("{}\n\nOpen-source (GPL-2.0-or-later). Calculates spectral indices and evaluates reclamation "
               "blocks from baseline and monitoring rasters, field sample plots and editable scoring profiles.\n\n{}")
            .format(PLUGIN_NAME, DISCLAIMER))
