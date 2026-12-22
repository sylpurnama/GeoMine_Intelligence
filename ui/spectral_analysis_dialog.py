# -*- coding: utf-8 -*-
"""Spectral index calculator dialog (satellite and UAV rasters)."""
import os
from qgis.PyQt.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QLabel, QPushButton,
    QComboBox, QLineEdit, QFileDialog, QSpinBox, QDoubleSpinBox,
    QCheckBox, QGroupBox, QProgressBar, QMessageBox, QGridLayout
)
from qgis.core import QgsApplication, QgsProject, QgsRasterLayer
from ..core.task_manager import AnalysisTask
from ..modules.spectral_analysis.spectral_engine import calculate_indices, inspect_raster
from ..core.band_detection import detect_band_mapping
from ..modules.spectral_analysis.index_catalog import SENSOR_STACKS, INDEX_CATALOG
from ..modules.spectral_analysis.symbology import apply_index_symbology, get_index_display_range


class SpectralAnalysisDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("GeoMine - Spectral Index Engine")
        self.setMinimumWidth(760)
        self.setMinimumHeight(680)
        self._band_file_edits = {}
        self._band_spins = {}
        self._single_layer_combos = {}
        self._busy = False
        self._task = None
        self._build_ui()
        self._update_sensor_defaults()
        self._update_input_mode()

    def _build_ui(self):
        root = QVBoxLayout(self)
        intro = QLabel("Calculate spectral indices from satellite imagery or UAV/aerial orthomosaics. GeoMine can read raster layers already loaded in QGIS or browse raster files.")
        intro.setWordWrap(True)
        root.addWidget(intro)

        source = QGroupBox("1. Data source and input format")
        form = QFormLayout(source)
        self.sensor = QComboBox()
        self.sensor.addItems(list(SENSOR_STACKS.keys()))
        self.sensor.currentTextChanged.connect(self._update_sensor_defaults)
        self.input_mode = QComboBox()
        self.input_mode.addItems(["Multiband raster", "Separate single-band rasters"])
        self.input_mode.currentTextChanged.connect(self._update_input_mode)
        self.source_mode = QComboBox()
        self.source_mode.addItems(["Use layers from current QGIS project", "Browse files from disk"])
        self.source_mode.currentTextChanged.connect(self._update_source_mode)
        form.addRow("Sensor / data profile:", self.sensor)
        form.addRow("Input format:", self.input_mode)
        form.addRow("Raster source:", self.source_mode)
        root.addWidget(source)

        self.multi_group = QGroupBox("2A. Multiband raster and band mapping (satellite / aerial)")
        mv = QVBoxLayout(self.multi_group)
        mr = QHBoxLayout()
        self.project_multi_layer = QComboBox()
        self.project_multi_layer.setMinimumWidth(360)
        self.project_multi_layer.currentIndexChanged.connect(self._on_project_multiband_changed)
        refresh_multi = QPushButton("Refresh layers")
        refresh_multi.clicked.connect(self._refresh_project_layers)
        self.multi_path = QLineEdit()
        self.multi_path.setPlaceholderText("Select multiband GeoTIFF...")
        mb = QPushButton("Browse file")
        mb.clicked.connect(self._browse_multiband)
        mr.addWidget(self.project_multi_layer, 1)
        mr.addWidget(refresh_multi)
        mr.addWidget(self.multi_path, 1)
        mr.addWidget(mb)
        mv.addLayout(mr)
        self.multi_info = QLabel("Automatic mapping assumes the documented GeoMine canonical stack order. Verify band order.")
        self.multi_info.setWordWrap(True)
        mv.addWidget(self.multi_info)
        mapping_grid = QGridLayout()
        self.mapping_labels = {}
        defaults = SENSOR_STACKS[self.sensor.currentText()]
        for i, key in enumerate(["BLUE","GREEN","RED","RED_EDGE","NIR","NIR_NARROW","SWIR1","SWIR2"]):
            lab = QLabel(key.replace("_"," "))
            spin = QSpinBox()
            spin.setRange(0, 999)
            spin.setSpecialValueText("N/A")
            spin.setValue(defaults.get(key, 0))
            self._band_spins[key] = spin
            mapping_grid.addWidget(lab, i//4*2, i%4)
            mapping_grid.addWidget(spin, i//4*2+1, i%4)
        mv.addLayout(mapping_grid)
        root.addWidget(self.multi_group)

        self.single_group = QGroupBox("2B. Separate single-band files")
        sg = QGridLayout(self.single_group)
        for i, key in enumerate(["BLUE","GREEN","RED","RED_EDGE","NIR","NIR_NARROW","SWIR1","SWIR2"]):
            label = QLabel(key.replace("_"," "))
            layer_combo = QComboBox()
            layer_combo.setMinimumWidth(250)
            self._single_layer_combos[key] = layer_combo
            edit = QLineEdit()
            edit.setPlaceholderText("Optional file path for {}".format(key))
            browse = QPushButton("Browse file")
            browse.clicked.connect(lambda checked=False, k=key: self._browse_single(k))
            self._band_file_edits[key] = edit
            sg.addWidget(label, i, 0)
            sg.addWidget(layer_combo, i, 1)
            sg.addWidget(edit, i, 2)
            sg.addWidget(browse, i, 3)
        root.addWidget(self.single_group)

        indices = QGroupBox("3. Select indices to calculate")
        ig = QGridLayout(indices)
        self.index_checks = {}
        index_order = ["NDVI","EVI","SAVI","NDMI","BSI","NDRE","NBR","FVC","VARI","GLI","ExG","TGI"]
        for i, name in enumerate(index_order):
            check = QCheckBox("{} — {}".format(name, INDEX_CATALOG[name]["category"]))
            check.setChecked(True)
            self.index_checks[name] = check
            ig.addWidget(check, i//2, i%2)
        root.addWidget(indices)

        params = QGroupBox("4. Processing parameters")
        pf = QFormLayout(params)
        self.scaling = QComboBox()
        self.scaling.addItems(["Automatic by sensor", "Already reflectance (0-1)", "Raw DN / custom scale"])
        self.scaling.currentTextChanged.connect(lambda value: self.custom_scale.setEnabled(value == "Raw DN / custom scale"))
        self.resolution = QDoubleSpinBox()
        self.resolution.setRange(0.01, 1000.0)
        self.resolution.setDecimals(2)
        self.resolution.setSingleStep(1.0)
        self.resolution.setValue(20)
        self.custom_scale = QDoubleSpinBox()
        self.custom_scale.setRange(0.000001, 1000000000.0)
        self.custom_scale.setDecimals(6)
        self.custom_scale.setValue(255.0)
        self.custom_scale.setToolTip("For UAV RGB orthomosaics, use 255 for 8-bit RGB, 65535 for 16-bit DN, or the documented reflectance scale.")
        self.savi_l = QDoubleSpinBox()
        self.savi_l.setRange(0,1); self.savi_l.setSingleStep(0.1); self.savi_l.setValue(0.5)
        self.ndvi_soil = QDoubleSpinBox()
        self.ndvi_soil.setRange(-1,1); self.ndvi_soil.setDecimals(3); self.ndvi_soil.setValue(0.2)
        self.ndvi_veg = QDoubleSpinBox()
        self.ndvi_veg.setRange(-1,1); self.ndvi_veg.setDecimals(3); self.ndvi_veg.setValue(0.86)
        pf.addRow("Reflectance conversion:", self.scaling)
        pf.addRow("Custom DN scale factor:", self.custom_scale)
        pf.addRow("Output resolution (metres; lat/lon rasters are auto-reprojected to UTM):", self.resolution)
        pf.addRow("SAVI L factor:", self.savi_l)
        pf.addRow("FVC NDVI soil endmember:", self.ndvi_soil)
        pf.addRow("FVC NDVI vegetation endmember:", self.ndvi_veg)
        root.addWidget(params)

        output = QGroupBox("5. Output folder")
        ov = QHBoxLayout(output)
        self.output_dir = QLineEdit()
        self.output_dir.setPlaceholderText("Choose output folder...")
        ob = QPushButton("Browse")
        ob.clicked.connect(self._browse_output)
        ov.addWidget(self.output_dir, 1); ov.addWidget(ob)
        root.addWidget(output)

        self.progress = QProgressBar()
        root.addWidget(self.progress)
        buttons = QHBoxLayout()
        self.run_button = QPushButton("Run Spectral Analysis")
        self.run_button.clicked.connect(self._run)
        close = QPushButton("Close")
        close.clicked.connect(self.close)
        buttons.addWidget(self.run_button); buttons.addStretch(); buttons.addWidget(close)
        root.addLayout(buttons)

        self._refresh_project_layers()

    def _refresh_project_layers(self):
        """Populate selectors from valid raster layers already loaded in the QGIS project."""
        layers = []
        for layer in QgsProject.instance().mapLayers().values():
            if isinstance(layer, QgsRasterLayer) and layer.isValid():
                source = layer.source().split("|")[0]
                provider = layer.providerType()
                if provider == "gdal" and source:
                    try:
                        count = layer.bandCount()
                    except Exception:
                        count = 0
                    layers.append((layer.name(), source, count, layer.id()))
        def _id_of(combo):
            data = combo.currentData()
            return data.get("id") if isinstance(data, dict) else None

        def _select_id(combo, wanted):
            if not wanted:
                return
            for i in range(combo.count()):
                data = combo.itemData(i)
                if isinstance(data, dict) and data.get("id") == wanted:
                    combo.setCurrentIndex(i)
                    return

        current_id = _id_of(self.project_multi_layer) if hasattr(self, "project_multi_layer") else None
        previous_ids = {k: _id_of(c) for k, c in self._single_layer_combos.items()}

        self.project_multi_layer.blockSignals(True)
        self.project_multi_layer.clear()
        self.project_multi_layer.addItem("-- Select multiband raster from project --", None)
        for name, source, count, layer_id in layers:
            self.project_multi_layer.addItem("{} ({} band{})".format(name, count, "" if count == 1 else "s"),
                                             {"source": source, "count": count, "id": layer_id, "name": name})
        _select_id(self.project_multi_layer, current_id)
        self.project_multi_layer.blockSignals(False)

        for key, combo in self._single_layer_combos.items():
            combo.blockSignals(True)
            combo.clear()
            combo.addItem("-- Select {} layer --".format(key), None)
            for name, source, count, layer_id in layers:
                if count == 1:
                    combo.addItem(name, {"source": source, "count": count, "id": layer_id, "name": name})
            _select_id(combo, previous_ids.get(key))
            combo.blockSignals(False)
        if layers:
            self.multi_info.setText("Detected {} valid GDAL raster layer(s) in the current QGIS project. Choose a layer; refresh after adding new rasters.".format(len(layers)))
        else:
            self.multi_info.setText("No valid GDAL raster layers detected. Add rasters to QGIS or switch to Browse files.")

    def _try_detect_sensor_from_project(self):
        data = self.project_multi_layer.currentData()
        if not data:
            return
        text = (data.get("name", "") + " " + data.get("source", "")).lower()
        target = None
        if any(token in text for token in ("sentinel", "s2_", "s2-", "s2 ")):
            target = "Sentinel-2 L2A"
        elif any(token in text for token in ("landsat", "lc08", "lc09", "landsat_8", "landsat_9")):
            target = "Landsat 8/9 Collection 2 Level-2"
        if target and self.sensor.currentText() != target:
            self.sensor.setCurrentText(target)  # guarded by self._busy in the slot

    def _on_project_multiband_changed(self):
        if self._busy:
            return
        data = self.project_multi_layer.currentData()
        if not data:
            return
        layer = QgsProject.instance().mapLayer(data.get("id"))
        if not isinstance(layer, QgsRasterLayer) or not layer.isValid():
            return
        self._busy = True
        try:
            self._try_detect_sensor_from_project()
            provider = layer.dataProvider()
            extra = {}
            for band_no in range(1, layer.bandCount() + 1):
                try:
                    extra[band_no] = str(provider.bandName(band_no) or "")
                except Exception:
                    extra[band_no] = ""
            self._apply_band_detection(layer.source().split("|")[0], layer.bandCount(), extra, layer.crs())
        finally:
            self._busy = False

    def _apply_band_detection(self, source_path, band_count, extra_names=None, crs=None):
        """Detect band mapping from GDAL descriptions/metadata and fill the spin boxes."""
        for spin in self._band_spins.values():
            spin.setValue(0)
        mapping = detect_band_mapping(source_path, band_count, extra_names)
        for key, band_no in mapping.items():
            if key in self._band_spins:
                self._band_spins[key].setValue(band_no)
        crs_note = ""
        if crs is not None and crs.isValid():
            crs_note = " CRS: {}{}.".format(crs.authid() or crs.description(),
                                            " (geographic; output will be reprojected to UTM)" if crs.isGeographic() else "")
        if mapping:
            summary = ", ".join("{}=Band {}".format(k, v) for k, v in sorted(mapping.items()))
            self.multi_info.setText("Band descriptions/metadata detected: {}. Unidentified bands remain N/A; verify mapping before processing.{}".format(summary, crs_note))
        else:
            self.multi_info.setText("No reliable band descriptions found in this raster. All mappings reset to N/A. Please map bands manually.{}".format(crs_note))
        self._update_index_availability(band_count)

    def _update_index_availability(self, band_count):
        sensor = self.sensor.currentText()
        for name, checkbox in self.index_checks.items():
            required = INDEX_CATALOG[name]["bands"]
            available = all(self._band_spins[k].value() > 0 and self._band_spins[k].value() <= band_count for k in required)
            if sensor.startswith("Landsat") and name == "NDRE":
                available = False
            checkbox.setEnabled(available)
            if not available:
                checkbox.setChecked(False)
            checkbox.setToolTip("" if available else "Input raster does not expose all required bands for this index.")

    def _update_source_mode(self):
        self._apply_source_visibility()
        self._refresh_project_layers()

    def _apply_source_visibility(self):
        project_mode = self.source_mode.currentText() == "Use layers from current QGIS project"
        if hasattr(self, "project_multi_layer"):
            self.project_multi_layer.setVisible(project_mode)
            self.multi_path.setVisible(not project_mode)
        if hasattr(self, "single_group"):
            for combo in self._single_layer_combos.values():
                combo.setVisible(project_mode)
            for edit in self._band_file_edits.values():
                edit.setVisible(not project_mode)

    def _update_sensor_defaults(self):
        sensor = self.sensor.currentText()
        defaults = SENSOR_STACKS[sensor]
        if not self._busy:
            selected = self.project_multi_layer.currentData() if hasattr(self, "project_multi_layer") else None
            use_detected = bool(selected) and self.source_mode.currentText() == "Use layers from current QGIS project"
            if not use_detected:
                for key, spin in self._band_spins.items():
                    spin.setValue(defaults.get(key, 0))
        if sensor == "Sentinel-2 L2A":
            self.resolution.setValue(20)
            self.scaling.setCurrentText("Automatic by sensor")
        elif sensor.startswith("Landsat"):
            self.resolution.setValue(30)
            self.scaling.setCurrentText("Automatic by sensor")
        elif sensor == "UAV / Aerial RGB":
            self.resolution.setValue(0.10)
            self.scaling.setCurrentText("Raw DN / custom scale")
            self.custom_scale.setValue(255.0)
        else:
            self.resolution.setValue(0.10)
            self.scaling.setCurrentText("Raw DN / custom scale")
            self.custom_scale.setValue(10000.0)
        if sensor.startswith("Landsat"):
            self.scaling.setCurrentText("Automatic by sensor")
            self.index_checks["NDRE"].setChecked(False)
            self.index_checks["NDRE"].setEnabled(False)
            self.index_checks["NDRE"].setToolTip("Landsat 8/9 has no red-edge band; NDRE requires Sentinel-2.")
        else:
            self.index_checks["NDRE"].setEnabled(True)
            self.index_checks["NDRE"].setToolTip("")
        if sensor == "UAV / Aerial RGB":
            self.multi_info.setText("UAV RGB orthomosaic selected. Default channel order assumes Band 1=Red, Band 2=Green, Band 3=Blue; verify metadata. RGB-only imagery cannot produce NDVI/EVI/NDMI/BSI/NDRE/NBR/FVC.")
        elif sensor == "UAV / Aerial Multispectral":
            self.multi_info.setText("UAV multispectral selected. Map each available band from the orthomosaic metadata; do not assume a universal band order.")
        selected_layer = self.project_multi_layer.currentData() if hasattr(self, "project_multi_layer") else None
        if selected_layer:
            self._update_index_availability(int(selected_layer.get("count", 0)))
        else:
            self._update_index_availability(max([spin.value() for spin in self._band_spins.values()] + [0]))

    def _update_input_mode(self):
        multi = self.input_mode.currentText() == "Multiband raster"
        self.multi_group.setVisible(multi)
        self.single_group.setVisible(not multi)
        self._apply_source_visibility()

    def _on_progress(self, value):
        self.progress.setValue(int(value))

    def _browse_multiband(self):
        path, _ = QFileDialog.getOpenFileName(self, "Select multiband raster", "", "Raster (*.tif *.tiff *.img);;All files (*.*)")
        if not path: return
        self.multi_path.setText(path)
        try:
            info = inspect_raster(path)
            self.multi_info.setText("{} bands | {} × {} pixels | {}. Confirm that band order matches the selected sensor mapping.".format(info["bands"],info["width"],info["height"],info["driver"]))
            for spin in self._band_spins.values():
                spin.setMaximum(max(1, info["bands"]))
            self._apply_band_detection(path, info["bands"])
            self.multi_info.setText(self.multi_info.text() + " | {} bands, {} x {} px, {}{}.".format(
                info["bands"], info["width"], info["height"], info["crs_name"] or "no CRS",
                " (geographic -> auto UTM)" if info["is_geographic"] else ""))
        except Exception as exc:
            QMessageBox.warning(self, "GeoMine", str(exc))

    def _browse_single(self, key):
        path, _ = QFileDialog.getOpenFileName(self, "Select {} raster".format(key), "", "Raster (*.tif *.tiff *.img);;All files (*.*)")
        if path: self._band_file_edits[key].setText(path)

    def _browse_output(self):
        path = QFileDialog.getExistingDirectory(self, "Select output folder", self.output_dir.text() or "")
        if path: self.output_dir.setText(path)

    def _run(self):
        selected = [name for name, cb in self.index_checks.items() if cb.isChecked()]
        if not selected:
            QMessageBox.warning(self, "GeoMine", "Select at least one spectral index.")
            return
        outdir = self.output_dir.text().strip()
        if not outdir:
            QMessageBox.warning(self, "GeoMine", "Select an output folder.")
            return
        mode = self.input_mode.currentText()
        project_mode = self.source_mode.currentText() == "Use layers from current QGIS project"
        multiband = None
        if mode == "Multiband raster":
            if project_mode:
                selected_layer = self.project_multi_layer.currentData()
                multiband = selected_layer.get("source") if selected_layer else None
            else:
                multiband = self.multi_path.text().strip()
        band_numbers = {k: v.value() for k,v in self._band_spins.items() if v.value() > 0}
        single_paths = {}
        if mode == "Separate single-band rasters":
            for key, combo in self._single_layer_combos.items():
                if project_mode:
                    item = combo.currentData()
                    if item: single_paths[key] = item.get("source")
                else:
                    path = self._band_file_edits[key].text().strip()
                    if path: single_paths[key] = path
        if mode == "Multiband raster" and not multiband:
            QMessageBox.warning(self, "GeoMine", "Select a multiband raster from the current QGIS project or choose Browse files from disk.")
            return
        if mode == "Separate single-band rasters":
            needed = sorted(set(b for idx in selected for b in INDEX_CATALOG[idx]["bands"]))
            missing = [key for key in needed if key not in single_paths]
            if missing:
                QMessageBox.warning(self, "GeoMine", "Select project raster layer(s) for: " + ", ".join(missing))
                return
        self.run_button.setEnabled(False)
        self.progress.setValue(0)
        settings = dict(
            input_mode=mode, sensor=self.sensor.currentText(), selected_indices=selected, output_dir=outdir,
            multiband_path=multiband, band_numbers=band_numbers, single_band_paths=single_paths,
            scaling_mode=self.scaling.currentText(), savi_l=self.savi_l.value(), ndvi_soil=self.ndvi_soil.value(),
            ndvi_vegetation=self.ndvi_veg.value(), target_resolution=self.resolution.value(),
            custom_scale_factor=self.custom_scale.value())
        self._outdir = outdir

        def work(progress, _cancelled):
            return calculate_indices(progress_callback=progress, **settings)

        self._task = AnalysisTask("GeoMine spectral indices", work, self._on_done, self._on_error)
        self._task.progressChanged.connect(self._on_progress)
        QgsApplication.taskManager().addTask(self._task)

    def _finish(self):
        self._task = None
        self.run_button.setEnabled(True)

    def _on_error(self, message):
        self._finish()
        QMessageBox.critical(self, "GeoMine processing error", message)

    def closeEvent(self, event):
        if self._task is not None:
            QMessageBox.information(self, "GeoMine", "Processing is still running. Please wait until it finishes.")
            event.ignore()
            return
        super().closeEvent(event)

    def reject(self):
        if self._task is not None:
            return
        super().reject()

    def _on_done(self, result):
        outdir = self._outdir
        self._finish()
        added = []
        for name, path in result["outputs"].items():
            layer = QgsRasterLayer(path, "{} - {}".format(name, os.path.basename(path)))
            if not layer.isValid():
                continue
            # Index-specific continuous pseudocolour (cartographic defaults, not analytical classes).
            styled = apply_index_symbology(layer, name)
            layer.setCustomProperty("geomine/index", name)
            layer.setCustomProperty("geomine/symbology", "continuous-pseudocolor")
            display_range = get_index_display_range(name)
            if display_range:
                layer.setCustomProperty("geomine/display_range", "{:.3f},{:.3f}".format(*display_range))
            category = INDEX_CATALOG.get(name, {}).get("category", "Spectral Index")
            layer.setName("{} - {}".format(name, category))
            layer.triggerRepaint()
            QgsProject.instance().addMapLayer(layer)
            added.append(name + (" (pseudocolor)" if styled else ""))
        message = "Completed {} index(es): {}\nOutput folder: {}".format(len(added), ", ".join(added), outdir)
        if result.get("warnings"):
            message += "\n\nNotes:\n- " + "\n- ".join(result["warnings"])
        QMessageBox.information(self, "GeoMine", message)
