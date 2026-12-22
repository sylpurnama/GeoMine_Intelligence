# -*- coding: utf-8 -*-
def classFactory(iface):
    from .plugin import GeoMineIntelligence
    return GeoMineIntelligence(iface)
