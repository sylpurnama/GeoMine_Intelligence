"""Spectral index definitions and sensor band mappings for GeoMine v0.3."""
INDEX_CATALOG = {
    "NDVI": {
        "category": "Vegetation Condition",
        "formula": "(NIR - RED) / (NIR + RED)",
        "bands": ["NIR", "RED"],
        "description": "Normalized Difference Vegetation Index"
    },
    "EVI": {
        "category": "Vegetation Condition",
        "formula": "2.5 * (NIR - RED) / (NIR + 6*RED - 7.5*BLUE + 1)",
        "bands": ["NIR", "RED", "BLUE"],
        "description": "Enhanced Vegetation Index"
    },
    "SAVI": {
        "category": "Vegetation Condition",
        "formula": "((NIR - RED) / (NIR + RED + L)) * (1 + L)",
        "bands": ["NIR", "RED"],
        "description": "Soil Adjusted Vegetation Index"
    },
    "NDMI": {
        "category": "Moisture Condition",
        "formula": "(NIR - SWIR1) / (NIR + SWIR1)",
        "bands": ["NIR", "SWIR1"],
        "description": "Normalized Difference Moisture Index"
    },
    "BSI": {
        "category": "Surface Disturbance",
        "formula": "((SWIR1 + RED) - (NIR + BLUE)) / ((SWIR1 + RED) + (NIR + BLUE))",
        "bands": ["SWIR1", "RED", "NIR", "BLUE"],
        "description": "Bare Soil Index"
    },
    "NDRE": {
        "category": "Vegetation Condition",
        "formula": "(NIR - RED_EDGE) / (NIR + RED_EDGE)",
        "bands": ["NIR_NARROW", "RED_EDGE"],
        "description": "Normalized Difference Red Edge Index"
    },
    "NBR": {
        "category": "Surface Disturbance",
        "formula": "(NIR - SWIR2) / (NIR + SWIR2)",
        "bands": ["NIR", "SWIR2"],
        "description": "Normalized Burn Ratio"
    },
    "FVC": {
        "category": "Vegetation Cover",
        "formula": "((NDVI - NDVI_SOIL) / (NDVI_VEG - NDVI_SOIL))",
        "bands": ["NIR", "RED"],
        "description": "Fractional Vegetation Cover"
    },
    "VARI": {
        "category": "UAV RGB Vegetation",
        "formula": "(GREEN - RED) / (GREEN + RED - BLUE)",
        "bands": ["GREEN", "RED", "BLUE"],
        "description": "Visible Atmospherically Resistant Index"
    },
    "GLI": {
        "category": "UAV RGB Vegetation",
        "formula": "(2*GREEN - RED - BLUE) / (2*GREEN + RED + BLUE)",
        "bands": ["GREEN", "RED", "BLUE"],
        "description": "Green Leaf Index"
    },
    "ExG": {
        "category": "UAV RGB Vegetation",
        "formula": "2*GREEN - RED - BLUE",
        "bands": ["GREEN", "RED", "BLUE"],
        "description": "Excess Green Index"
    },
    "TGI": {
        "category": "UAV RGB Vegetation",
        "formula": "GREEN - 0.39*RED - 0.61*BLUE",
        "bands": ["GREEN", "RED", "BLUE"],
        "description": "Triangular Greenness Index"
    }
}

# Canonical band-stack order used only when the user chooses a multiband raster
# and confirms that its band order matches this convention.
SENSOR_STACKS = {
    "Sentinel-2 L2A": {
        "BLUE": 1, "GREEN": 2, "RED": 3, "RED_EDGE": 4,
        "NIR": 5, "NIR_NARROW": 6, "SWIR1": 7, "SWIR2": 8
    },
    "Landsat 8/9 Collection 2 Level-2": {
        "BLUE": 1, "GREEN": 2, "RED": 3, "NIR": 4,
        "SWIR1": 5, "SWIR2": 6
    },
    "UAV / Aerial RGB": {"BLUE": 3, "GREEN": 2, "RED": 1},
    "UAV / Aerial Multispectral": {}
}

# Native source bands; users can select separate files by these band names.
SENSOR_NATIVE_BANDS = {
    "Sentinel-2 L2A": {
        "BLUE": "B2", "GREEN": "B3", "RED": "B4", "RED_EDGE": "B5",
        "NIR": "B8", "NIR_NARROW": "B8A", "SWIR1": "B11", "SWIR2": "B12"
    },
    "Landsat 8/9 Collection 2 Level-2": {
        "BLUE": "SR_B2", "GREEN": "SR_B3", "RED": "SR_B4",
        "NIR": "SR_B5", "SWIR1": "SR_B6", "SWIR2": "SR_B7"
    }
}
