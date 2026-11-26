"""QGIS-Plugin GeoLoader V1.0 (LB): Grundlagendaten Baden-Württemberg laden."""


def classFactory(iface):  # noqa: N802 (Name von QGIS vorgegeben)
    from .plugin import GeoLoaderPlugin
    return GeoLoaderPlugin(iface)
