# GeoMine Intelligence

**GeoMine Intelligence** is an open-source QGIS plugin for monitoring and mapping mine reclamation, revegetation, and environmental conditions.

It integrates satellite and UAV imagery with field sample plot data to produce block-level screening results, helping users identify vegetation changes, assess reclamation indicators, evaluate data quality, and prioritize areas for field verification.

> **Important:** Results are screening statistics based on user-defined thresholds. They support, but do not replace, field verification or formal regulatory evaluation of reclamation success.

## System Requirements

- QGIS 3.40 or newer.
- GDAL and NumPy available through the QGIS environment.
- License: GPL-2.0-or-later.
- Scoring thresholds and weights are configurable by users and are not hard-coded to a particular country or regulation.

## Workflow

| Step | Tool | Purpose |
|---|---|---|
| 0 | Create reclamation block register | Create a polygon layer with standard reclamation attributes. |
| 1 | Spectral indices | Calculate vegetation and surface indices from supported satellite and UAV imagery. |
| 1 | Apply cloud / quality mask | Apply Sentinel-2 SCL, Landsat QA_PIXEL, or custom quality masks. |
| 1 | Temporal composite | Generate median, mean, or maximum composites and valid-observation counts. |
| 2 | Change maps | Generate change, cover transition, and trend rasters. |
| 2 | Reclamation block analytics | Calculate pixel statistics, quality flags, trends, target attainment, status, and priorities. |
| 3 | Field plot assessment | Aggregate survival, stem density, health, species richness, and height measurements by block. |
| 3 | Weighted block scoring | Combine available metrics using an editable JSON scoring profile. |

Processing algorithms are designed for use through the QGIS Processing Toolbox, including batch processing, Graphical Modeler, and PyQGIS workflows where supported.

The GeoMine toolbar provides access to the plugin dashboard.

## Quick Start

GeoMine includes synthetic sample data for testing.

1. Install and activate GeoMine Intelligence.
2. Open the GeoMine interface and select **Load sample data**.
3. Apply the cloud / quality mask using the supplied NDVI monitoring raster and SCL quality layer.
4. Run Reclamation Block Analytics using the supplied reclamation blocks, baseline raster, and monitoring raster.
5. Run Field Plot Assessment using the supplied field plot dataset.
6. Run Weighted Block Scoring using the illustrative scoring profile.

The bundled sample data are artificial and are intended for demonstration and testing, not actual reclamation evaluation.

## Key Output Fields

### Reclamation analytics

- `base_*` / `curr_*`: Baseline and monitoring pixel statistics.
- `gm_delta`, `gm_delta_med`: Change statistics.
- `gm_trend`: Vegetation or surface indicator trend.
- `gm_target`: Target attainment based on configured thresholds.
- `gm_quality`: Data quality information.
- `gm_status`, `gm_priority`: Screening status and follow-up priority.
- `gm_note`: Assessment notes.
- `gm_area_ha`: Block area.
- `gm_lowcov_ha`: Estimated area below the configured pixel threshold.
- `gm_age_yr`: Reclamation age.
- `gm_real_pct`: Mapped versus planned area percentage.

### Field plot assessment

Fields prefixed with `fp_` include plot counts, planted and surviving plants, survival percentage, density, plant health, species richness, and height information.

### Weighted scoring

Fields prefixed with `sc_` contain component scores, final score, completeness, category, and pass indicators.

## Scoring Profiles

Scoring profiles are configurable JSON files.

Bundled profiles are illustrative examples or templates. They must not be interpreted as official regulatory standards.

Users are responsible for defining and verifying thresholds, weights, scoring bands, and minimum scores against applicable regulations and permit requirements.

Incomplete scoring profiles should be completed before being used for assessment.

## Limitations

- Vegetation indices cannot independently measure plant survival, stem density, species composition, or plant health. Field plots or other suitable field measurements are required.
- High NDVI values may represent grass or cover crops rather than planted trees.
- Compare similar seasons, sensors, and index configurations when evaluating temporal changes.
- Cloudy scenes should be masked or composited before interpretation.
- Estimated low-coverage area depends on the representativeness of valid pixels.
- Raster processing has data and grid requirements; consult the plugin interface and processing feedback for applicable constraints.
- Pixel-based statistics may differ from vector area calculations because of rasterization and pixel membership rules.
- Remote-sensing results are screening indicators and do not independently establish ecological reclamation success or regulatory compliance.

## Development and Contributions

Contributions, bug reports, and suggestions are welcome.

Please include the following when reporting an issue:

- QGIS version.
- Operating system.
- GeoMine Intelligence version.
- Processing algorithm and steps involved.
- Error messages or logs.
- A small sample dataset where possible.

Report issues through the project's GitHub issue tracker:

https://github.com/sylpurnama/GeoMine_Intelligence/issues

## License

GeoMine Intelligence is distributed under the GNU General Public License v2.0 or later (GPL-2.0-or-later).
