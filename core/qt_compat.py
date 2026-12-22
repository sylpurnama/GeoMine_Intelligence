# -*- coding: utf-8 -*-
"""Small helpers that keep the plugin working on QGIS 3.40 (Qt5) and QGIS 4 (Qt6)."""
from qgis.PyQt.QtCore import QCoreApplication, QMetaType, QVariant
from qgis.core import QgsField

_META = {"double": "Double", "int": "Int", "string": "QString"}
_VARIANT = {"double": "Double", "int": "Int", "string": "String"}


def tr(text):
    """Translate a user-visible string (context 'GeoMine')."""
    return QCoreApplication.translate("GeoMine", text)


def make_field(name, kind):
    """Create a QgsField of kind 'double', 'int' or 'string'.

    QGIS >= 3.38 accepts QMetaType.Type; older builds need QVariant.Type.
    """
    try:
        return QgsField(name, getattr(QMetaType.Type, _META[kind]))
    except (TypeError, AttributeError):
        return QgsField(name, getattr(QVariant, _VARIANT[kind]))
