# GeoMine Intelligence

QGIS plugin for **monitoring and mapping mine reclamation / revegetation**. It turns satellite or UAV imagery plus field sample plots into block-level, auditable screening results: where vegetation recovered, which blocks lag, how reliable the data are, and which blocks need field follow-up.

> Results are **screening statistics** based on user-defined thresholds. They support, but do not replace, field verification or formal regulatory evaluation of reclamation success.

* QGIS 3.40 or newer (GDAL and NumPy ship with QGIS - nothing else to install)
* License: GPL-2.0-or-later
* Status: **experimental** (0.7.x). Developed and tested on QGIS 3.34 headless; see `docs/TESTING.md` for what still needs checking on 3.40 / 4.x and on Windows/macOS.
* Region independent. Scoring weights/thresholds are never hard-coded: you supply them (see *Scoring profiles*).

## Workflow

| Step | Tool (Processing Toolbox -> GeoMine Intelligence) | Purpose |
|---|---|---|
| 0 | Create reclamation block register | Empty polygon layer with standard attributes (planting year, planned ha, vegetation type, land status...) |
| 1 | Spectral indices *(dialog)* | NDVI, EVI, SAVI, NDMI, BSI, NDRE, NBR, FVC (Sentinel-2, Landsat 8/9) and VARI, GLI, ExG, TGI (UAV RGB) |
| 1 | Apply cloud / quality mask | Sentinel-2 SCL, Landsat QA_PIXEL or custom mask -> NoData |
| 1 | Temporal composite | Median / mean / max of several scenes + valid-observation count band |
| 2 | Change maps | Delta, cover transition (gain / loss / persistent) and trend rasters |
| 2 | Reclamation block analytics | Pixel statistics, quality flags, trend, target, status, priority, cohort summary, CSV + HTML report |
| 3 | Field plot assessment | Survival %, stems/ha, health, species richness, height per block from sample plots |
| 3 | Weighted block scoring | Combine all metrics with an editable JSON profile; HTML report |

Every tool is a Processing algorithm: usable from the toolbox, **batch**, Graphical Modeler and PyQGIS (`processing.run("geomine:reclamation_analytics", {...})`). The GeoMine toolbar button opens a dashboard that walks through the steps.

## Quick start (synthetic sample data)

1. Install the plugin; click the GeoMine icon -> **Load sample data**.
2. *Cloud / quality mask*: index = `NDVI monitoring 2025`, quality layer = `SCL 2025`.
3. *Reclamation block analytics*: blocks, baseline `NDVI baseline 2023`, monitoring = masked raster, ID field `block_id`, planting-year field `plant_year`, planned area `planned_ha`, monitoring year 2025.
4. *Field plot assessment* on that output with `field_plots` (match by `block_id`).
5. *Weighted block scoring* with the bundled **illustrative** profile.

The sample data are artificial (see `GeoMine_Intelligence/sample_data/README.txt`).

## Key output fields

`base_*` / `curr_*` (baseline / monitoring): `mean, med, std, p10, p90` index statistics, `cov` % of valid pixels at/above the pixel threshold, `npx` valid pixels, `vpct` valid % of block.

`gm_delta`, `gm_delta_med` change; `gm_trend` (Improving/Stable/Declining); `gm_target` (Meets/Below target); `gm_quality`; **`gm_status`** and **`gm_priority`** (OK, Monitor, Medium, High, Review); `gm_note`; `gm_area_ha`; `gm_lowcov_ha` (estimated area below the pixel threshold); `gm_age_yr`; `gm_real_pct` (mapped vs planned area).

`fp_*` field plots: `nplots, planted, alive, surv_pct, surv_sd, dens_ha, health_pct, species_n, height_m, class, flag`.
`sc_*` scoring: one score per component, `sc_final`, `sc_complete`, `sc_category`, `sc_pass`.

## Scoring profiles

Profiles are JSON files (`modules/profiles/`). `example_generic.json` is **illustrative only**. `template_country_matrix.json` is deliberately **incomplete**: fill in weights, bands and the minimum final score from the regulation or permit conditions that apply to you, and verify them against the official, current text. The tool refuses incomplete profiles and lists what is missing. See `docs/REGULATORY_NOTES.md`.

## Limitations (please read)

* Vegetation indices cannot measure survival, stem density, species or plant health. Use field plots (or UAV tree counting - planned) for those.
* High NDVI may come from grass/cover crops rather than planted trees; compare with planting records and field observations.
* Compare like with like: same index, similar season and sensor. Mask or composite cloudy scenes first.
* `gm_lowcov_ha` assumes valid pixels represent the whole block.
* Rasters must be file based and north-up. Pixel membership uses the pixel-centre rule, so a block smaller than a pixel has no pixels.
* The spectral engine currently enables GDAL exceptions process-wide (see `docs/RELEASE_CHECKLIST.md`).

## Development

```
python scripts/make_sample_data.py          # regenerate synthetic sample data
pytest -q tests                             # needs GDAL + NumPy; QGIS tests run when PyQGIS is available
python scripts/build_plugin_zip.py --dev    # installable test ZIP in dist/
python scripts/build_plugin_zip.py          # release ZIP (refuses placeholder metadata)
```

Contributions and issues are welcome; please include QGIS version, OS and a small data sample.
