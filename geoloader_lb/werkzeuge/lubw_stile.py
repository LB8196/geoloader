"""Darstellung der LUBW-Layer wie im LUBW-Kartenviewer (Daten- und Kartendienst / UDO).

Die Farben werden nicht geraten, sondern aus dem ArcGIS-REST-Dienst der LUBW gelesen, der auch die WFS-Dienste
bereitstellt:  https://rips-gdi.lubw.baden-wuerttemberg.de/arcgis/rest/services/wfs/<Dienst>/MapServer/<id>?f=json
Feld "drawingInfo" = Darstellung des Dienstes (Renderer, Füllung, Schraffur, Umriss, Transparenz).

Die gelesenen Stile werden in <Arbeitsordner>\\Stile\\lubw_stile.json zwischengespeichert. Ist der Dienst nicht erreichbar,
werden diese Datei bzw. die unten hinterlegten Werte (Stand 11.11.2026 aus dem Dienst gelesen) verwendet.

Umgesetzt werden die ArcGIS-Renderer simple, uniqueValue und classBreaks mit den Symbolen esriSFS (Fläche,
auch Schraffur), esriSLS (Linie), esriSMS (Punkt), esriPMS/esriPFS (Bildsymbole, eingebettet).
"""
import json
import os
import urllib.parse
import urllib.request
from pathlib import Path

from qgis.core import (
    Qgis,
    QgsFillSymbol, QgsLineSymbol, QgsMarkerSymbol, QgsSingleSymbolRenderer, QgsCategorizedSymbolRenderer,
    QgsRendererCategory, QgsRuleBasedRenderer, QgsWkbTypes, QgsRasterMarkerSymbolLayer, QgsRasterFillSymbolLayer,
    QgsUnitTypes,
)

REST = "https://rips-gdi.lubw.baden-wuerttemberg.de/arcgis/rest/services/wfs/{}/MapServer"
_OFFLINE = []  # nach dem ersten Verbindungsfehler nicht weiter versuchen
# Arbeitsordner des Plugins (Einstellungen, Stile, Cache, Projekte); setzt das QGIS-Plugin über LPBW_DATEN
DATEN = Path(os.environ.get("LPBW_DATEN") or (Path.home() / "GeoLoader_LB"))
CACHE_DATEI = DATEN / "Stile" / "lubw_stile.json"

# Aus dem Dienst gelesen am 11.11.2026 (Rückfall, falls offline)
BEKANNT = {
    "Naturschutzgebiet": {"renderer": {"type": "simple", "symbol": {
        "type": "esriSFS", "style": "esriSFSSolid", "color": [255, 126, 115, 255],
        "outline": {"type": "esriSLS", "style": "esriSLSSolid", "color": [255, 0, 0, 255], "width": 1}}},
        "transparency": 40},
    "Landschaftsschutzgebiet": {"renderer": {"type": "simple", "symbol": {
        "type": "esriSFS", "style": "esriSFSSolid", "color": [114, 179, 80, 255],
        "outline": {"type": "esriSLS", "style": "esriSLSSolid", "color": [0, 130, 0, 255], "width": 1}}},
        "transparency": 30},
    "FFH_Gebiet": {"renderer": {"type": "simple", "symbol": {
        "type": "esriSFS", "style": "esriSFSBackwardDiagonal", "color": [0, 112, 255, 255],
        "outline": {"type": "esriSLS", "style": "esriSLSSolid", "color": [0, 112, 255, 255], "width": 1}}},
        "transparency": 0},
}

FUELL_STIL = {"esriSFSSolid": "solid", "esriSFSNull": "no", "esriSFSBackwardDiagonal": "b_diagonal",
              "esriSFSForwardDiagonal": "f_diagonal", "esriSFSCross": "cross", "esriSFSDiagonalCross": "diagonal_x",
              "esriSFSHorizontal": "horizontal", "esriSFSVertical": "vertical"}
LINIEN_STIL = {"esriSLSSolid": "solid", "esriSLSDash": "dash", "esriSLSDot": "dot", "esriSLSDashDot": "dash dot",
               "esriSLSDashDotDot": "dash dot dot", "esriSLSNull": "no"}
MARKER = {"esriSMSCircle": "circle", "esriSMSSquare": "square", "esriSMSDiamond": "diamond",
          "esriSMSCross": "cross", "esriSMSX": "cross2", "esriSMSTriangle": "triangle"}


def _farbe(c):
    if not c:
        return "0,0,0,0"
    r, g, b = c[:3]
    a = c[3] if len(c) > 3 else 255
    return f"{r},{g},{b},{a}"


def _hole_json(url, ua):
    with urllib.request.urlopen(urllib.request.Request(url, headers=ua), timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))


def _cache_lesen():
    try:
        return json.loads(CACHE_DATEI.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _cache_schreiben(daten):
    try:
        CACHE_DATEI.parent.mkdir(parents=True, exist_ok=True)
        CACHE_DATEI.write_text(json.dumps(daten, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        pass


def drawing_info(dienst, ua, typname=None):
    """drawingInfo des ersten Feature-Layers des Dienstes (bzw. des Layers mit dem Namen des WFS-Typs).
    Rückgabe (drawingInfo, Herkunft) oder (None, Grund)."""
    cache = _cache_lesen()
    try:
        if _OFFLINE:
            raise ConnectionError(_OFFLINE[0])
        basis = REST.format(urllib.parse.quote(dienst))
        info = _hole_json(basis + "?f=json", ua)
        layer = [l for l in info.get("layers", []) if not l.get("subLayerIds")]
        if typname:
            kurz = typname.split(":")[-1].lower()
            layer.sort(key=lambda l: 0 if l.get("name", "").lower() == kurz else 1)
        for l in layer:
            d = _hole_json(f"{basis}/{l['id']}?f=json", ua).get("drawingInfo")
            if d and d.get("renderer"):
                cache[dienst] = d
                _cache_schreiben(cache)
                return d, "LUBW-Dienst"
    except Exception as e:
        grund = f"Dienst nicht erreichbar ({str(e)[:80]})"
        if not _OFFLINE and not isinstance(e, (KeyError, ValueError)):
            _OFFLINE.append(str(e)[:80])
    else:
        grund = "keine Darstellung im Dienst"
    if dienst in cache:
        return cache[dienst], f"zwischengespeichert ({grund})"
    if dienst in BEKANNT:
        return BEKANNT[dienst], f"hinterlegt ({grund})"
    return None, grund


def _bild_pfad(sym):
    daten = sym.get("imageData")
    if not daten:
        return None
    return f"base64:{daten}"


def symbol(sym, geomtyp):
    """ArcGIS-JSON-Symbol -> QGIS-Symbol passend zum Geometrietyp."""
    sym = sym or {}
    t = sym.get("type", "")
    if geomtyp == Qgis.GeometryType.Polygon:
        umriss = sym.get("outline") or {}
        if t == "esriPFS" and _bild_pfad(sym):
            s = QgsFillSymbol.createSimple({"style": "no", "outline_color": _farbe(umriss.get("color")),
                                            "outline_width": str(umriss.get("width", 0.4)),
                                            "outline_width_unit": "Point"})
            bild = QgsRasterFillSymbolLayer(_bild_pfad(sym))
            try:
                bild.setWidth(float(sym.get("width") or 8))
                bild.setSizeUnit(Qgis.RenderUnit.Points)
            except Exception:
                pass
            s.insertSymbolLayer(0, bild)
            return s
        stil = FUELL_STIL.get(sym.get("style"), "solid")
        return QgsFillSymbol.createSimple({
            "color": _farbe(sym.get("color")), "style": stil,
            "outline_color": _farbe(umriss.get("color")),
            "outline_style": LINIEN_STIL.get(umriss.get("style"), "solid"),
            "outline_width": str(umriss.get("width", 0.4)), "outline_width_unit": "Point"})
    if geomtyp == Qgis.GeometryType.Line:
        if t == "esriSFS":  # Flächensymbol auf Linie: Umriss nehmen
            sym = sym.get("outline") or {}
        return QgsLineSymbol.createSimple({
            "color": _farbe(sym.get("color")), "line_style": LINIEN_STIL.get(sym.get("style"), "solid"),
            "width": str(sym.get("width", 1)), "width_unit": "Point"})
    # Punkte
    if t == "esriPMS" and _bild_pfad(sym):
        s = QgsMarkerSymbol()
        bild = QgsRasterMarkerSymbolLayer(_bild_pfad(sym))
        bild.setSize(float(sym.get("width") or 12))
        bild.setSizeUnit(Qgis.RenderUnit.Points)
        s.changeSymbolLayer(0, bild)
        return s
    umriss = sym.get("outline") or {}
    return QgsMarkerSymbol.createSimple({
        "name": MARKER.get(sym.get("style"), "circle"), "color": _farbe(sym.get("color") or [200, 0, 0, 255]),
        "size": str(sym.get("size", 6)), "size_unit": "Point",
        "outline_color": _farbe(umriss.get("color") or [0, 0, 0, 255]),
        "outline_width": str(umriss.get("width", 0.5)), "outline_width_unit": "Point"})


def _feld(vl, name):
    if not name:
        return None
    for f in vl.fields().names():
        if f.lower() == name.lower():
            return f
    return None


def renderer(vl, d):
    """QGIS-Renderer aus drawingInfo; None, wenn nicht umsetzbar."""
    r = d.get("renderer") or {}
    g = vl.geometryType()
    typ = r.get("type")
    if typ == "simple":
        return QgsSingleSymbolRenderer(symbol(r.get("symbol"), g))
    if typ == "uniqueValue":
        felder = [_feld(vl, r.get(k)) for k in ("field1", "field2", "field3") if r.get(k)]
        if not felder or None in felder:
            # Feld fehlt im WFS-Ergebnis: erstes Symbol verwenden
            erstes = (r.get("uniqueValueInfos") or [{}])[0].get("symbol") or r.get("defaultSymbol")
            return QgsSingleSymbolRenderer(symbol(erstes, g))
        trenner = r.get("fieldDelimiter") or ","
        ausdruck = felder[0] if len(felder) == 1 else \
            f" || '{trenner}' || ".join(f'coalesce(to_string("{f}"),\'\')' for f in felder)
        kats = [QgsRendererCategory(str(u.get("value")), symbol(u.get("symbol"), g),
                                    u.get("label") or str(u.get("value"))) for u in r.get("uniqueValueInfos", [])]
        if r.get("defaultSymbol"):
            kats.append(QgsRendererCategory("", symbol(r["defaultSymbol"], g), r.get("defaultLabel") or "sonstige"))
        return QgsCategorizedSymbolRenderer(ausdruck, kats)
    if typ == "classBreaks":
        f = _feld(vl, r.get("field"))
        if not f:
            return None
        wurzel = QgsRuleBasedRenderer.Rule(None)
        unten = r.get("minValue")
        for b in r.get("classBreakInfos", []):
            oben = b.get("classMaxValue")
            filt = f'"{f}" <= {oben}' + (f' AND "{f}" > {unten}' if unten is not None and b is not
                                         r["classBreakInfos"][0] else "")
            wurzel.appendChild(QgsRuleBasedRenderer.Rule(symbol(b.get("symbol"), g), 0, 0, filt,
                                                         b.get("label") or f"bis {oben}"))
            unten = oben
        return QgsRuleBasedRenderer(wurzel)
    return None


def anwenden(vl, dienst, ua, typname=None):
    """Setzt die LUBW-Darstellung auf den Layer. Rückgabe: Text für das Protokoll oder None (nicht gesetzt)."""
    d, herkunft = drawing_info(dienst, ua, typname)
    if not d:
        return None
    try:
        rd = renderer(vl, d)
    except Exception:
        return None
    if rd is None:
        return None
    vl.setRenderer(rd)
    vl.setOpacity(1 - float(d.get("transparency") or 0) / 100)
    return herkunft
