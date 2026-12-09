"""Schreibt ein QGIS-Projekt (Ebenenbaum mit Gruppen und Symbolisierung) als ArcGIS-Pro-Layerdatei (.lyrx).

Die .lyrx ist eine JSON-Datei im Esri-CIM-Format. Sie enthält nur Darstellung und Verweise auf die Daten;
die Daten selbst bleiben im GeoPackage bzw. GeoTIFF (ArcGIS Pro liest GeoPackage direkt). In ArcGIS Pro die
.lyrx einfach in die Karte ziehen. Werden die Daten verschoben, in Pro die Datenquelle neu setzen.

Übertragen werden:
    Renderer   Einzelsymbol, Kategorien (ein Feld), Klassen (Regeln der Form "feld" >= a AND "feld" < b bzw.
               "feld" <= b AND "feld" > a), sonst das erste Symbol als Einzelsymbol
    Symbole    einfache Füllung (auch Schraffur), Umriss, Linie (auch gestrichelt), einfache Punktsymbole;
               Bildsymbole werden durch einfache Ersatzsymbole ersetzt
    Raster     DGM/DOM als Graustufen-Streckung Schwarz -> Weiß, Luftbild als RGB
Nicht übertragen: WMS-/XYZ-Layer (Luftbild-WMS, OpenStreetMap), Beschriftungen, Erfassungsformulare.
"""
import json
import math
import re
from pathlib import Path

from qgis.core import (
    Qgis,
    QgsLayerTreeGroup, QgsLayerTreeLayer, QgsMapLayer, QgsWkbTypes, QgsSingleSymbolRenderer,
    QgsCategorizedSymbolRenderer, QgsRuleBasedRenderer, QgsUnitTypes,
)
from qgis.PyQt.QtCore import Qt

MM_PT = 72 / 25.4  # Millimeter -> Punkt


# ---------------------------------------------------------------- Farben und Maße
def _farbe(c, opazitaet=1.0):
    return {"type": "CIMRGBColor", "values": [c.red(), c.green(), c.blue(),
                                              round(c.alphaF() * opazitaet * 100, 1)]}


def _pt(wert, einheit):
    try:
        if einheit == Qgis.RenderUnit.Points:
            return float(wert)
        if einheit == Qgis.RenderUnit.Pixels:
            return float(wert) * 0.75
        if einheit == Qgis.RenderUnit.MapUnits:
            return max(0.4, min(float(wert), 4.0))
    except Exception:
        pass
    return float(wert) * MM_PT  # Millimeter (Standard)


def _strich(farbe, breite_pt, stil=Qt.PenStyle.SolidLine):
    s = {"type": "CIMSolidStroke", "enable": True, "capStyle": "Round", "joinStyle": "Round",
         "lineStyle3D": "Strip", "miterLimit": 10, "width": round(max(breite_pt, 0.1), 2), "color": farbe}
    muster = {Qt.PenStyle.DashLine: [6, 3], Qt.PenStyle.DotLine: [1, 2], Qt.PenStyle.DashDotLine: [6, 2, 1, 2],
              Qt.PenStyle.DashDotDotLine: [6, 2, 1, 2, 1, 2]}.get(stil)
    if muster:
        s["effects"] = [{"type": "CIMGeometricEffectDashes", "dashTemplate": muster,
                         "lineDashEnding": "NoConstraint", "controlPointEnding": "NoConstraint"}]
    return s


def _ref(symbol):
    return {"type": "CIMSymbolReference", "symbol": symbol}


# ---------------------------------------------------------------- Symbole
def _flaeche(sym):
    schichten = []
    op = sym.opacity()
    for sl in sym.symbolLayers():
        t = sl.layerType()
        if t == "SimpleFill":
            stil = sl.brushStyle()
            if sl.strokeStyle() != Qt.PenStyle.NoPen:
                schichten.append(_strich(_farbe(sl.strokeColor(), op), _pt(sl.strokeWidth(), sl.strokeWidthUnit()),
                                         sl.strokeStyle()))
            if stil == Qt.BrushStyle.SolidPattern:
                schichten.append({"type": "CIMSolidFill", "enable": True, "color": _farbe(sl.color(), op)})
            elif stil != Qt.BrushStyle.NoBrush:
                winkel = {Qt.BrushStyle.BDiagPattern: [45], Qt.BrushStyle.FDiagPattern: [135], Qt.BrushStyle.HorPattern: [0], Qt.BrushStyle.VerPattern: [90],
                          Qt.BrushStyle.CrossPattern: [0, 90], Qt.BrushStyle.DiagCrossPattern: [45, 135]}.get(stil, [45])
                for w in winkel:
                    schichten.append({"type": "CIMHatchFill", "enable": True, "rotation": w, "separation": 5,
                                      "lineSymbol": {"type": "CIMLineSymbol", "symbolLayers": [
                                          _strich(_farbe(sl.color(), op), 0.7)]}})
        elif t in ("SimpleLine",):
            schichten.append(_strich(_farbe(sl.color(), op), _pt(sl.width(), sl.widthUnit()), sl.penStyle()))
        elif t in ("RasterFill", "SVGFill", "LinePatternFill", "PointPatternFill"):
            schichten.append({"type": "CIMSolidFill", "enable": True, "color": _farbe(sl.color(), op * 0.5)})
    if not schichten:
        schichten = [_strich({"type": "CIMRGBColor", "values": [110, 110, 110, 100]}, 0.7)]
    return {"type": "CIMPolygonSymbol", "symbolLayers": schichten}


def _linie(sym):
    schichten = []
    op = sym.opacity()
    for sl in sym.symbolLayers():
        if sl.layerType() == "SimpleLine":
            schichten.append(_strich(_farbe(sl.color(), op), _pt(sl.width(), sl.widthUnit()), sl.penStyle()))
    if not schichten:
        schichten = [_strich(_farbe(sym.color(), op), 1)]
    return {"type": "CIMLineSymbol", "symbolLayers": schichten}


def _form(name, r=2.0, n=24):
    if name in ("square", "Square"):
        pts = [[-r, -r], [-r, r], [r, r], [r, -r], [-r, -r]]
    elif name in ("diamond", "Diamond"):
        pts = [[0, -r], [-r, 0], [0, r], [r, 0], [0, -r]]
    elif name in ("triangle", "Triangle", "equilateral_triangle", "EquilateralTriangle"):
        pts = [[-r, -r * 0.8], [0, r], [r, -r * 0.8], [-r, -r * 0.8]]
    else:  # Kreis
        pts = [[round(r * math.cos(2 * math.pi * i / n), 4), round(r * math.sin(2 * math.pi * i / n), 4)]
               for i in range(n + 1)]
    return {"rings": [pts]}


def _punkt_ersatz():
    from qgis.core import QgsMarkerSymbol
    return _punkt(QgsMarkerSymbol.createSimple({"name": "circle", "color": "200,0,0", "size": "2"}))


def _punkt(sym):
    op = sym.opacity()
    sl = sym.symbolLayer(0) if sym.symbolLayerCount() else None
    if sl is not None and sl.layerType() == "SimpleMarker":
        try:
            form = sl.encodeShape(sl.shape())
        except Exception:
            form = "circle"
        farbe, rand = _farbe(sl.color(), op), _farbe(sl.strokeColor(), op)
        groesse = _pt(sl.size(), sl.sizeUnit())
    else:
        form, groesse = "circle", 6
        farbe = _farbe(sym.color(), op) if sl is not None else {"type": "CIMRGBColor", "values": [200, 0, 0, 100]}
        rand = {"type": "CIMRGBColor", "values": [0, 0, 0, 100]}
    grafik = {"type": "CIMMarkerGraphic", "geometry": _form(form),
              "symbol": {"type": "CIMPolygonSymbol", "symbolLayers": [
                  _strich(rand, 0.5), {"type": "CIMSolidFill", "enable": True, "color": farbe}]}}
    marker = {"type": "CIMVectorMarker", "enable": True, "anchorPointUnits": "Relative",
              "dominantSizeAxis3D": "Y", "size": round(max(groesse, 2), 2), "billboardMode3D": "FaceNearPlane",
              "frame": {"xmin": -2, "ymin": -2, "xmax": 2, "ymax": 2}, "markerGraphics": [grafik],
              "scaleSymbolsProportionally": True, "respectFrame": True}
    return {"type": "CIMPointSymbol", "symbolLayers": [marker], "haloSize": 1, "scaleX": 1,
            "angleAlignment": "Display"}


def symbol(sym, geomtyp):
    if sym is None:  # Ersatz: grauer Umriss / graue Linie / roter Punkt
        grau = {"type": "CIMRGBColor", "values": [110, 110, 110, 100]}
        if geomtyp == Qgis.GeometryType.Polygon:
            return {"type": "CIMPolygonSymbol", "symbolLayers": [_strich(grau, 0.7)]}
        if geomtyp == Qgis.GeometryType.Line:
            return {"type": "CIMLineSymbol", "symbolLayers": [_strich(grau, 1)]}
        return _punkt_ersatz()
    if geomtyp == Qgis.GeometryType.Polygon:
        return _flaeche(sym)
    if geomtyp == Qgis.GeometryType.Line:
        return _linie(sym)
    return _punkt(sym)


# ---------------------------------------------------------------- Renderer
_REGEL = [
    re.compile(r'^\s*"(?P<f>[^"]+)"\s*>=\s*(?P<a>[-\d.]+)\s+AND\s+"(?P=f)"\s*<\s*(?P<b>[-\d.]+)\s*$', re.I),
    re.compile(r'^\s*"(?P<f>[^"]+)"\s*<=\s*(?P<b>[-\d.]+)(\s+AND\s+"(?P=f)"\s*>\s*(?P<a>[-\d.]+))?\s*$', re.I),
]


def _feld_ok(vl, name):
    return name in vl.fields().names()


def renderer(vl):
    r = vl.renderer()
    g = vl.geometryType()
    if isinstance(r, QgsCategorizedSymbolRenderer) and _feld_ok(vl, r.classAttribute()):
        klassen, standard, std_label = [], None, "<alle anderen Werte>"
        for k in r.categories():
            if k.value() in ("", None):
                standard, std_label = symbol(k.symbol(), g), k.label() or std_label
                continue
            klassen.append({"type": "CIMUniqueValueClass", "label": k.label() or str(k.value()), "patch": "Default",
                            "symbol": _ref(symbol(k.symbol(), g)), "visible": k.renderState(),
                            "values": [{"type": "CIMUniqueValue", "fieldValues": [str(k.value())]}]})
        d = {"type": "CIMUniqueValueRenderer", "fields": [r.classAttribute()],
             "groups": [{"type": "CIMUniqueValueGroup", "classes": klassen, "heading": r.classAttribute()}],
             "polygonSymbolColorTarget": "Fill", "useDefaultSymbol": standard is not None,
             "defaultLabel": std_label}
        if standard is not None:
            d["defaultSymbol"] = _ref(standard)
        return d
    if isinstance(r, QgsRuleBasedRenderer):
        regeln = r.rootRule().children()
        stufen, feld, standard, std_label = [], None, None, "keine Bewertung"
        for regel in regeln:
            if regel.isElse() or not regel.filterExpression():
                standard, std_label = symbol(regel.symbol(), g), regel.label() or std_label
                continue
            m = next((p.match(regel.filterExpression()) for p in _REGEL if p.match(regel.filterExpression())), None)
            if not m or (feld and m.group("f") != feld):
                stufen = None
                break
            feld = m.group("f")
            b = float(m.group("b"))
            # QGIS-Regel "< b": Obergrenze knapp unter b, damit z. B. 1,5 in die nächste Klasse fällt
            ober = b - 1e-6 if "<=" not in regel.filterExpression() else b
            unter = m.groupdict().get("a")
            stufen.append((ober, None if unter is None else float(unter), regel.label(), symbol(regel.symbol(), g)))
        if stufen and feld and _feld_ok(vl, feld):
            stufen.sort(key=lambda x: x[0])
            d = {"type": "CIMClassBreaksRenderer", "barrierWeight": "High", "classBreakType": "GraduatedColor",
                 "classificationMethod": "Manual", "field": feld, "heading": feld,
                 "minimumBreak": stufen[0][1] if stufen[0][1] is not None else stufen[0][0] - 1,
                 "numberFormat": {"type": "CIMNumericFormat", "alignmentOption": "esriAlignRight",
                                  "alignmentWidth": 0, "roundingOption": "esriRoundNumberOfDecimals",
                                  "roundingValue": 2},
                 "showInAscendingOrder": True, "polygonSymbolColorTarget": "Fill", "normalizationType": "Nothing",
                 "breaks": [{"type": "CIMClassBreak", "label": lab, "patch": "Default", "symbol": _ref(s),
                             "upperBound": ober} for ober, _, lab, s in stufen],
                 "useDefaultSymbol": standard is not None, "defaultLabel": std_label}
            if standard is not None:
                d["defaultSymbol"] = _ref(standard)
            return d
        erstes = next((x.symbol() for x in regeln if x.symbol()), None)
        return {"type": "CIMSimpleRenderer", "patch": "Default", "symbol": _ref(symbol(erstes, g))}
    sym = None
    if isinstance(r, QgsSingleSymbolRenderer):
        sym = r.symbol()
    else:
        try:
            from qgis.core import QgsRenderContext
            syms = r.symbols(QgsRenderContext())
            sym = syms[0] if syms else None
        except Exception:
            sym = None
    return {"type": "CIMSimpleRenderer", "patch": "Default", "symbol": _ref(symbol(sym, g))}


# ---------------------------------------------------------------- Layer
def _vektor(vl, uri, sichtbar):
    teile = vl.source().split("|")
    pfad = str(Path(teile[0]).resolve())
    tabelle = next((t.split("=", 1)[1] for t in teile[1:] if t.startswith("layername=")), Path(pfad).stem)
    if pfad.lower().endswith(".shp"):  # Shapefile: Ordner als Arbeitsbereich, Datei als Datensatz
        verbindung = {"type": "CIMStandardDataConnection", "workspaceConnectionString":
                      f"DATABASE={Path(pfad).parent}", "workspaceFactory": "Shapefile",
                      "dataset": Path(pfad).name, "datasetType": "esriDTFeatureClass"}
    else:  # GeoPackage
        verbindung = {"type": "CIMStandardDataConnection",
                      "workspaceConnectionString": f"AUTHENTICATION_MODE=OSA;DATABASE={pfad}",
                      "workspaceFactory": "Sql", "dataset": f"main.{tabelle}",
                      "datasetType": "esriDTFeatureClass"}
    return {
        "type": "CIMFeatureLayer", "name": vl.name(), "uRI": uri, "useSourceMetadata": True,
        "description": vl.name(), "layerType": "Operational", "showLegends": True, "visibility": sichtbar,
        "displayCacheType": "Permanent", "maxDisplayCacheAge": 5, "showPopups": True, "serviceLayerID": -1,
        "refreshRate": -1, "refreshRateUnit": "esriTimeUnitsSeconds", "autoGenerateFeatureTemplates": True,
        "featureElevationExpression": "0", "htmlPopupEnabled": True, "selectable": True,
        "featureCacheType": "Session", "scaleSymbols": True, "snappable": True,
        "transparency": round((1 - vl.opacity()) * 100),
        "attribution": vl.attribution() or "",
        "featureTable": {
            "type": "CIMFeatureTable", "editable": True, "displayField": vl.fields().names()[0]
            if vl.fields().count() else "",
            "dataConnection": verbindung,
            "studyAreaSpatialRel": "esriSpatialRelUndefined", "searchOrder": "esriSearchOrderSpatial"},
        "renderer": renderer(vl),
    }


def _graurampe():
    return {"type": "CIMLinearContinuousColorRamp", "colorSpace": {"type": "CIMICCColorSpace", "url": "Default RGB"},
            "fromColor": {"type": "CIMRGBColor", "values": [0, 0, 0, 100]},
            "toColor": {"type": "CIMRGBColor", "values": [255, 255, 255, 100]}}


def _raster(rl, uri, sichtbar):
    pfad = Path(rl.source()).resolve()
    if rl.bandCount() >= 3:
        farbe = {"type": "CIMRasterRGBColorizer", "resamplingType": "NearestNeighbor", "noDataColor":
                 {"type": "CIMRGBColor", "values": [255, 255, 255, 0]}, "redBandIndex": 0, "greenBandIndex": 1,
                 "blueBandIndex": 2, "stretchType": "None", "displayBackgroundValue": False,
                 "backgroundColor": {"type": "CIMRGBColor", "values": [0, 0, 0, 0]}, "useRGBBands": True}
    else:
        farbe = {"type": "CIMRasterStretchColorizer", "resamplingType": "Bilinear", "noDataColor":
                 {"type": "CIMRGBColor", "values": [255, 255, 255, 0]}, "backgroundColor":
                 {"type": "CIMRGBColor", "values": [0, 0, 0, 0]}, "colorRamp": _graurampe(),
                 "stretchType": "MinimumMaximum", "bandIndex": 0, "standardDeviationParam": 2,
                 "gammaStretch": False, "computeGamma": False}
    return {
        "type": "CIMRasterLayer", "name": rl.name(), "uRI": uri, "useSourceMetadata": True,
        "layerType": "Operational", "showLegends": True, "visibility": sichtbar, "displayCacheType": "Permanent",
        "maxDisplayCacheAge": 5, "showPopups": True, "serviceLayerID": -1, "refreshRate": -1,
        "refreshRateUnit": "esriTimeUnitsSeconds", "transparency": round((1 - rl.opacity()) * 100),
        "attribution": rl.attribution() or "",
        "dataConnection": {"type": "CIMStandardDataConnection",
                           "workspaceConnectionString": f"DATABASE={pfad.parent}", "workspaceFactory": "Raster",
                           "dataset": pfad.name, "datasetType": "esriDTAny"},
        "colorizer": farbe,
    }


def lyrx_schreiben(projekt, ziel):
    """Ebenenbaum des QGIS-Projekts als .lyrx speichern. Rückgabe: (Anzahl Layer, übersprungene Layer)."""
    definitionen, oben, ausgelassen = [], [], []
    zaehler = [0]

    def neue_uri(name):
        zaehler[0] += 1
        return f"CIMPATH=lyrx/{zaehler[0]:03d}_{re.sub(r'[^0-9A-Za-z]+', '_', name)[:40].lower()}.xml"

    def knoten(n, eltern_sichtbar=True):
        if isinstance(n, QgsLayerTreeGroup):
            kinder = [k for k in (knoten(c) for c in n.children()) if k]
            if not kinder:
                return None
            uri = neue_uri(n.name())
            definitionen.append({"type": "CIMGroupLayer", "name": n.name(), "uRI": uri, "layerType": "Operational",
                                 "showLegends": True, "visibility": n.itemVisibilityChecked(),
                                 "expanded": n.isExpanded(), "layers": kinder})
            return uri
        if isinstance(n, QgsLayerTreeLayer) and n.layer() is not None:
            lyr = n.layer()
            uri = neue_uri(lyr.name())
            try:
                if lyr.type() == Qgis.LayerType.Vector and lyr.providerType() == "ogr" and lyr.isSpatial():
                    definitionen.append(_vektor(lyr, uri, n.itemVisibilityChecked()))
                    return uri
                if lyr.type() == Qgis.LayerType.Raster and lyr.providerType() == "gdal":
                    definitionen.append(_raster(lyr, uri, n.itemVisibilityChecked()))
                    return uri
            except Exception as e:
                ausgelassen.append(f"{lyr.name()} ({e})")
                return None
            ausgelassen.append(lyr.name())
        return None

    for c in projekt.layerTreeRoot().children():
        u = knoten(c)
        if u:
            oben.append(u)
    dok = {"type": "CIMLayerDocument", "version": "2.9.0", "build": 32739, "layers": oben,
           "layerDefinitions": definitionen}
    Path(ziel).write_text(json.dumps(dok, ensure_ascii=False, indent=1), encoding="utf-8")
    return sum(1 for d in definitionen if d["type"] != "CIMGroupLayer"), ausgelassen
