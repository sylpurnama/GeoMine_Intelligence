GeoMine Intelligence - SYNTHETIC sample data (CRS EPSG:32650)
These files are artificial and only demonstrate the workflow. They are not real observations.

blocks.gpkg       6 reclamation blocks (B05 small and declining; B06 has 4 pixels and no plots -> 'Insufficient data')
ndvi_2023.tif     baseline NDVI (20 m)
ndvi_2025.tif     monitoring NDVI; cloud-affected part of B03 has artificially low NDVI
scl_2025.tif      Sentinel-2 style scene classification for 2025 (9 = cloud, 3 = shadow)
field_plots.gpkg  field sample plots (points)   |  field_plots.csv same table without geometry

Suggested run: Mask 2025 NDVI with scl_2025 -> Change maps -> Block analytics -> Field plots -> Scoring.
