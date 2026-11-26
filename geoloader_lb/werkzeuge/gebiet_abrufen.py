"""Holt die Grundlagendaten für ein Untersuchungsgebiet aus den WFS-Diensten von LGL, LGRB und LUBW
(bzw. der OGC API Features des LGL) und legt sie in einem GeoPackage mit QGIS-Projekt ab.

Aufruf (Python aus QGIS 3.40):
    "<QGIS-Ordner>\\bin\\python-qgis-ltr.bat" gebiet_abrufen.py Wolfschlugen
    ... gebiet_abrufen.py <Gemeinde> [--puffer 500] [--grenze <Datei mit Plangebiet>] [--name <Projektname>]
                          [--nur alkis,lgrb,lubw,dgm] [--dom] [--dop]

--grenze   Polygon (Shapefile, GeoPackage, GeoJSON, DXF …) statt der Gemeindegrenze, z. B. Plangebiet
--puffer   Abstand in m (Standard 500): Abrufgebiet = Rechteck aus der Bounding Box von Gemeinde/Plangebiet,
           auf jeder Seite um diesen Abstand vergrößert. Übernommen werden alle Objekte, die das Rechteck
           schneiden; ohne --zuschneiden wird nicht zugeschnitten. Layer "untersuchungsgebiet" bleibt die echte
           Grenze, Layer "abrufgebiet" ist das Rechteck.
--zuschneiden  Flächen und Linien am Rand des Abrufgebiets abschneiden (Standard: Objekte bleiben ganz)
--ohne-schablone    keine Schnittschablone (Abrufrechteck) im QGIS-Projekt
--plangebiet-layer  Umriss von Plangebiet/Gemeinde als Layer „Plangebiet“ ins QGIS-Projekt
--ohne-hintergrund  kein Luftbild-WMS und kein OpenStreetMap im QGIS-Projekt (DOP20-Download bleibt)
--name     Projektname (Standard: Gemeinde bzw. Dateiname der Grenze)
--projektordner  Projektordner (Standard <Arbeitsordner>\\Projekte\\<Name>)
--grundlagen     Ordner für Grundlagen_<Name>.gpkg/.qgz, Raster, Protokoll (Standard: Projektordner)
--cache          Zwischenspeicher der Open-GeoData-Kacheln (Standard <Arbeitsordner>\\Cache)
--nur      nur bestimmte Datenquellen abrufen (Komma-Liste aus alkis, lgrb, lubw, dgm;
           dgm = Open GeoData: DGM1 und – mit --dom/--dop – DOM1/DOP20)
--layer    nur diese Layer abrufen (Komma-Liste der Layernamen aus LAYER, dazu die Open-GeoData-Produkte dgm1,
           dgm025, dom1, dop20, dop20rgbi, dtk10, dtk25 und die
           Schlüssel aus dem Dienstkatalog); ersetzt --nur/--dom/--dop. Ohne --layer: alle Layer der gewählten Quellen
--katalog  Dienstkatalog (Einstellungen\\dienste_katalog.json aus dienste_katalog.py); damit können in --layer
           die weiteren Layer von LUBW und LGL sowie alle Produkte des LGRB-Geoportals gewählt werden
           (Schlüssel "key" im Katalog, LGRB z. B. lgrb_dbk50, lgrb_dbsk, lgrb_dbodschis, lgrb_dgk50)
--dom      zusätzlich das Oberflächenmodell DOM1 laden (für Sichtbeziehungen)
--dop      zusätzlich das Luftbild DOP20 (RGB, 20 cm) herunterladen, z. B. für QField offline
           (ca. 7–8 MB je km² als JPEG-GeoTIFF; ohne --dop wird nur der DOP20-WMS ins Projekt eingebunden)

Abgerufen werden:
    ALKIS (LGL, WFS)       tatsächliche Nutzung, Gebäude, Flurstücke, Straßen-/Gewannnamen
    LGRB-Geoportal         alle Produkte der Produktart Geodaten als Download (ZIP je Land-/Stadtkreis, je
                           Gemarkung oder landesweit), z. B. Bodenschätzung (dBodSchIS, dBSK) und BK50 (dBK50,
                           Tabelle bod_ke, Bodenfunktionen als Attribute, Layer lgrb_bk50); Layernamen im
                           Projekt = offizielle Produkt- bzw. Tabellennamen
    LUBW (WFS)             Schutzgebiete, Wasser, Biotope und Arten, Moorkataster, Bezugsräume
    LGL Open GeoData       DGM1 (Standard), DOM1 (--dom), DOP20 (--dop) als 2×2-km-Kacheln; mit --layer auch
                           DGM025, DOP20 Infrarot (dop20rgbi) und DTK10/DTK25 (5×5-km-Kacheln); Kacheln werden
                           in <Arbeitsordner>\\Cache zwischengespeichert und nur einmal geladen

Ergebnis (Ordner <Arbeitsordner>\\Projekte\\<Name>\\):
    Grundlagen_<Name>.gpkg   alle Layer in EPSG:25832, dazu Tabelle "abrufprotokoll"
    Grundlagen_<Name>.qgz    QGIS-Projekt mit Gruppen und Darstellungen: LUBW-Layer wie im LUBW-Kartenviewer
                             (Stil aus dem LUBW-REST-Dienst, siehe lubw_stile.py), DGM1/DOM1 als Einkanal-
                             Graustufen Schwarz -> Weiß; alle Stile auch als Standardstil im GeoPackage
    DGM1_<Name>.tif          Höhenmodell (EPSG:25832, 1 m); ggf. DGM025_, DOM1_, DOP20_, DOP20RGBI_, DTK10_,
                             DTK25_<Name>.tif
    Abrufprotokoll_<Name>.txt  was woher mit wie vielen Objekten geholt wurde
    Datenquellen_<Name>.txt  exakte Datenquellen: je Layer Dienst, Objektart, Quellenvermerk und jede Abfrage-URL

Das Skript liest nur aus den Diensten (GetCapabilities, GetFeature) bzw. lädt die Download-Dateien von LGL und
LGRB. WMS wird nur für das Luftbild (DOP20, ohne --dop) eingebunden.
"""
import json
import os
import re
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

from qgis.core import (
    Qgis, QgsApplication, QgsProject, QgsVectorLayer, QgsRasterLayer, QgsFeature, QgsField, QgsFields,
    QgsGeometry, QgsRectangle, QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsVectorFileWriter,
    QgsWkbTypes, QgsFillSymbol, QgsLineSymbol, QgsMarkerSymbol, QgsSingleSymbolRenderer,
    QgsRuleBasedRenderer, QgsCategorizedSymbolRenderer, QgsRendererCategory, QgsReferencedRectangle,
    QgsPalLayerSettings, QgsVectorLayerSimpleLabeling, QgsTextFormat, QgsTextBufferSettings, QgsFeatureRequest,
)
from qgis.PyQt.QtCore import QVariant, Qt
from osgeo import gdal, ogr
# GML-Antworten verweisen teils auf http://localhost/...-Schemata: nicht nachladen
gdal.SetConfigOption("GML_DOWNLOAD_SCHEMA", "NO")
gdal.SetConfigOption("GML_SKIP_RESOLVE_ELEMS", "ALL")
import zipfile
from qgis.PyQt.QtGui import QColor

# Feldtypen für Qt5 (QGIS 3) und Qt6 (QGIS 4): ab QGIS 3.38 QMetaType, davor QVariant
try:
    from qgis.PyQt.QtCore import QMetaType as _QMT
    _NEU = Qgis.versionInt() >= 33800
except ImportError:
    _NEU = False


class T:
    if _NEU:
        String, Int, LongLong, Double = _QMT.Type.QString, _QMT.Type.Int, _QMT.Type.LongLong, _QMT.Type.Double
        UInt, ULongLong = _QMT.Type.UInt, _QMT.Type.ULongLong
    else:
        from qgis.PyQt.QtCore import QVariant as _QV
        String, Int, LongLong, Double = _QV.String, _QV.Int, _QV.LongLong, _QV.Double
        UInt, ULongLong = _QV.UInt, _QV.ULongLong

import lubw_stile

TOOLS = Path(__file__).resolve().parent
# Arbeitsordner des Plugins (Einstellungen, Stile, Cache, Projekte); setzt das QGIS-Plugin über LPBW_DATEN
DATEN = Path(os.environ.get("LPBW_DATEN") or (Path.home() / "GeoLoader_LB"))
BASIS = DATEN / "Projekte"


def _version():
    try:
        m = re.search(r"^version=(.+)$", (Path(__file__).resolve().parent.parent / "metadata.txt")
                      .read_text(encoding="utf-8"), re.M)
        return m.group(1).strip() if m else "1"
    except OSError:
        return "1"


UA = {"User-Agent": f"GeoLoader-LB/{_version()} (QGIS-Plugin)"}
CRS = QgsCoordinateReferenceSystem("EPSG:25832")
SRS_URN = "urn:ogc:def:crs:EPSG::25832"
TIMEOUT = 180

ALKIS = "https://owsproxy.lgl-bw.de/owsproxy/wfs/WFS_LGL-BW_ALKIS"
OGCAPI = "https://ogcapi.lgl-bw.de/beta/pygeoapi"
# BK50 aus dem LGRB-Geoportal (GeoPackage je Land-/Stadtkreis, Tabelle bod_ke)
BK50_ZIP = "https://media.lgrb-bw.de/geoportal/data/dBK50/dBK50_{kreis}_gpkg.zip"
LUBW = "https://rips-gdi.lubw.baden-wuerttemberg.de/arcgis/services/wfs/{}/MapServer/WFSServer"
DOP = "https://owsproxy.lgl-bw.de/owsproxy/ows/WMS_LGL-BW_ATKIS_DOP_20_C"
ODP_BASIS = "https://opengeodata.lgl-bw.de/data"  # Kachel-URLs siehe odp_url()
CACHE = DATEN / "Cache"

# Dateikennung der Kreis-Downloads im LGRB-Geoportal (geoportal.lgrb-bw.de, Produktart Geodaten): <Kreisnr>_<Kürzel>
# Kreisnr = Stellen 3–5 des Gemeindeschlüssels (08 116 … = Esslingen); „-S“ = Stadtkreis
KREIS_DATEI = {k.split("_")[0]: k for k in (
    "437_SIG 436_RV 435_FN 426_BC 425_UL 421_UL-S 417_BL 416_TUE 415_RT 337_WT 336_LOE 335_KN 327_TUT 326_VS "
    "325_RW 317_OG 316_EM 315_FR 311_FR-S 237_FDS 236_PF 235_CW 231_PF-S 226_HD 225_MOS 222_MA 221_HD-S 216_RA "
    "215_KA 212_KA-S 211_BAD 136_AA 135_HDH 128_TBB 127_SHA 126_KUEN 125_HN 121_HN-S 119_WN 118_LB 117_GP 116_ES "
    "115_BB 111_S").split()}

LIZ_LGL = "© LGL-BW, dl-de/by-2-0, www.lgl-bw.de"
LIZ_LGRB = "Datenquelle: Regierungspräsidium Freiburg – LGRB, www.lgrb-bw.de (dl-de/by-2-0)"
LIZ_LUBW = "© LUBW Landesanstalt für Umwelt Baden-Württemberg"

# (Quelle, Layername im GeoPackage, Gruppe im Projekt, Dienst-URL, Typname oder None = erster Typ
#  aus den Capabilities, max. Objekte je Abfrage, Zusatzparameter, Lizenz)
LAYER = [
    ("alkis", "alkis_nutzung", "Nutzung (ALKIS)", ALKIS, "nora:v_al_tatsaechliche_nutzung", 100000, {}, LIZ_LGL),
    ("alkis", "alkis_gebaeude", "Nutzung (ALKIS)", ALKIS, "nora:v_al_gebaeude", 100000, {}, LIZ_LGL),
    ("alkis", "alkis_flurstueck", "Kataster (ALKIS)", ALKIS, "nora:v_al_flurstueck", 100000, {}, LIZ_LGL),
    ("alkis", "alkis_strasse_gewann", "Kataster (ALKIS)", ALKIS, "nora:v_al_strasse_gewann", 100000, {}, LIZ_LGL),
] + [
    ("lubw", f"lubw_{n.lower()}", g, LUBW.format(n), None, 1000, {}, LIZ_LUBW) for n, g in [
        ("Naturschutzgebiet", "Schutzgebiete"), ("Landschaftsschutzgebiet", "Schutzgebiete"),
        ("FFH_Gebiet", "Schutzgebiete"), ("Vogelschutzgebiet_SPA", "Schutzgebiete"),
        ("Naturdenkmal_Flaechenhaft", "Schutzgebiete"), ("Naturdenkmal_Einzelgebilde", "Schutzgebiete"),
        ("Naturpark", "Schutzgebiete"), ("Biosphaerengebiet", "Schutzgebiete"),
        ("Wasserschutzgebiet", "Wasser"), ("Quellenschutzgebiet", "Wasser"),
        ("Ueberschwemmungsgebiet", "Wasser"), ("Gewaessernetz_AWGN", "Wasser"), ("Stehendes_Gewaesser_AWGN", "Wasser"),
        ("Biotopkartierung", "Biotope und Arten"), ("FFH_Maehwiese", "Biotope und Arten"),
        ("Streuobsterhebung_Fernerkundung", "Biotope und Arten"), ("Moorkataster", "Boden"),
        ("Naturraum", "Bezugsräume"), ("Vorkommensgebiet_gebietseigener_Gehoelze", "Bezugsräume"),
        ("Ursprungsgebiet_gebietseigenen_Saatguts", "Bezugsräume"),
    ]
]

# Layername im GeoPackage -> Name des LUBW-Dienstes (für die Darstellung wie im LUBW-Kartenviewer)
LUBW_DIENSTE = {name: url.split("/wfs/")[1].split("/")[0] for q, name, _, url, *_ in LAYER if q == "lubw"}

# BK50-Bodenfunktionen (Feld in bod_ke): Bewertungsklassen 1–4 (NATVEG auch 3,5) nach Heft Bodenschutz 23
BK50_FUNKTIONEN = ["natbod", "natveg", "akiwas_ln", "akiwas_w", "fipu_ln", "fipu_w", "gesbew_ln", "gesbew_w"]
# Kennwerte als Stufe (1 sehr gering … 5 sehr hoch / 6 äußerst hoch; „( )“ stellenweise, „/“ Ober-/Unterboden)
BK50_KENNWERTE = [("nfk", "nfk"), ("kfaktor", "k_faktor"), ("kf", "kf")]
KLASSEN_TEXT = {0: "keine", 0.5: "sehr gering", 1: "gering", 1.5: "gering bis mittel", 2: "mittel",
                2.5: "mittel bis hoch", 3: "hoch", 3.5: "hoch bis sehr hoch", 4: "sehr hoch"}

protokoll = []
ZUSCHNITT = []  # [Rechteck-Geometrie], wenn --zuschneiden gesetzt ist
QML = {}  # Layername bzw. Rasterpfad -> mitgelieferte QGIS-Stildatei des LGRB (maps\\*.qml im Download)


class KeineDaten(Exception):
    """Produkt hat für das Abrufgebiet keine Datei (z. B. noch nicht landesweit verfügbar)."""


LAYERNAME = {}  # Layername -> Name im QGIS-Projekt innerhalb einer Produkt-Untergruppe
TITEL = {}  # Layername im GeoPackage -> Anzeigename im QGIS-Projekt (offizielle Namen des LGRB-Geoportals)


def log(text):
    print(text)
    protokoll.append(text)


def lname(tag):
    return tag.rsplit("}", 1)[-1]


# Schalter des GeoLoaders: --ohne-schablone (keine Schnittschablone im Projekt), --plangebiet-layer (Umriss des
# Plangebiets als eigener Layer), --ohne-hintergrund (kein Luftbild-WMS/OpenStreetMap; DOP20-Download bleibt)
OPTIONEN = {}

# Datenquellen: jede tatsächlich ausgeführte Abfrage bzw. jeder Download je Layer (für Datenquellen_<Name>.txt)
ANFRAGEN = {}
AKTUELL = [None]


def quelle_merken(url):
    if AKTUELL[0]:
        liste = ANFRAGEN.setdefault(AKTUELL[0], [])
        if url not in liste:
            liste.append(url)


def hole(url, params=None, versuche=3):
    if params:
        url = url + ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
    url = urllib.parse.quote(url, safe=":/?&=%,+@;#~")  # Umlaute im Dienstnamen (z. B. LUBW „…_für_…“)
    for i in range(versuche):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=TIMEOUT) as r:
                daten = r.read()
            quelle_merken(url)
            return daten
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            if isinstance(e, urllib.error.HTTPError) and e.code < 500:
                raise
            if i == versuche - 1:
                raise
            time.sleep(3 * (i + 1))


# ------------------------------------------------------------------ Untersuchungsgebiet
def gebiet_aus_ogcapi(gemeinde):
    daten = json.loads(hole(f"{OGCAPI}/collections/gemeinde/items",
                            {"f": "json", "gemeinde_name": gemeinde, "limit": "20"}))
    treffer = [f for f in daten.get("features", [])
               if (f.get("properties") or {}).get("gemeinde_name", "").lower() == gemeinde.lower()]
    if not treffer:
        # Fallback, falls der Dienst nicht nach Attributen filtert: Gemeindeliste ohne Geometrie, dann Einzelabruf
        liste = json.loads(hole(f"{OGCAPI}/collections/gemeinde/items",
                                {"f": "json", "skipGeometry": "true", "limit": "5000"}))
        ids = [f.get("id") for f in liste.get("features", [])
               if (f.get("properties") or {}).get("gemeinde_name", "").lower() == gemeinde.lower()]
        treffer = [json.loads(hole(f"{OGCAPI}/collections/gemeinde/items/{urllib.parse.quote(str(i_))}",
                                   {"f": "json"})) for i_ in ids if i_ is not None]
    if not treffer:
        return None
    if len(treffer) > 1:
        namen = ", ".join(f"{t['properties'].get('gemeinde_name')} ({t['properties'].get('kreis_name')})" for t in treffer)
        raise RuntimeError(f"Gemeindename nicht eindeutig: {namen}. Bitte --grenze verwenden.")
    pfad = Path(tempfile.mkdtemp(prefix="gem_")) / "gemeinde.geojson"
    pfad.write_text(json.dumps({"type": "FeatureCollection", "features": treffer}), encoding="utf-8")
    vl = QgsVectorLayer(str(pfad), "gemeinde", "ogr")
    g = QgsGeometry.unaryUnion([f.geometry() for f in vl.getFeatures()])
    g.transform(QgsCoordinateTransform(vl.crs(), CRS, QgsProject.instance()))
    return g, treffer[0]["properties"]


def gebiet_aus_datei(pfad):
    vl = QgsVectorLayer(str(pfad), "grenze", "ogr")
    if not vl.isValid() or vl.featureCount() == 0:
        raise RuntimeError(f"Grenze {pfad} nicht lesbar oder leer")
    if vl.geometryType() != Qgis.GeometryType.Polygon:
        raise RuntimeError(f"Grenze {pfad} enthält keine Flächen")
    g = QgsGeometry.unaryUnion([f.geometry() for f in vl.getFeatures()])
    if not vl.crs().isValid():
        log("   WARNUNG: Grenze ohne Koordinatensystem – EPSG:25832 angenommen")
    elif vl.crs() != CRS:
        g.transform(QgsCoordinateTransform(vl.crs(), CRS, QgsProject.instance()))
    return g


# ------------------------------------------------------------------ WFS
_caps_cache = {}


def erster_typ(url):
    if url not in _caps_cache:
        w = ET.fromstring(hole(url, {"SERVICE": "WFS", "REQUEST": "GetCapabilities", "VERSION": "2.0.0"}))
        _caps_cache[url] = [(k.text or "").strip() for ft in w.iter() if lname(ft.tag) == "FeatureType"
                            for k in ft if lname(k.tag) == "Name"]
    return _caps_cache[url]


def wfs_kacheln(url, typ, rect, gebiet, limit, extra, tmp, tag):
    """GetFeature je Kachel; Kachel wird geviertelt, solange die Antwort das Limit erreicht."""
    dateien = []

    def kachel(r, tiefe=0):
        if not gebiet.intersects(QgsGeometry.fromRect(r)):
            return
        p = {"SERVICE": "WFS", "VERSION": "2.0.0", "REQUEST": "GetFeature", "TYPENAMES": typ,
             "SRSNAME": SRS_URN, "COUNT": str(limit),
             "BBOX": f"{r.xMinimum():.1f},{r.yMinimum():.1f},{r.xMaximum():.1f},{r.yMaximum():.1f},{SRS_URN}"}
        p.update(extra)
        daten = hole(url, p)
        if b"ExceptionReport" in daten[:600]:
            text = re.sub(rb"<[^>]+>", b" ", daten)[:400].decode("utf-8", "replace")
            raise RuntimeError(f"Dienst meldet Fehler: {' '.join(text.split())}")
        n = len(re.findall(rb"<(?:wfs:member|gml:featureMember)[ >]", daten))
        if n >= limit and tiefe < 8:
            c = r.center()
            for x0, x1 in ((r.xMinimum(), c.x()), (c.x(), r.xMaximum())):
                for y0, y1 in ((r.yMinimum(), c.y()), (c.y(), r.yMaximum())):
                    kachel(QgsRectangle(x0, y0, x1, y1), tiefe + 1)
        elif n:
            if n >= limit:
                log(f"   WARNUNG: Kachel erreicht trotz Teilung das Limit ({limit}) – Daten evtl. unvollständig")
            pfad = tmp / f"{tag}_{len(dateien)}.gml"
            pfad.write_bytes(daten)
            dateien.append(pfad)

    kachel(rect)
    return dateien


def ogc_kacheln(url, rect, tmp, tag, seite=1000):
    """OGC API Features: alle Objekte im Rechteck (Seiten über die next-Links), je Seite als GeoPackage in
    EPSG:25832 (GeoJSON kommt in WGS84/CRS84)."""
    wgs = QgsCoordinateReferenceSystem("EPSG:4326")
    r = QgsCoordinateTransform(CRS, wgs, QgsProject.instance()).transformBoundingBox(rect)
    naechste = url + "?" + urllib.parse.urlencode({"f": "json", "limit": str(seite), "bbox": (
        f"{r.xMinimum():.7f},{r.yMinimum():.7f},{r.xMaximum():.7f},{r.yMaximum():.7f}")})
    dateien, n = [], 0
    while naechste and n < 500:
        daten = json.loads(hole(naechste))
        n += 1
        if daten.get("features"):
            roh = tmp / f"{tag}_{n}.geojson"
            roh.write_text(json.dumps({"type": "FeatureCollection", "features": daten["features"]}), encoding="utf-8")
            ziel = tmp / f"{tag}_{n}.gpkg"
            ds = gdal.VectorTranslate(str(ziel), str(roh), format="GPKG", srcSRS="EPSG:4326", dstSRS="EPSG:25832",
                                      layerName=tag)
            if ds is None:
                raise RuntimeError(f"OGC-API-Antwort für {tag} nicht lesbar")
            ds = None
            dateien.append(ziel)
        naechste = next((l.get("href") for l in daten.get("links", []) if l.get("rel") == "next"), None) \
            if len(daten.get("features") or []) >= seite else None
    return dateien


def typ_von(werte):
    """Gemeinsamen Feldtyp über alle Kacheln bestimmen (das GML-Schema wird je Kachel geraten)."""
    werte = [v for v in werte if v is not None and v != ""]
    if not werte:
        return T.String

    def ganz(v):
        if isinstance(v, bool):
            return False
        if isinstance(v, int):
            return True
        return isinstance(v, str) and re.fullmatch(r"-?\d{1,18}", v.strip()) is not None and not (
            len(v.strip()) > 1 and v.strip().startswith("0"))  # führende Nullen (Kennzeichen) als Text

    def zahl(v):
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return True
        return isinstance(v, str) and re.fullmatch(r"-?\d+(?:[.,]\d+)?", v.strip()) is not None and not (
            re.match(r"0\d", v.strip()))

    if all(ganz(v) for v in werte):
        return T.Int if all(abs(int(v)) < 2 ** 31 for v in werte) else T.LongLong
    if all(zahl(v) for v in werte):
        return T.Double
    return T.String


def kacheln_lesen(dateien, gebiet, name):
    """Liest die GML-Kacheln, entfernt Doppelte, behält Objekte, die das Gebiet schneiden.
    Liefert (Geometrietyp, Feldtypen, Liste (Geometrie, Attribut-Dict))."""
    objekte, gesehen, verworfen = [], set(), 0
    geomtyp = None
    feldtypen = {}
    for pfad in dateien:
        # GML kann mehrere Unterlayer enthalten; nur den mit Geometrie nehmen
        vl = QgsVectorLayer(str(pfad), "kachel", "ogr")
        if not vl.isValid():
            raise RuntimeError(f"GML-Antwort für {name} nicht lesbar ({pfad})")
        felder = [f.name() for f in vl.fields() if f.name() not in ("gml_id_1", "boundedBy", "lowerCorner", "upperCorner")]
        schluessel = next((k for k in ("gml_id", "objectid", "OBJECTID", "object_id", "fid") if k in felder), None)
        for f in vl.getFeatures():
            g = f.geometry()
            if g is None or g.isEmpty():
                continue
            # Schlüssel + Geometrie: MapServer liefert leere gml_id, OGR-fid zählt je Datei neu
            kw = f[schluessel] if schluessel else None
            if kw is None or (isinstance(kw, QVariant) and kw.isNull()) or str(kw).strip() == "":
                kw = ""
            k = (str(kw), bytes(g.asWkb()))
            if k in gesehen:
                continue
            gesehen.add(k)
            if not g.intersects(gebiet):
                continue
            t = QgsWkbTypes.geometryType(g.wkbType())
            if geomtyp is None:
                geomtyp = t
            if t != geomtyp:
                verworfen += 1
                continue
            g.convertToMultiType()
            attr = {}
            for fn in felder:
                v = f[fn]
                if isinstance(v, QVariant) and v.isNull():
                    v = None
                elif hasattr(v, "toString") and not isinstance(v, str):  # QDate/QDateTime/QTime
                    v = v.toString(Qt.DateFormat.ISODate)
                elif isinstance(v, (list, tuple, dict)):
                    v = json.dumps(v, ensure_ascii=False, default=str)
                attr[fn] = v
                feldtypen.setdefault(fn, []).append(v)
            objekte.append((g, attr))
    if verworfen:
        log(f"   Hinweis: {verworfen} Objekte mit abweichendem Geometrietyp nicht übernommen")
    return geomtyp, {k: typ_von(v) for k, v in feldtypen.items()}, objekte


def in_gpkg(gpkg, name, geomtyp, feldtypen, objekte, attributfelder=None):
    wkb = {Qgis.GeometryType.Polygon: "MultiPolygon", Qgis.GeometryType.Line: "MultiLineString",
           Qgis.GeometryType.Point: "MultiPoint"}[geomtyp]
    mem = QgsVectorLayer(f"{wkb}?crs=EPSG:25832", name, "memory")
    fields = QgsFields()
    for fn, t in feldtypen.items():
        sauber = re.sub(r"[^\w]", "_", fn)
        if sauber.lower() == "fid":
            sauber = "fid_quelle"
        fields.append(QgsField(sauber, t))
    for fn, t in (attributfelder or []):
        fields.append(QgsField(fn, t))
    mem.dataProvider().addAttributes(fields.toList())
    mem.updateFields()
    neu = []
    namen = list(feldtypen)
    for g, attr in objekte:
        if ZUSCHNITT and name not in ("untersuchungsgebiet", "abrufgebiet") and geomtyp != Qgis.GeometryType.Point:
            if not g.within(ZUSCHNITT[0]):
                g = g.intersection(ZUSCHNITT[0]).makeValid()
                teile = [t for t in g.asGeometryCollection() if QgsWkbTypes.geometryType(t.wkbType()) == geomtyp]
                if not teile:
                    continue
                g = QgsGeometry.collectGeometry(teile)
                g.convertToMultiType()
        nf = QgsFeature(mem.fields())
        nf.setGeometry(g)
        for i, fn in enumerate(namen):
            v = attr.get(fn)
            t = feldtypen[fn]
            if v is not None and t in (T.Int, T.LongLong):
                v = int(float(v))
            elif v is not None and t == T.Double:
                v = float(str(v).replace(",", "."))
            elif v is not None and t == T.String:
                v = str(v)
            nf.setAttribute(i, v)
        for fn, _ in (attributfelder or []):
            nf.setAttribute(mem.fields().indexOf(fn), attr.get(fn))
        neu.append(nf)
    mem.dataProvider().addFeatures(neu)
    opt = QgsVectorFileWriter.SaveVectorOptions()
    opt.driverName, opt.layerName = "GPKG", name
    opt.actionOnExistingFile = (QgsVectorFileWriter.ActionOnExistingFile.CreateOrOverwriteLayer if gpkg.exists()
                                else QgsVectorFileWriter.ActionOnExistingFile.CreateOrOverwriteFile)
    fehler = QgsVectorFileWriter.writeAsVectorFormatV3(mem, str(gpkg), QgsProject.instance().transformContext(), opt)
    if fehler[0] != QgsVectorFileWriter.WriterError.NoError:
        raise RuntimeError(f"Layer {name} konnte nicht geschrieben werden: {fehler}")
    return len(neu)


WORTKLASSEN = [("hoch bis sehr hoch", 3.5), ("mittel bis hoch", 2.5), ("gering bis mittel", 1.5),
               ("sehr gering bis gering", 0.5), ("sehr hoch", 4), ("sehr gering", 0.5), ("hoch", 3),
               ("mittel", 2), ("gering", 1), ("keine", 0)]


def klasse_aus_text(text):
    """Bewertungsklasse aus einem Legendentext der BK50 lesen, z. B. 'hoch (3)', '2,5 - mittel bis hoch'
    oder nur 'mittel bis hoch'. Bei Spannen ('2,5 – 3,0') wird der untere Wert genommen."""
    if text is None:
        return None
    t = str(text).lower()
    if any(w in t for w in ("keine angabe", "k. a.", "nicht bewertet", "keine daten", "siedlung")):
        return None
    m = re.search(r"(?<![\d.,])([0-4](?:[.,]\d{1,3})?)(?![\d])", t)
    if m:
        return float(m.group(1).replace(",", "."))
    for wort, k in WORTKLASSEN:
        if wort in t:
            return float(k)
    return None


STUFEN = {1: "sehr gering", 2: "gering", 3: "mittel", 4: "hoch", 5: "sehr hoch", 6: "äußerst hoch"}


def bedeutung_aus_wert(w):
    """Bedeutung eines BK50-Klassenwerts aus den Ziffern, wenn die Legende keine passende Regel hat:
    '2,3' -> 'gering bis mittel', '4(3)' -> 'hoch, teilweise mittel', kf '3/4(5)' -> '…, im Unterboden …'."""
    if w is None or str(w).strip() == "":
        return None
    t = str(w).strip()
    if not re.fullmatch(r"[0-9,()/ ]+", t):
        return t  # schon Text, z. B. „- Grünland oder Wald“

    def stufe(x):
        z = [STUFEN[int(c)] for c in re.findall(r"\d", x) if int(c) in STUFEN]
        return None if not z else z[0] if len(z) == 1 else f"{z[0]} bis {z[-1]}"

    def teil(x):
        haupt, _, neben = x.partition("(")
        text = stufe(haupt)
        if text and stufe(neben):
            text += f", teilweise {stufe(neben)}"
        return text

    ober, _, unter = t.partition("/")
    erg = teil(ober)
    if erg and unter and teil(unter):
        erg += f", im Unterboden {teil(unter)}"
    return erg


def bk50_klasse(v):
    """Bewertungsklasse aus dem Attribut der BK50 (Text, z. B. '3', '3,5'); None = nicht bewertet."""
    if v is None or str(v).strip() in ("", "-", "–"):
        return None
    m = re.match(r"\s*(\d+(?:[.,]\d+)?)", str(v))
    if m:
        k = float(m.group(1).replace(",", "."))
        return k if 0 <= k <= 4 else None
    return klasse_aus_text(v)


def bk50_funktionen(feldtypen, alle):
    """Hängt je Bodenfunktion *_klasse, *_text, *_quelle bzw. je Kennwert *_wert, *_text an (aus den Attributen
    der BK50). Rückgabe: Liste der Zusatzfelder für in_gpkg."""
    namen = {k.lower(): k for k in feldtypen}
    zusatz, fehlt = [], []
    for kurz in BK50_FUNKTIONEN:
        feld = namen.get(kurz)
        if not feld:
            fehlt.append(kurz.upper())
        for _, a in alle:
            v = a.get(feld) if feld else None
            k = bk50_klasse(v)
            a[kurz + "_klasse"] = k
            a[kurz + "_text"] = KLASSEN_TEXT.get(k, f"{k:g}".replace(".", ",") if k is not None else None)
            a[kurz + "_quelle"] = "BK50 LGRB-Download (Attribut)" if feld else "Feld fehlt im Download"
        zusatz += [(kurz + "_klasse", T.Double), (kurz + "_text", T.String),
                   (kurz + "_quelle", T.String)]
    for kurz, feldname in BK50_KENNWERTE:
        feld = namen.get(feldname)
        if not feld:
            fehlt.append(feldname.upper())
        for _, a in alle:
            v = a.get(feld) if feld else None
            v = None if v is None or str(v).strip() == "" else str(v).strip()
            a[kurz + "_wert"] = v
            a[kurz + "_text"] = bedeutung_aus_wert(v)
        zusatz += [(kurz + "_wert", T.String), (kurz + "_text", T.String)]
    if fehlt:
        log(f"   BK50: Felder nicht im Download gefunden: {', '.join(fehlt)}")
    return zusatz


# ------------------------------------------------------------------ Höhenmodelle
def odp_kacheln(rect, raster=2):
    """Kacheln des LGL-Gitters (linke untere Ecke in km). 2×2 km: E ungerade, N gerade; 5×5 km: Vielfache von 5."""
    import math
    e0 = math.floor(rect.xMinimum() / 1000)
    n0 = math.floor(rect.yMinimum() / 1000)
    if raster == 2:
        e0 -= 0 if e0 % 2 else 1
        n0 -= n0 % 2
    else:
        e0 -= e0 % raster
        n0 -= n0 % raster
    kacheln = []
    e = e0
    while e * 1000 < rect.xMaximum():
        n = n0
        while n * 1000 < rect.yMaximum():
            kacheln.append((e, n))
            n += raster
        e += raster
    return kacheln


DOP_CO = ["COMPRESS=JPEG", "PHOTOMETRIC=YCBCR", "JPEG_QUALITY=85", "TILED=YES", "BIGTIFF=IF_SAFER"]
CIR_CO = ["COMPRESS=JPEG", "JPEG_QUALITY=85", "TILED=YES", "BIGTIFF=IF_SAFER"]  # 4 Kanäle (R, G, B, Infrarot)
HOEHE_CO = ["COMPRESS=DEFLATE", "PREDICTOR=3", "TILED=YES", "BIGTIFF=IF_SAFER"]
KARTE_CO = ["COMPRESS=DEFLATE", "PREDICTOR=2", "TILED=YES", "BIGTIFF=IF_SAFER"]

# Produkte aus Open GeoData (Dateinamen wie im Portal opengeodata.lgl-bw.de, Gitter-Layer 2x2Gitter/5x5Gitter):
# pfad/datei = Teile der Download-URL, raster = Kachelgröße in km, typ = Verarbeitung, res = Pixelgröße im Ergebnis,
# gross = ZIP wird nicht aufbewahrt, im Cache liegen nur die (komprimierten) Einzelkacheln
ODP_PRODUKTE = {
    "dgm1": dict(pfad="dgm", datei="dgm1", raster=2, typ="hoehe", res=1, art="dgm", titel="DGM1 Höhe [m NHN]"),
    "dgm025": dict(pfad="dgm025", datei="dgm025", raster=2, typ="hoehe", res=0.25, art="dgm", gross=True,
                   titel="DGM025 Höhe [m NHN]"),
    "dom1": dict(pfad="dom1", datei="dom1", raster=2, typ="hoehe", res=1, art="dom", titel="DOM1 Oberfläche [m NHN]"),
    "dop20": dict(pfad="dop20", datei="dop20rgb", raster=2, typ="bild", res=0.2, art="dop", gross=True,
                  baender=[1, 2, 3], titel="Luftbild DOP20 (LGL, Download)"),
    "dop20rgbi": dict(pfad="dop20", datei="dop20rgbi", raster=2, typ="bild", res=0.2, art="cir", gross=True,
                      baender=[1, 2, 3, 4], titel="Luftbild DOP20 Infrarot (CIR, LGL, Download)"),
    "dtk10": dict(pfad="dtk10", datei="dtk10", raster=5, typ="karte", art="dtk", gross=True,
                  titel="DTK10 Topographische Karte 1:10 000"),
    "dtk25": dict(pfad="dtk25", datei="dtk25", raster=5, typ="karte", art="dtk", gross=True,
                  titel="DTK25 Topographische Karte 1:25 000"),
}


def odp_url(cfg, e, n):
    if cfg["raster"] == 2:
        return f"{ODP_BASIS}/{cfg['pfad']}/{cfg['datei']}_32_{e}_{n}_2_bw.zip"
    return f"{ODP_BASIS}/{cfg['pfad']}/{cfg['datei']}_32{e}_{n}_{cfg['raster']}_bw.zip"


def odp_kachel_umwandeln(cfg, quelle, ziel):
    """Eine Einzelkachel aus dem ZIP komprimiert in den Cache schreiben (Georeferenz aus TFW, EPSG:25832)."""
    if cfg["typ"] == "bild":
        co = DOP_CO if len(cfg["baender"]) == 3 else CIR_CO
        gdal.Translate(str(ziel), str(quelle), options=gdal.TranslateOptions(
            bandList=cfg["baender"], outputSRS="EPSG:25832", creationOptions=co))
    elif cfg["typ"] == "karte":
        ds = gdal.Open(str(quelle))
        farbtabelle = ds.GetRasterBand(1).GetColorTable() is not None and ds.RasterCount == 1
        ds = None
        gdal.Translate(str(ziel), str(quelle), options=gdal.TranslateOptions(
            outputSRS="EPSG:25832", rgbExpand="rgb" if farbtabelle else None, creationOptions=KARTE_CO))
    else:
        gdal.Translate(str(ziel), str(quelle), options=gdal.TranslateOptions(
            outputSRS="EPSG:25832", outputType=gdal.GDT_Float32, creationOptions=HOEHE_CO))


def odp_raster(produkt, rect, ziel, gebiet):
    """Raster aus Open GeoData laden, zusammensetzen und auf das Abrufgebiet zuschneiden.
    DGM1/DOM1: ZIP im Cache (DGM als xyz, DOM als tif). Große Produkte (DOP20, DGM025, DTK): die ZIPs werden nicht
    aufbewahrt; im Cache liegen die Einzelkacheln komprimiert (DTK: nur die Farbkarte *_col.tif)."""
    import shutil
    cfg = ODP_PRODUKTE[produkt]
    cache = CACHE / produkt
    cache.mkdir(parents=True, exist_ok=True)
    km = cfg["raster"] * 1000
    dateien = []
    for e, n in odp_kacheln(rect, cfg["raster"]):
        if not gebiet.intersects(QgsGeometry.fromRect(QgsRectangle(e * 1000, n * 1000, e * 1000 + km, n * 1000 + km))):
            continue
        url = odp_url(cfg, e, n)
        quelle_merken(url)
        zp = cache / Path(url).name
        ordner = cache / zp.stem
        if cfg.get("gross"):
            if not (ordner.exists() and any(ordner.glob("*.tif"))):
                t0 = time.time()
                try:
                    daten = hole(url)
                except Exception as ex:
                    if cfg["typ"] == "karte" and "404" in str(ex):  # Randkachel ohne Karte
                        continue
                    raise
                log(f"   {produkt} {e}_{n}: {len(daten) / 1e6:.0f} MB geladen ({time.time() - t0:.0f} s)")
                tmpd = Path(tempfile.mkdtemp(prefix="odp_"))
                (tmpd / "k.zip").write_bytes(daten)
                del daten
                with zipfile.ZipFile(tmpd / "k.zip") as z:
                    namen = [m for m in z.namelist() if m.lower().endswith((".tif", ".tfw"))]
                    if cfg["typ"] == "karte":
                        namen = [m for m in namen if Path(m).stem.lower().endswith("_col")]
                    z.extractall(tmpd, namen)
                ordner.mkdir(exist_ok=True)
                for t in tmpd.rglob("*.tif"):
                    odp_kachel_umwandeln(cfg, t, ordner / t.name)
                shutil.rmtree(tmpd, ignore_errors=True)
            dateien += sorted(str(p) for p in ordner.glob("*.tif"))
            continue
        if not zp.exists() or zp.stat().st_size == 0:
            t0 = time.time()
            daten = hole(url)
            zp.write_bytes(daten)
            log(f"   {produkt} {e}_{n}: {len(daten) / 1e6:.1f} MB geladen ({time.time() - t0:.0f} s)")
        if not ordner.exists():
            with zipfile.ZipFile(zp) as z:
                z.extractall(ordner)
        dateien += sorted(str(p) for p in ordner.rglob("*.xyz")) + sorted(str(p) for p in ordner.rglob("*.tif"))
    if not dateien:
        raise RuntimeError(f"keine {produkt}-Kacheln gefunden")
    vrt = str(ziel.with_suffix(".vrt"))
    grenzen = (rect.xMinimum(), rect.yMinimum(), rect.xMaximum(), rect.yMaximum())
    if cfg["typ"] == "bild":
        rgb = len(cfg["baender"]) == 3
        gdal.BuildVRT(vrt, dateien, options=gdal.BuildVRTOptions(outputSRS="EPSG:25832"))
        gdal.Warp(str(ziel), vrt, options=gdal.WarpOptions(
            outputBounds=grenzen, xRes=cfg["res"], yRes=cfg["res"], targetAlignedPixels=True, dstSRS="EPSG:25832",
            srcSRS="EPSG:25832", creationOptions=DOP_CO if rgb else CIR_CO))
        gdal.SetConfigOption("COMPRESS_OVERVIEW", "JPEG")
        gdal.SetConfigOption("PHOTOMETRIC_OVERVIEW", "YCBCR" if rgb else None)
        ds = gdal.Open(str(ziel), gdal.GA_Update)
        ds.BuildOverviews("AVERAGE", [2, 4, 8, 16, 32, 64])
        ds = None
        gdal.SetConfigOption("PHOTOMETRIC_OVERVIEW", None)
    elif cfg["typ"] == "karte":
        gdal.BuildVRT(vrt, dateien, options=gdal.BuildVRTOptions(outputSRS="EPSG:25832"))
        gdal.Translate(str(ziel), vrt, options=gdal.TranslateOptions(
            projWin=[grenzen[0], grenzen[3], grenzen[2], grenzen[1]], projWinSRS="EPSG:25832",
            creationOptions=KARTE_CO))
        gdal.SetConfigOption("COMPRESS_OVERVIEW", "DEFLATE")
        ds = gdal.Open(str(ziel), gdal.GA_Update)
        ds.BuildOverviews("AVERAGE", [2, 4, 8, 16])
        ds = None
    else:
        gdal.BuildVRT(vrt, dateien, options=gdal.BuildVRTOptions(outputSRS="EPSG:25832", VRTNodata=-9999))
        gdal.Warp(str(ziel), vrt, options=gdal.WarpOptions(
            outputBounds=grenzen, xRes=cfg["res"], yRes=cfg["res"],
            targetAlignedPixels=True, dstSRS="EPSG:25832", srcSRS="EPSG:25832", outputType=gdal.GDT_Float32,
            srcNodata=-9999, dstNodata=-9999, creationOptions=HOEHE_CO))
        if cfg["res"] < 1:  # DGM025: Übersichten, sonst ist die Anzeige träge
            gdal.SetConfigOption("COMPRESS_OVERVIEW", "DEFLATE")
            ds = gdal.Open(str(ziel), gdal.GA_Update)
            ds.BuildOverviews("AVERAGE", [2, 4, 8, 16, 32])
            ds = None
    Path(vrt).unlink(missing_ok=True)
    return len(dateien)


# ------------------------------------------------------------------ Projekt
def stil(vl, name):
    g = vl.geometryType()
    if name in QML:  # Darstellung des LGRB (QML aus dem Download)
        try:
            if vl.loadNamedStyle(QML[name])[1]:
                return
        except Exception:
            pass
    farben = {
        "lubw_naturschutzgebiet": ("#c00000", None), "lubw_landschaftsschutzgebiet": ("#2e7d32", None),
        "lubw_ffh_gebiet": ("#1565c0", None), "lubw_vogelschutzgebiet_spa": ("#6a1b9a", None),
        "lubw_naturdenkmal_flaechenhaft": ("#ad1457", None), "lubw_naturpark": ("#7cb342", None),
        "lubw_biosphaerengebiet": ("#00897b", None), "lubw_wasserschutzgebiet": ("#0277bd", None),
        "lubw_quellenschutzgebiet": ("#4fc3f7", None), "lubw_ueberschwemmungsgebiet": ("#0d47a1", "#90caf9"),
        "lubw_biotopkartierung": ("#d50000", "#ff8a80"), "lubw_ffh_maehwiese": ("#f9a825", "#fff59d"),
        "lubw_moorkataster": ("#5d4037", "#bcaaa4"), "alkis_gebaeude": ("#555555", "#bdbdbd"),
        "untersuchungsgebiet": ("#000000", None), "abrufgebiet": ("#e31a1c", None), "lubw_naturraum": ("#9e9e9e", None),
    }
    rand, fuellung = farben.get(name, ("#616161", None))
    if name.startswith("lgrb_") and name != "lgrb_bk50" and not name.startswith(("lgrb_dbsk", "lgrb_dbodschis")):
        rd = download_renderer(vl)
        if rd:
            vl.setRenderer(rd)
            vl.setOpacity(0.6 if g == Qgis.GeometryType.Polygon else 1.0)
            return
    if g == Qgis.GeometryType.Polygon:
        if name == "alkis_nutzung":
            vl.setRenderer(nutzung_renderer(vl))
            vl.setOpacity(0.6)
            return
        gesbew = next((f for f in vl.fields().names() if f.lower() == "gesbew"), None)
        if name.startswith(("lgrb_dbsk", "lgrb_dbodschis")) and gesbew:
            vl.setRenderer(klassen_renderer(gesbew))
            vl.setOpacity(0.75)
            return
        if name == "lgrb_bk50" and "gesbew_ln_klasse" in vl.fields().names():
            vl.setRenderer(klassen_renderer("gesbew_ln_klasse"))
            vl.setOpacity(0.75)
            bk50_stile(vl)
            return
        sym = QgsFillSymbol.createSimple({
            "color": (QColor(fuellung).name() + "80") if fuellung else "0,0,0,0",
            "style": "solid" if fuellung else "no", "outline_color": rand,
            "outline_width": "0.6" if name.startswith("lubw_") or name == "untersuchungsgebiet" else "0.15"})
        if name == "untersuchungsgebiet":
            sym = QgsFillSymbol.createSimple({"style": "no", "outline_color": "#000000", "outline_width": "0.8",
                                              "outline_style": "dash"})
        if name == "abrufgebiet":  # Schnittschablone
            sym = QgsFillSymbol.createSimple({"style": "no", "outline_color": "#e31a1c", "outline_width": "0.7",
                                              "outline_style": "dash"})
        vl.setRenderer(QgsSingleSymbolRenderer(sym))
    elif g == Qgis.GeometryType.Line:
        vl.setRenderer(QgsSingleSymbolRenderer(QgsLineSymbol.createSimple(
            {"color": "#1e88e5" if "gewaesser" in name else rand, "width": "0.5"})))
    else:
        vl.setRenderer(QgsSingleSymbolRenderer(QgsMarkerSymbol.createSimple(
            {"name": "circle", "color": "#66bb6a" if "streuobst" in name else "#ad1457",
             "size": "1.4" if "streuobst" in name else "2.4", "outline_color": "#1b5e20"})))


def download_renderer(vl, max_klassen=400):
    """LGRB-Download-Tabellen: je Einheit (Kartiereinheit, Kürzel, Gefahr …) eine Farbe, Legende mit Text."""
    import random
    namen = {f.lower(): f for f in vl.fields().names()}
    schl = next((namen[k] for k in ("ke", "kuerzel", "he", "gefahr", "deck", "pgwl", "gle", "tektyp") if k in namen),
                None)
    if not schl:
        return None
    leg = next((namen[k] for k in ("ke_kuleg", "legtxt", "name", "deck", "pgwl", "karst", "ursache") if k in namen
                and namen[k] != schl), None)
    texte = {}
    for f in vl.getFeatures():
        texte.setdefault(f[schl], f[leg] if leg else None)
        if len(texte) > max_klassen:
            return None
    zufall = random.Random(50)
    linie = vl.geometryType() == Qgis.GeometryType.Line
    kats = []
    for wert in sorted(texte, key=lambda v: str(v)):
        farbe = QColor.fromHsv(zufall.randrange(0, 360), zufall.randrange(60, 200), zufall.randrange(150, 250))
        if linie:
            sym = QgsLineSymbol.createSimple({"color": farbe.darker(130).name(), "width": "0.5"})
        elif vl.geometryType() == Qgis.GeometryType.Point:
            sym = QgsMarkerSymbol.createSimple({"name": "circle", "color": farbe.name(), "size": "2.4",
                                                "outline_color": "60,60,60,255"})
        else:
            sym = QgsFillSymbol.createSimple({"color": farbe.name(), "outline_color": "90,60,30,255",
                                              "outline_width": "0.15"})
        text = "" if texte[wert] is None or (isinstance(texte[wert], QVariant) and texte[wert].isNull()) \
            else str(texte[wert])
        kats.append(QgsRendererCategory(wert, sym, f"{wert}: {text[:90]}" if text else str(wert)))
    return QgsCategorizedSymbolRenderer(schl, kats)


def einheiten_renderer(vl):
    """BK50-Einheiten: je Kartiereinheit eine Farbe, Beschriftung = Kartiereinheit + Legendentext."""
    import random
    namen = vl.fields().names()
    ke = next((f for f in namen if f.lower() in ("kartiereinheit", "ke")), namen[0])
    leg = next((f for f in namen if f.lower() in ("legende", "ke_kuleg")), None)
    texte = {}
    for f in vl.getFeatures():
        texte.setdefault(f[ke], f[leg] if leg else None)
    zufall = random.Random(50)  # feste Farben bei jedem Lauf
    kats = []
    for wert in sorted(texte, key=lambda v: str(v)):
        farbe = QColor.fromHsv(zufall.randrange(0, 360), zufall.randrange(60, 160), zufall.randrange(190, 250))
        sym = QgsFillSymbol.createSimple({"color": farbe.name(), "outline_color": "90,60,30,255",
                                          "outline_width": "0.15"})
        text = str(texte[wert] or "")
        kats.append(QgsRendererCategory(wert, sym, f"{wert}: {text[:90]}" if text else str(wert)))
    return QgsCategorizedSymbolRenderer(ke, kats)


# Darstellungen des BK50-Layers (Stilverwaltung des Layers; Rechtsklick › Stile). Der erste ist der Standard.
BK50_STANDARD = "Bodenkundliche Einheiten (BKE, LGRB)"
BK50_STILE = [
    ("Gesamtbewertung Landwirtschaft", "gesbew_ln"), ("Gesamtbewertung Wald", "gesbew_w"),
    ("Natürliche Bodenfruchtbarkeit", "natbod"), ("Sonderstandort für naturnahe Vegetation", "natveg"),
    ("Ausgleichskörper im Wasserkreislauf – Landwirtschaft", "akiwas_ln"),
    ("Ausgleichskörper im Wasserkreislauf – Wald", "akiwas_w"),
    ("Filter und Puffer für Schadstoffe – Landwirtschaft", "fipu_ln"),
    ("Filter und Puffer für Schadstoffe – Wald", "fipu_w"),
    ("Bodenkundliche Einheiten (BKE, LGRB)", None),
]


def bk50_stile(vl):
    """Alle Darstellungen als benannte Stile am BK50-Layer ablegen; aktiv bleibt BK50_STANDARD."""
    sm = vl.styleManager()
    felder = vl.fields().names()
    angelegt = []
    for name, kurz in BK50_STILE:
        if kurz is None:  # Bodenkundliche Einheiten: Original-QML des LGRB, sonst eigene Farben je Einheit
            ok = False
            if QML.get("lgrb_bk50_bke"):
                try:
                    ok = vl.loadNamedStyle(QML["lgrb_bk50_bke"])[1]
                except Exception:
                    ok = False
            if not ok:
                vl.setRenderer(einheiten_renderer(vl))
            vl.setOpacity(0.75)
        else:
            if f"{kurz}_klasse" not in felder:
                continue
            vl.setRenderer(klassen_renderer(f"{kurz}_klasse"))
            vl.setOpacity(0.75)
        if sm.addStyleFromLayer(name):
            angelegt.append(name)
    if not angelegt:
        return []
    sm.setCurrentStyle(BK50_STANDARD if BK50_STANDARD in angelegt else angelegt[0])
    for alt in [s_ for s_ in sm.styles() if s_ not in angelegt]:
        sm.removeStyle(alt)
    return angelegt


def klassen_renderer(feld):
    # geringe Funktionserfüllung rot, hohe grün
    stufen = [(1, 1.5, "#d7191c", "1,0 – < 1,5 (gering)"), (1.5, 2, "#f59053", "1,5 – < 2,0"),
              (2, 2.5, "#fedf9a", "2,0 – < 2,5 (mittel)"), (2.5, 3, "#ffffc0", "2,5 – < 3,0"),
              (3, 3.5, "#a6d96a", "3,0 – < 3,5 (hoch)"), (3.5, 4.01, "#1a9641", "3,5 – 4,0 (sehr hoch)")]
    wurzel = QgsRuleBasedRenderer.Rule(None)
    for a, b, farbe, text in stufen:
        sym = QgsFillSymbol.createSimple({"color": farbe, "outline_color": "60,60,60,255", "outline_width": "0.08"})
        wurzel.appendChild(QgsRuleBasedRenderer.Rule(sym, 0, 0, f'to_real("{feld}") >= {a} AND to_real("{feld}") < {b}', text))
    sym = QgsFillSymbol.createSimple({"color": "0,0,0,0", "outline_color": "120,120,120,255", "outline_width": "0.08"})
    wurzel.appendChild(QgsRuleBasedRenderer.Rule(sym, 0, 0, "", "keine Bewertung", "", True))
    return QgsRuleBasedRenderer(wurzel)


NUTZUNG_FARBEN = {
    "Wald": "#1b7837", "Gehölz": "#5aae61", "Landwirtschaft": "#f6e8a0", "Heide": "#c2a5cf",
    "Moor": "#8c6d31", "Sumpf": "#80cdc1", "Unland": "#d9d9d9", "Fließgewässer": "#4393c3",
    "Stehendes Gewässer": "#2166ac", "Wohnbaufläche": "#f4a582", "Industrie- und Gewerbefläche": "#b2abd2",
    "Fläche gemischter Nutzung": "#fdb863", "Fläche besonderer funktionaler Prägung": "#e08214",
    "Sport-, Freizeit- und Erholungsfläche": "#a6dba0", "Friedhof": "#7fbf7b", "Straßenverkehr": "#969696",
    "Weg": "#bdbdbd", "Platz": "#cccccc", "Bahnverkehr": "#737373", "Tagebau, Grube, Steinbruch": "#a6761d",
    "Halde": "#bf812d", "Bergbaubetrieb": "#8c510a", "Flugverkehr": "#9e9ac8", "Schiffsverkehr": "#92c5de",
}


def nutzung_renderer(vl):
    feld = "objektname" if "objektname" in vl.fields().names() else vl.fields().names()[0]
    werte = sorted({str(f[feld]) for f in vl.getFeatures() if f[feld] is not None})
    kat = []
    for w in werte:
        farbe = NUTZUNG_FARBEN.get(w, "#e0e0e0")
        sym = QgsFillSymbol.createSimple({"color": farbe, "outline_color": "90,90,90,255", "outline_width": "0.05"})
        kat.append(QgsRendererCategory(w, sym, w))
    return QgsCategorizedSymbolRenderer(feld, kat)


def raster_stil(rl, art):
    from qgis.core import QgsSingleBandPseudoColorRenderer, QgsColorRampShader, QgsRasterShader, QgsStyle
    if art in ("dop", "dtk"):
        return
    if art == "cir":  # Falschfarben-Infrarot: Infrarot -> Rot, Rot -> Grün, Grün -> Blau
        from qgis.core import QgsMultiBandColorRenderer
        rl.setRenderer(QgsMultiBandColorRenderer(rl.dataProvider(), 4, 1, 2))
        return
    st = rl.dataProvider().bandStatistics(1)
    if art in ("dgm", "dom"):
        # Einkanal-Graustufen, Schwarz (tief) -> Weiß (hoch), gestreckt auf Min/Max
        from qgis.core import QgsSingleBandGrayRenderer, QgsContrastEnhancement
        gr = QgsSingleBandGrayRenderer(rl.dataProvider(), 1)
        ce = QgsContrastEnhancement(rl.dataProvider().dataType(1))
        ce.setContrastEnhancementAlgorithm(QgsContrastEnhancement.ContrastEnhancementAlgorithm.StretchToMinimumMaximum)
        ce.setMinimumValue(st.minimumValue)
        ce.setMaximumValue(st.maximumValue)
        gr.setContrastEnhancement(ce)
        gr.setGradient(QgsSingleBandGrayRenderer.Gradient.BlackToWhite)
        rl.setRenderer(gr)
        return
    rampe = QgsStyle.defaultStyle().colorRamp("Spectral")
    rampe.invert()
    shader = QgsColorRampShader(st.minimumValue, st.maximumValue, rampe, Qgis.ShaderInterpolationMethod.Linear)
    shader.classifyColorRamp(9)
    rs = QgsRasterShader()
    rs.setRasterShaderFunction(shader)
    rl.setRenderer(QgsSingleBandPseudoColorRenderer(rl.dataProvider(), 1, rs))


# ------------------------------------------------------------------ LGRB-Geoportal (ZIP-Downloads)
def _ortsname(t):
    """Vergleichbarer Orts-/Kreisname: „Neuhausen a.d. Fildern“ = „Neuhausen auf den Fildern“, „Heilbronn Stadt“ =
    „Heilbronn“, „Landkreis Esslingen“ = „Esslingen“."""
    t = re.sub(r"^(land|stadt)?kreis\s+", "", str(t or "").strip().lower())
    t = re.sub(r",?\s*(stadt|universitätsst\w*|stadtkreis)$", "", t)
    t = t.replace("st.", "sankt ").replace("-", " ").replace("ä", "ae").replace("ö", "oe").replace("ü", "ue")
    t = t.replace("ß", "ss")
    t = re.sub(r"(?<!\w)(a\.\s?d\.|a\.|i\.|auf den|auf der|an der|am|an|im|in der|ob|bei|vor dem|unter)(?!\w)",
               " ", t)
    return re.sub(r"\s+", " ", t).strip()


def orte_im_gebiet(rect, info):
    """Land-/Stadtkreise und Gemeinden, die das Abrufgebiet berühren (über die Gemeinden der LGL OGC API).
    Rückgabe {"kreise": [Dateikennung z. B. 116_ES], "gemeinden": {Name}, "kreisnamen": {Name}}."""
    wgs = QgsCoordinateReferenceSystem("EPSG:4326")
    r = QgsCoordinateTransform(CRS, wgs, QgsProject.instance()).transformBoundingBox(rect)
    rahmen = ogr.CreateGeometryFromWkt(f"POLYGON(({r.xMinimum()} {r.yMinimum()},{r.xMaximum()} {r.yMinimum()},"
                                       f"{r.xMaximum()} {r.yMaximum()},{r.xMinimum()} {r.yMaximum()},"
                                       f"{r.xMinimum()} {r.yMinimum()}))")
    nummern, gemeinden, kreisnamen, fehler = set(), set(), set(), None
    try:
        daten = json.loads(hole(f"{OGCAPI}/collections/gemeinde/items", {
            "f": "json", "bbox": f"{r.xMinimum()},{r.yMinimum()},{r.xMaximum()},{r.yMaximum()}", "limit": "500"}))
        for f in daten.get("features", []):
            p = f.get("properties") or {}
            kreis = re.sub(r"\D", "", str(p.get("kreis_id") or ""))
            ziffern = re.sub(r"\D", "", str(p.get("gemeinde_id") or p.get("ags") or p.get("ars") or ""))
            if not (kreis or ziffern):
                continue
            try:
                g = ogr.CreateGeometryFromJson(json.dumps(f["geometry"]))
                if g is not None and not g.Intersects(rahmen):  # Gemeinde nur über ihre BBOX getroffen
                    continue
            except Exception:
                pass
            nummern.add(kreis.zfill(3)[-3:] if kreis else ziffern.zfill(8)[2:5])
            if p.get("gemeinde_name"):
                gemeinden.add(_ortsname(p["gemeinde_name"]))
            if p.get("kreis_name"):
                kreisnamen.add(_ortsname(p["kreis_name"]))
    except Exception as e:
        fehler = e
    if not nummern and info.get("kreis_id"):
        nummern.add(re.sub(r"\D", "", str(info["kreis_id"])).zfill(3)[-3:])
    if not nummern and info.get("gemeinde_id"):
        nummern.add(re.sub(r"\D", "", str(info["gemeinde_id"])).zfill(8)[2:5])
    if not gemeinden and info.get("gemeinde_name"):
        gemeinden.add(_ortsname(info["gemeinde_name"]))
    if not kreisnamen and info.get("kreis_name"):
        kreisnamen.add(_ortsname(info["kreis_name"]))
    if not nummern and fehler:
        raise fehler
    return {"kreise": sorted(KREIS_DATEI[n] for n in nummern if n in KREIS_DATEI), "gemeinden": gemeinden,
            "kreisnamen": kreisnamen}


def zip_laden(url):
    """ZIP aus dem LGRB-Geoportal in Cache\\LGRB laden (nur einmal) und entpacken; Rückgabe: Ordner."""
    quelle_merken(url)
    import shutil
    q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
    datei = q.get("FILENAME") or urllib.parse.urlsplit(url).path.rsplit("/", 1)[-1]  # WFS-Download: FILENAME=…zip
    datei = re.sub(r'[<>:"/\\|?*&=]', "_", datei)
    ziel = CACHE / "LGRB" / (datei if datei.lower().endswith(".zip") else datei + ".zip")
    ordner = ziel.with_suffix("")
    if (ordner / ".fertig").exists():
        return ordner
    ziel.parent.mkdir(parents=True, exist_ok=True)
    if not (ziel.exists() and zipfile.is_zipfile(ziel)):
        teil = ziel.with_name(ziel.name + ".part")
        for i in range(3):
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=TIMEOUT) as r, \
                        open(teil, "wb") as f:
                    shutil.copyfileobj(r, f, 1 << 20)
                break
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                if (isinstance(e, urllib.error.HTTPError) and e.code < 500) or i == 2:
                    teil.unlink(missing_ok=True)
                    raise RuntimeError(f"Download {url}: {e}")
                time.sleep(3 * (i + 1))
        if not zipfile.is_zipfile(teil):
            teil.unlink(missing_ok=True)
            raise RuntimeError(f"Download {url}: keine ZIP-Datei erhalten")
        teil.replace(ziel)
        log(f"   geladen: {ziel.name} ({ziel.stat().st_size / 1e6:.0f} MB, Cache)")
    with zipfile.ZipFile(ziel) as z:
        z.extractall(ordner)
    (ordner / ".fertig").touch()
    return ordner


def _wert(v):
    if v is None or (isinstance(v, QVariant) and v.isNull()):
        return None
    if hasattr(v, "toString") and not isinstance(v, str):
        return v.toString(Qt.DateFormat.ISODate)
    if isinstance(v, (bytes, bytearray)):
        return None
    if isinstance(v, (list, tuple, dict)):
        return json.dumps(v, ensure_ascii=False, default=str)
    return v


def dateien_im_gebiet(e, orte):
    """Download-Dateien eines Geoportal-Produkts, die für das Abrufgebiet gebraucht werden."""
    x = e.get("extra") or {}
    dateien, modus = x.get("dateien") or [], x.get("auswahl")
    if modus == "kreis":
        if not orte["kreise"]:
            raise RuntimeError("Landkreis des Gebiets unbekannt")
        treffer = [d for d in dateien if d.get("kreis") in orte["kreise"]]
        if not treffer:
            raise RuntimeError(f"keine Datei für {', '.join(orte['kreise'])} auf der Produktseite")
        return treffer
    if modus == "gemeinde":
        treffer = []
        # nennt die Tabelle die Kreise, nur Zeilen der Kreise des Gebiets (gleichnamige Gemarkungen anderswo)
        mit_kreis = bool(orte["kreisnamen"]) and any(
            _ortsname(z) in orte["kreisnamen"] for d in dateien for z in d.get("zeile") or [])
        for d in dateien:
            zellen = {_ortsname(z) for z in d.get("zeile") or []}
            if mit_kreis and not zellen & orte["kreisnamen"]:
                continue
            if zellen & orte["gemeinden"]:
                treffer.append(d)
        if not treffer:
            kreise_da = {_ortsname(z) for d in dateien for z in (d.get("zeile") or [])}
            if orte["kreisnamen"] and not orte["kreisnamen"] & kreise_da:
                raise KeineDaten(f"für {', '.join(sorted(n.title() for n in orte['kreisnamen']))} (noch) keine Daten im Geoportal")
            raise KeineDaten("keine Datei für die Gemeinden "
                             f"{', '.join(sorted(orte['gemeinden'])) or '?'} auf der Produktseite")
        return treffer
    if modus == "mappe":
        namen = orte["gemeinden"] | orte["kreisnamen"]
        treffer = [d for d in dateien if any(re.search(rf"(?<!\w){re.escape(n)}(?!\w)", _ortsname(" ".join(
            str(z) for z in d.get("zeile") or []))) for n in namen)]
        if not treffer:
            raise KeineDaten("keine Mappe nennt eine Gemeinde oder einen Kreis des Gebiets")
        return treffer
    return dateien  # landesweit bzw. Pakete ohne Ortsangabe (es wird nach Lage gefiltert)


def raster_im_gebiet(pfad, rect):
    ds = gdal.Open(str(pfad))
    if ds is None:
        return False
    try:
        gt, nx, ny = ds.GetGeoTransform(), ds.RasterXSize, ds.RasterYSize
        quelle = QgsCoordinateReferenceSystem()
        quelle.createFromWkt(ds.GetProjection())
        r = QgsRectangle(gt[0], gt[3] + ny * gt[5], gt[0] + nx * gt[1], gt[3])
        r.normalize()
        if quelle.isValid() and quelle != CRS:
            r = QgsCoordinateTransform(quelle, CRS, QgsProject.instance()).transformBoundingBox(r)
        return r.intersects(rect)
    except Exception:
        return True
    finally:
        ds = None


# kurze Bezeichnungen der Tabellen in den LGRB-Downloads (sonst Name aus dem GeoPackage des LGRB)
# Bezeichnungen der Tabellen/Raster in den LGRB-Downloads (aus den Readme-Dokumenten des LGRB, gekürzt)
TABELLE_KURZ = {
    # GK50 / GÜK
    "geo_gfl": "Geologische Grundflächen", "geo_lin": "Geologische Linien und Bänke",
    "geo_ufl": "Überlagerungsflächen", "geo_tek": "Tektonische Linien",
    "geo_gfl_ge1": "Geologische Grundflächen M 1:1 Mio", "geo_tek_ge1": "Tektonische Linien M 1:1 Mio",
    "geo_gfl_ge2": "Geologische Grundflächen M 1:500 000", "geo_tek_ge2": "Tektonische Linien M 1:500 000",
    "geo_gfl_ge3": "Geologische Grundflächen M 1:200 000", "geo_tek_ge3": "Tektonische Linien M 1:200 000",
    # HK50
    "hyd_gfl": "Hydrogeologische Grundflächen", "hyd_deck": "Hydrogeologische Deckschichten",
    "hyd_gfl_od": "Hydrogeologische Einheiten ohne Deckschichten", "hyd_pgwl": "Porengrundwasserleiter",
    # IGHK50
    "ing_rgk": "Rutschungsgebiete", "ing_rgv": "Steinschlag/Felssturz (Ausbruchgebiete)",
    "ing_setz": "Setzungsgefahr", "ing_jv": "Jahreszeitliche Volumenänderungen",
    "ing_vfg": "Veränderlich feste Gesteine", "ing_heb": "Baugrundhebungen (Ölschiefer)",
    "geo_karst": "Verkarstungsstrukturen", "ing_kgf": "Verkarstungsgefahr",
    # KMR50
    "roh_rfv": "Rohstoffvorkommen", "roh_uek": "Rohstoffvorkommen, vorläufig", "roh_tlr": "Rohstoffvorkommen unter Tage",
    "roh_ume": "Gesteine mit ungünstigen Materialeigenschaften", "roh_kmf": "Kies-/Sandmächtigkeit Oberrheingraben",
    "roh_kmz": "Kies-/Sandmächtigkeit Oberrheingraben, Zusatzangaben", "roh_bo": "Bedeutsame Aufschlüsse und Profile",
    "roh_sl": "Rohstoffgeologische Schnittlinien", "lgrb_roh_rsv_ov": "Bearbeitetes Gebiet",
    "roh_as_ks": "Aussagesicherheit: Kiese, sandig", "roh_as_ks_s": "Aussagesicherheit: Sande",
    "roh_as_ks_m": "Aussagesicherheit: Mürbsandsteine", "roh_as_nst_k": "Aussagesicherheit: Kalksteine",
    "roh_as_nst_v": "Aussagesicherheit: Vulkanite", "roh_as_nst_p": "Aussagesicherheit: Plutonite",
    "roh_as_nst_m": "Aussagesicherheit: Metamorphite", "roh_as_nws": "Aussagesicherheit: Naturwerksteine",
    "roh_as_zrs": "Aussagesicherheit: Zementrohstoffe", "roh_as_suevit": "Aussagesicherheit: Suevit",
    "roh_as_kalkpr": "Aussagesicherheit: Hochreine Kalksteine", "roh_as_zie": "Aussagesicherheit: Ziegeleirohstoffe",
    "roh_as_ers": "Aussagesicherheit: Ölschiefer", "roh_as_sulf": "Aussagesicherheit: Sulfatgesteine",
    "roh_lp_ks_or": "Lagerstättenpotenzial: Kiese Oberrheingraben", "roh_lp_ks_os": "Lagerstättenpotenzial: Kiese",
    "roh_lp_ks_s": "Lagerstättenpotenzial: Sande", "roh_lp_ks_m": "Lagerstättenpotenzial: Mürbsandsteine",
    "roh_lp_nst_k_m": "Lagerstättenpotenzial: Kalksteine Muschelkalk",
    "roh_lp_nst_k_oj": "Lagerstättenpotenzial: Kalksteine Oberjura",
    "roh_lp_nst_v": "Lagerstättenpotenzial: Vulkanite", "roh_lp_nst_p": "Lagerstättenpotenzial: Plutonite",
    "roh_lp_nst_m": "Lagerstättenpotenzial: Metamorphite",
    "roh_lp_kalkpr": "Lagerstättenpotenzial: Hochreine Kalksteine",
    "roh_lp_zrs": "Lagerstättenpotenzial: Zementrohstoffe", "roh_lp_zie": "Lagerstättenpotenzial: Ziegeleirohstoffe",
    "roh_lp_sulf": "Lagerstättenpotenzial: Sulfatgesteine",
    # ROH
    "roh_rgdb_1_a": "Übertägige Gewinnung in Betrieb (Punkte)", "roh_rgdb_1_s": "Übertägige Gewinnung stillgelegt (Punkte)",
    "roh_rgdb_2_a": "Untertägige Gewinnung in Betrieb (Punkte)",
    "roh_rgdb_2_s": "Untertägige Gewinnung stillgelegt (Punkte)",
    "roh_rgf_1": "Übertägige Rohstoffgewinnung (Flächen)", "roh_rgf_2": "Untertägige Rohstoffgewinnung (Flächen)",
    # weitere
    "erd_stat": "Erdbebenmessstationen", "erd_prad": "Prüfbereiche der Erdbebenmessstationen",
    "gtk": "Geotopkataster", "gto": "Geotouristische Objekte",
    "geo_gmpf": "Geomorphologische Flächen", "geo_gmpl": "Geomorphologische Linien",
    "bod_mp": "Musterprofile", "bk50_moor": "Moorböden",
    # Raster Bodenerosion / Schutzfunktion
    "abag": "Bodenabtrag (ABAG) [t/ha·a]", "r_faktor": "R-Faktor (Regenerosivität)",
    "k_faktor": "K-Faktor (Bodenerodierbarkeit)", "s_faktor": "S-Faktor (Hangneigung)",
    "l_faktor": "L-Faktor (Hanglänge)", "c_faktor": "C-Faktor (Bodenbedeckung)",
    "c_faktor_ohne_bewirt": "C-Faktor (Bodenbedeckung, ohne Bewirtschaftung)",
    "hyd_sfges_v1": "Gesamtschutzfunktion (oberster GWL, Variante 1)",
    "hyd_sfubod_v1": "Schutzfunktion unterhalb des Bodens (oberster GWL, Variante 1)",
    "hyd_ogwl_sfv1": "Oberster Grundwasserleiter (Variante 1)",
    "hyd_sfges_v2": "Gesamtschutzfunktion (genutzter GWL, Variante 2)",
    "hyd_sfubod_v2": "Schutzfunktion unterhalb des Bodens (genutzter GWL, Variante 2)",
    "hyd_wwgwl_sfv2": "Wasserwirtschaftlich genutzter Grundwasserleiter (Variante 2)",
    "hyd_sfbod": "Schutzfunktion des Bodens", "hyd_sfkgf": "Verringerte Schutzfunktion durch Verkarstung",
    # Geologisches Landesmodell: weitere Themen
    "lmgrzf": "Grenze Baden-Württemberg", "lmkimmpsf": "Kimmerische Epoche – Schwellen",
    "lmkimmpl": "Kimmerische Epoche – Paläotektonische Lineamente", "lmtektvf": "Tektonische Regionen",
    "lmtekttl": "Tektonische Regionen – Störungen", "lmtektal": "Tektonische Regionen – Benennung der Störungen",
    "lmpgeof": "Ausstrich an der Geländeoberfläche", "lmkrsltuef": "Geologie an der Grundgebirgsoberfläche"}

# Geologisches Landesmodell (dGU500): Tabellennamen lm<Einheit><Thema><Art>
GU500_EINHEIT = [("kaem", "Känozoikum"), ("kae", "Känozoikum"), ("rco", "Oberkarbon/Rotliegend"), ("jo", "Oberjura"),
                 ("jm", "Mitteljura"), ("ju", "Unterjura"), ("kimm", "Kimmerische Epoche"), ("kr", "Grundgebirge"),
                 ("tekt", "Tektonische Regionen"), ("t", "Tertiär"),
                 ("k", "Keuper"), ("m", "Muschelkalk"), ("s", "Buntsandstein"), ("z", "Zechstein")]
GU500_ART = [("il", "Isolinien"), ("bp", "Belegpunkte"), ("hp", "Raumlagewerte"), ("tal", "Beschriftung"),
             ("pal", "Beschriftung"), ("tl", "Störungen"), ("pf", "Beschriftung"), ("fl", "Grenzlinien"),
             ("vf", "Verbreitung"), ("uef", "Verbreitung Oberjura"), ("scf", "Geologie im Ausstrich"),
             ("bf", "Flächen"), ("sf", "Flächen"), ("f", "Flächen"), ("l", "Linien")]


def tabellen_name(ln, titel=None):
    """Kurze Bezeichnung einer Download-Tabelle (bzw. eines Rasters)."""
    ln_ = ln.lower()
    if ln_ in TABELLE_KURZ:
        return TABELLE_KURZ[ln_]
    basis = re.sub(r"_v$", "", ln_)  # IGHK50: ing_rgk_v
    if basis in TABELLE_KURZ:
        return TABELLE_KURZ[basis]
    m = re.fullmatch(r"lm([a-z]+)", ln_)
    if m:
        rest = m.group(1)
        einheit = next(((k, n) for k, n in GU500_EINHEIT if rest.startswith(k)), None)
        if einheit:
            rest = rest[len(einheit[0]):]
            thema = "Schichtlagerung (Basis)" if rest.startswith("slb") else "Oberfläche" if \
                rest.startswith("slt") else "Restmächtigkeit" if \
                rest.startswith("ms") else "Mächtigkeit" if rest.startswith("mp") else ""
            art = next((n for k, n in GU500_ART if rest.endswith(k)), "")
            return " – ".join(x for x in (einheit[1], thema, art) if x)
    return titel or ln


def geoportal_download(e, orte, rect, gebiet, gpkg, ordner, name, fuer_projekt, raster):
    """Ein Produkt des LGRB-Geoportals: die passenden ZIPs laden, alle Tabellen (GeoPackage/Shape) und Raster
    (GeoTIFF) auf das Abrufgebiet beschränkt übernehmen. Anzeigename = offizieller Produktname (bei mehreren
    Tabellen ergänzt um den Tabellennamen). Rückgabe [(Layername, Objekte, URL)]."""
    lizenz = e.get("lizenz") or LIZ_LGRB
    dateien = dateien_im_gebiet(e, orte)
    if len(dateien) > 1:
        log(f"   {e['key']}: {len(dateien)} Download-Dateien")
    ordner_zip = [(d.get("kreis") or "", d["url"], zip_laden(d["url"])) for d in dateien]
    ergebnis = []
    # Raster
    gruppen = {}
    for k, u, d in ordner_zip:
        for p in sorted(list(d.rglob("*.tif")) + list(d.rglob("*.tiff"))):
            if not raster_im_gebiet(p, rect):
                continue
            teil = re.sub(re.escape(k), "", p.stem, flags=re.I).strip("_- ") if k else p.stem
            gruppen.setdefault(teil, []).append(str(p))
    for teil, quellen in gruppen.items():
        zusatz = "" if len(gruppen) == 1 else "_" + re.sub(r"[^\w\-]", "_", teil)
        ziel = ordner / f"{e['key']}{zusatz}_{name}.tif"
        ds = gdal.Warp(str(ziel), quellen, format="GTiff", dstSRS="EPSG:25832",
                       outputBounds=(rect.xMinimum(), rect.yMinimum(), rect.xMaximum(), rect.yMaximum()),
                       creationOptions=["COMPRESS=DEFLATE", "TILED=YES"])
        if ds is None:
            raise RuntimeError(f"Raster {teil} nicht zuschneidbar")
        ds = None
        qml = next((q_ for _, _, d in ordner_zip for q_ in d.rglob("*.qml")
                    if q_.stem.lower() in (teil.lower(), Path(quellen[0]).stem.lower())), None)
        if qml:
            QML[str(ziel)] = str(qml)
        if len(gruppen) == 1:
            raster.append((ziel, e["titel"], "lgrb", e["gruppe"], lizenz))
        else:  # eigene Untergruppe je Produkt
            raster.append((ziel, tabellen_name(teil), "lgrb", f"{e['gruppe']}|{e['titel']}", lizenz))
        ergebnis.append((ziel.name, 1, ordner_zip[0][1]))
    # Vektoren
    tabellen = zip_tabellen(ordner_zip, rect, gebiet)
    for ln, t in tabellen.items():
        lname_ = e["key"] if len(tabellen) == 1 else f"{e['key']}_{re.sub(r'[^0-9a-z]', '_', ln)}"
        titel = e["titel"]
        gruppe = e["gruppe"]
        if len(tabellen) > 1:  # mehrere Tabellen: Untergruppe je Produkt, Layer mit Tabellenbezeichnung
            kurz = tabellen_name(ln, t.get("titel"))
            titel += f" – {kurz}"
            gruppe = f"{e['gruppe']}|{e['titel']}"
            LAYERNAME[lname_] = kurz
        if not t["obj"]:
            ergebnis.append((lname_, 0, t["url"]))
            continue
        n = in_gpkg(gpkg, lname_, t["geom"], t["felder"], t["obj"])
        TITEL[lname_] = titel
        if t.get("qml"):
            QML[lname_] = str(t["qml"])
        fuer_projekt.append((lname_, gruppe, lizenz))
        ergebnis.append((lname_, n, t["url"]))
    if not ergebnis:
        raise RuntimeError("weder GeoPackage/Shape noch GeoTIFF im Download")
    return ergebnis


def bk50_download(kreise, rect, gebiet):
    # (kreise = Dateikennungen der Land-/Stadtkreise)
    """BK50 (Tabelle bod_ke) aus dem LGRB-Geoportal für die Kreise des Abrufgebiets.
    Rückgabe (Geometrietyp, Feldtypen, [(Geometrie, Attribute)])."""
    if not kreise:
        raise RuntimeError("Landkreis des Gebiets unbekannt")
    ordner_zip = [(k, BK50_ZIP.format(kreis=k), zip_laden(BK50_ZIP.format(kreis=k))) for k in kreise]
    tabellen = zip_tabellen(ordner_zip, rect, gebiet)
    t = tabellen.get("bod_ke") or next((t for t in tabellen.values() if t["geom"] == Qgis.GeometryType.Polygon),
                                       None)
    if t is None:
        raise RuntimeError(f"Tabelle bod_ke nicht im Download (gefunden: {', '.join(tabellen) or 'nichts'})")
    if t.get("qml"):  # Darstellung der Bodenkundlichen Einheiten des LGRB (maps\\bod_ke.qml)
        QML["lgrb_bk50_bke"] = str(t["qml"])
    return t["geom"], t["felder"], t["obj"]


def zip_tabellen(ordner_zip, rect, gebiet):
    """Alle Geometrie-Tabellen der GeoPackages in den entpackten ZIPs, auf das Abrufgebiet beschränkt, an
    Kreisgrenzen doppelte Objekte entfernt. Rückgabe {tabelle: {geom, felder, obj, wkb, url}}."""
    tabellen = {}
    for k, u, d in ordner_zip:
        dateien = sorted(d.rglob("*.gpkg")) + sorted(d.rglob("*.shp"))
        for p in dateien:
            titel = {}
            if p.suffix.lower() == ".gpkg":
                ds = ogr.Open(str(p))
                namen = [ds.GetLayer(i).GetName() for i in range(ds.GetLayerCount())] if ds else []
                try:  # offizielle Tabellennamen (gpkg_contents.identifier)
                    r_ = ds.ExecuteSQL("SELECT table_name, identifier FROM gpkg_contents")
                    for f_ in r_ or []:
                        if f_.GetField(1) and f_.GetField(1) != f_.GetField(0):
                            titel[f_.GetField(0)] = f_.GetField(1)
                    ds.ReleaseResultSet(r_)
                except Exception:
                    pass
                ds = None
                quellen = [(ln, f"{p}|layername={ln}") for ln in namen]
            else:
                quellen = [(p.stem, str(p))]
            for ln, uri in quellen:
                vl = QgsVectorLayer(uri, ln, "ogr")
                gt = vl.geometryType() if vl.isValid() else None
                if gt not in (Qgis.GeometryType.Polygon, Qgis.GeometryType.Line, Qgis.GeometryType.Point):
                    continue  # reine Tabellen (z. B. Legenden) nicht übernehmen
                schl = re.sub(re.escape(k), "", ln, flags=re.I).strip("_- ").lower() if k else ln.lower()
                schl = re.sub(r"[_\-]\d{2,}$", "", schl)  # Gemarkungs-/Blattnummer im Tabellennamen
                schl = re.sub(r"_?shp$", "", schl)
                qmls = sorted(d.rglob("*.qml"), key=lambda q_: -len(q_.stem))
                qml = next((q_ for q_ in qmls if q_.stem.lower() in (ln.lower(), schl)), None) or next(
                    (q_ for q_ in qmls if ln.lower().startswith(q_.stem.lower() + "_")), None)
                t = tabellen.setdefault(schl or ln.lower(), {"geom": gt, "felder": {}, "obj": [], "wkb": set(),
                                                             "url": u, "titel": titel.get(ln), "qml": qml})
                if gt != t["geom"]:
                    continue
                for fld in vl.fields():
                    typ = fld.type() if fld.type() in (T.Int, T.LongLong, T.Double) \
                        else T.String
                    t["felder"][fld.name()] = typ if t["felder"].get(fld.name(), typ) == typ else T.String
                hin = rueck = None
                if vl.crs().isValid() and vl.crs() != CRS:
                    hin = QgsCoordinateTransform(CRS, vl.crs(), QgsProject.instance())
                    rueck = QgsCoordinateTransform(vl.crs(), CRS, QgsProject.instance())
                anfrage = QgsFeatureRequest().setFilterRect(hin.transformBoundingBox(rect) if hin else rect)
                feldnamen = vl.fields().names()
                for f in vl.getFeatures(anfrage):
                    g = f.geometry()
                    if g is None or g.isEmpty():
                        continue
                    g = QgsGeometry(g)
                    if rueck:
                        g.transform(rueck)
                    if QgsWkbTypes.isCurvedType(g.wkbType()):
                        g = QgsGeometry(g.constGet().segmentize())
                    g.get().dropZValue()
                    g.get().dropMValue()
                    if not g.intersects(gebiet):
                        continue
                    g.convertToMultiType()
                    w = bytes(g.asWkb())
                    if w in t["wkb"]:  # an Kreisgrenzen doppelt
                        continue
                    t["wkb"].add(w)
                    t["obj"].append((g, {fn: _wert(f[fn]) for fn in feldnamen}))
    return tabellen


def projekt_schreiben(gpkg, qgz, gruppen, gebiet, raster=()):
    projekt = QgsProject.instance()
    projekt.clear()
    projekt.setCrs(CRS)
    wurzel = projekt.layerTreeRoot()
    reihenfolge = ["Gebiet", "Schutzgebiete", "Biotope und Arten", "Wasser", "Boden",
                   "Nutzung (ALKIS)", "Kataster (ALKIS)", "Bezugsräume", "Relief", "Hintergrund"]
    knoten = {g: wurzel.addGroup(g) for g in reihenfolge}

    def gruppen_knoten(gruppe):
        """Gruppe im Projekt; „Obergruppe|Untergruppe“ = Untergruppe je LGRB-Produkt. Neue Gruppen aus dem
        Dienstkatalog vor „Relief“, ausgeblendet und zugeklappt."""
        if gruppe in knoten:
            return knoten[gruppe]
        if "|" in gruppe:
            oben, unten = gruppe.split("|", 1)
            knoten[gruppe] = gruppen_knoten(oben).addGroup(unten)
        else:
            knoten[gruppe] = wurzel.insertGroup(wurzel.children().index(knoten["Relief"]), gruppe)
            knoten[gruppe].setItemVisibilityChecked(False)
        knoten[gruppe].setExpanded(False)
        return knoten[gruppe]

    for name, gruppe, lizenz in gruppen:
        vl = QgsVectorLayer(f"{gpkg}|layername={name}", LAYERNAME.get(name) or TITEL.get(name, name), "ogr")
        if not vl.isValid():
            continue
        stil(vl, name)
        if name in LUBW_DIENSTE:
            herkunft = lubw_stile.anwenden(vl, LUBW_DIENSTE[name], UA)
            log(f"   Darstellung {name}: " + (f"wie LUBW-Kartenviewer ({herkunft})" if herkunft
                                               else "Standard (LUBW-Stil nicht verfügbar)"))
        vl.setAttribution(lizenz)
        try:  # Stil(e) im GeoPackage ablegen; mehrere benannte Stile (BK50) alle, der aktive als Standard
            sm = vl.styleManager()
            aktiv = sm.currentStyle()
            if len(sm.styles()) > 1:
                for s_ in sm.styles():
                    sm.setCurrentStyle(s_)
                    vl.saveStyleToDatabase(s_, f"{TITEL.get(name, name)} – {s_}", s_ == aktiv, "")
                sm.setCurrentStyle(aktiv)
            else:
                vl.saveStyleToDatabase(name, "Grundlagen (gebiet_abrufen)", True, "")
        except Exception:
            pass
        projekt.addMapLayer(vl, False)
        n = gruppen_knoten(gruppe).addLayer(vl)
        if gruppe in ("Kataster (ALKIS)", "Bezugsräume") or name == "lgrb_bk50" or \
                (name.startswith("lgrb_") and not name.startswith(("lgrb_dbodschis", "lgrb_dbsk"))):
            n.setItemVisibilityChecked(False)
    dop_lokal = False
    for r_ in raster:
        pfad, titel, art = r_[:3]
        rl = QgsRasterLayer(str(pfad), titel, "gdal")
        if not rl.isValid():
            continue
        if str(pfad) in QML and rl.loadNamedStyle(QML[str(pfad)])[1]:
            pass  # Darstellung des LGRB (mitgelieferte QML)
        else:
            raster_stil(rl, art)
        rl.setAttribution(r_[4] if len(r_) > 4 else LIZ_LGL)
        projekt.addMapLayer(rl, False)
        if len(r_) > 3 and r_[3]:  # Raster aus dem Dienstkatalog (LGRB-Download): eigene Gruppe, ausgeblendet
            gruppen_knoten(r_[3]).addLayer(rl).setItemVisibilityChecked(False)
            rl.setOpacity(0.7)
            continue
        if art == "dop":
            knoten["Hintergrund"].addLayer(rl)
            dop_lokal = True
            continue
        if art in ("cir", "dtk"):  # Infrarot-Luftbild und topographische Karten: Hintergrund, ausgeblendet
            knoten["Hintergrund"].addLayer(rl).setItemVisibilityChecked(False)
            continue
        rl.setOpacity(1.0 if art in ("dgm", "dom") else 0.7)
        knoten["Relief"].addLayer(rl).setItemVisibilityChecked(False)
    uri = f"contextualWMSLegend=0&crs=EPSG:25832&dpiMode=7&featureCount=10&format=image/jpeg&layers=IMAGES_DOP_20_RGB&styles=&url={DOP}"
    ohne_wms = OPTIONEN.get("--ohne-hintergrund")
    dop = QgsRasterLayer(uri, "Luftbild DOP20 (LGL, WMS)", "wms") if not ohne_wms else None
    if dop is not None and dop.isValid():
        dop.setAttribution(LIZ_LGL)
        projekt.addMapLayer(dop, False)
        knoten["Hintergrund"].addLayer(dop).setItemVisibilityChecked(not dop_lokal)
    osm = None if ohne_wms else QgsRasterLayer(
        "type=xyz&url=https://tile.openstreetmap.org/{z}/{x}/{y}.png&zmax=19&zmin=0", "OpenStreetMap", "wms")
    if osm is not None and osm.isValid():
        osm.setAttribution("© OpenStreetMap-Mitwirkende")
        projekt.addMapLayer(osm, False)
        knoten["Hintergrund"].addLayer(osm).setItemVisibilityChecked(False)
    for g, k in list(knoten.items()):
        if not k.children():
            wurzel.removeChildNode(k)
    r = gebiet.boundingBox()
    r.grow(150)
    projekt.viewSettings().setDefaultViewExtent(QgsReferencedRectangle(r, CRS))
    if not projekt.write(str(qgz)):
        raise RuntimeError("QGIS-Projekt konnte nicht gespeichert werden")
    lyrx_export(projekt, qgz)


# ------------------------------------------------------------------ Ablauf
def main():
    args = sys.argv[1:]

    def opt(name, standard=None):
        if name in args:
            i = args.index(name)
            wert = args[i + 1]
            del args[i:i + 2]
            return wert
        return standard

    puffer = float(opt("--puffer", "500"))
    grenze = opt("--grenze")
    name = opt("--name")
    nur = set((opt("--nur") or "alkis,lgrb,lubw,dgm").split(","))
    mit_dom = "--dom" in args
    if mit_dom:
        args.remove("--dom")
    mit_dop = "--dop" in args
    if mit_dop:
        args.remove("--dop")
    if "--bk50einheiten" in args:  # ältere Aufrufe: BK50 ist jetzt ein einziger Layer
        args.remove("--bk50einheiten")
    zuschneiden = "--zuschneiden" in args
    for schalter in ("--ohne-schablone", "--plangebiet-layer", "--ohne-hintergrund"):
        OPTIONEN[schalter] = schalter in args
        if OPTIONEN[schalter]:
            args.remove(schalter)
    if zuschneiden:
        args.remove("--zuschneiden")
    auswahl = opt("--layer")
    auswahl = {x.strip() for x in auswahl.split(",") if x.strip()} if auswahl else None
    if auswahl is not None:
        nur = {"alkis", "lgl", "ogcapi", "lgrb", "lubw", "dgm"}
        mit_dom, mit_dop = "dom1" in auswahl, "dop20" in auswahl
        if auswahl & {"lgrb_bk50_voll", "lgrb_bk50_einheiten", "lgrb_dbk50"}:  # BK50: eigener Layer lgrb_bk50
            auswahl.add("lgrb_bk50")
        if "lgrb_bsk" in auswahl:  # ältere Projekte: Bodenschätzung jetzt aus dem Geoportal
            auswahl |= {"lgrb_dbsk", "lgrb_dbodschis"}

    def gewaehlt(n):
        return auswahl is None or n in auswahl

    # weitere Layer aus dem Dienstkatalog (dienste_katalog.py), nur wenn ausdrücklich gewählt
    katalog = opt("--katalog")
    downloads = []  # LGRB-Geoportal-Downloads (ZIP je Land-/Stadtkreis, je Gemarkung oder landesweit)
    if katalog and auswahl:
        feste = {l[1] for l in LAYER}
        bekannt = {(l[3], l[4]) for l in LAYER}
        bk50_typen = set()
        lizenz = {"lubw": LIZ_LUBW, "alkis": LIZ_LGL, "lgl": LIZ_LGL, "ogcapi": LIZ_LGL, "lgrb": LIZ_LGRB}
        projekt_gruppen = {"Schutzgebiete", "Wasser", "Boden", "Bezugsräume", "Biotope und Arten"}
        for e in json.loads(Path(katalog).read_text(encoding="utf-8")).get("eintraege", []):
            if e["key"] not in auswahl or e["key"] in feste or (e["url"], e["typ"]) in bekannt \
                    or e.get("typ") in bk50_typen:
                continue
            # Gruppe im QGIS-Projekt: vorhandene Themengruppe, sonst „<Anbieter> – <Gruppe>“
            pg = e["gruppe"] if e["gruppe"] in projekt_gruppen else \
                "Biotope und Arten" if e["gruppe"] == "Biotope, Arten, Moore" else \
                "Boden" if e["gruppe"] == "Bodenkunde" else f"{e['anbieter']} – {e['gruppe']}"
            e = dict(e, gruppe=pg)
            if e["key"] == "lgrb_dbk50":  # BK50: eigener Ablauf (Bodenfunktionen), Layer lgrb_bk50
                TITEL["lgrb_bk50"] = e["titel"]
                continue
            if e["quelle"] == "lgrb_geoportal":
                downloads.append(e)
                continue
            LAYER.append((e["quelle"], e["key"], pg, e["url"], e["typ"], e["limit"], e.get("extra") or {},
                          e.get("lizenz") or lizenz.get(e["quelle"], "")))
            if e["quelle"] == "lubw":
                LUBW_DIENSTE[e["key"]] = e["url"].split("/wfs/")[1].split("/")[0]

    opt_projekt = opt("--projektordner")
    opt_grundlagen = opt("--grundlagen")
    opt_cache = opt("--cache")
    if opt_cache:
        global CACHE
        CACHE = Path(opt_cache)
    gemeinde = args[0] if args else None
    if not gemeinde and not grenze:
        print(__doc__)
        sys.exit(1)

    app = QgsApplication([], False)
    app.initQgis()
    start = time.time()
    log(f"Gebietsabruf {datetime.now():%d.%m.%Y %H:%M}")

    AKTUELL[0] = "untersuchungsgebiet"
    if grenze:
        flaeche = gebiet_aus_datei(Path(grenze))
        name = name or Path(grenze).stem
        log(f"Untersuchungsgebiet aus Datei {grenze}: {flaeche.area() / 1e4:.1f} ha")
        info = {}
    else:
        erg = gebiet_aus_ogcapi(gemeinde)
        if erg is None:
            raise RuntimeError(f"Gemeinde {gemeinde} in der OGC API (Basis-DLM) nicht gefunden – Schreibweise prüfen "
                               f"oder --grenze verwenden")
        flaeche, info = erg
        name = name or gemeinde
        log(f"Gemeinde {info.get('gemeinde_name')} ({info.get('kreis_name')}), AGS {info.get('gemeinde_id')}: "
            f"{flaeche.area() / 1e4:.1f} ha (Basis-DLM, LGL OGC API)")
    name = re.sub(r"[^\w\-]", "_", name)
    # Abrufgebiet: Rechteck = Bounding Box des Gebiets, je Seite um den Puffer vergrößert
    rect = flaeche.boundingBox()
    rect.grow(max(puffer, 0))
    gebiet = QgsGeometry.fromRect(rect)
    if zuschneiden:
        ZUSCHNITT.append(QgsGeometry(gebiet))
        log("Objekte werden auf das Abrufgebiet zugeschnitten (Flächen/Linien am Rand abgeschnitten)")
    log(f"Rechteck {puffer:.0f} m um die Bounding Box -> Abrufgebiet {rect.width() / 1000:.2f} × "
        f"{rect.height() / 1000:.2f} km = {gebiet.area() / 1e4:.1f} ha, "
        f"BBOX {rect.xMinimum():.0f}, {rect.yMinimum():.0f}, {rect.xMaximum():.0f}, {rect.yMaximum():.0f}")

    projektordner = Path(opt_projekt) if opt_projekt else BASIS / name
    projektordner.mkdir(parents=True, exist_ok=True)
    ordner = Path(opt_grundlagen) if opt_grundlagen else projektordner  # Ziel aller Grundlagen-Dateien
    ordner.mkdir(parents=True, exist_ok=True)
    log(f"Grundlagen-Ordner: {ordner}; Cache: {CACHE}")
    gpkg = ordner / f"Grundlagen_{name}.gpkg"
    if gpkg.exists():
        gpkg.unlink()
    tmp = Path(tempfile.mkdtemp(prefix="abruf_"))
    zeilen, fuer_projekt = [], []

    # Untersuchungsgebiet selbst
    g0 = QgsGeometry(flaeche)
    g0.convertToMultiType()
    in_gpkg(gpkg, "untersuchungsgebiet", Qgis.GeometryType.Polygon,
            {"name": T.String, "quelle": T.String, "puffer_m": T.Double},
            [(g0, {"name": info.get("gemeinde_name", name), "quelle": "Datei " + grenze if grenze else
                   "ATKIS Basis-DLM (LGL OGC API)", "puffer_m": puffer})])
    if OPTIONEN.get("--plangebiet-layer"):  # Umriss des Plangebiets (sonst nur intern)
        LAYERNAME["untersuchungsgebiet"] = "Plangebiet"
        fuer_projekt.append(("untersuchungsgebiet", "Gebiet", LIZ_LGL))
    g1 = QgsGeometry(gebiet)
    g1.convertToMultiType()
    in_gpkg(gpkg, "abrufgebiet", Qgis.GeometryType.Polygon, {"puffer_m": T.Double, "flaeche_ha": T.Double},
            [(g1, {"puffer_m": puffer, "flaeche_ha": round(gebiet.area() / 1e4, 1)})])
    if not OPTIONEN.get("--ohne-schablone"):  # Schnittschablone = tatsächliches Abrufrechteck
        LAYERNAME["abrufgebiet"] = "Schnittschablone"
        fuer_projekt.append(("abrufgebiet", "Gebiet", LIZ_LGL))

    bk50_objekte = None
    for quelle, lname_, gruppe, url, typ, limit, extra, lizenz in LAYER:
        if quelle not in nur or not gewaehlt(lname_):
            continue
        AKTUELL[0] = lname_
        t0 = time.time()
        try:
            typen = [typ] if typ else erster_typ(url)
            alle = []
            geomtyp, feldtypen = None, {}
            for t in typen:
                dateien = ogc_kacheln(url, rect, tmp, lname_) if quelle == "ogcapi" else \
                    wfs_kacheln(url, t, rect, gebiet, limit, extra, tmp, lname_)
                gt, ft, obj = kacheln_lesen(dateien, gebiet, lname_)
                if obj and len(typen) > 1:
                    for _, a in obj:
                        a["wfs_typ"] = t
                    ft["wfs_typ"] = T.String
                if obj:
                    if geomtyp is None:
                        geomtyp = gt
                    if gt == geomtyp:
                        for k, v in ft.items():
                            feldtypen[k] = v if feldtypen.get(k, v) == v else T.String
                        alle += obj
                    else:
                        log(f"   Hinweis: Typ {t} hat anderen Geometrietyp, nicht übernommen")
            if alle:
                n = in_gpkg(gpkg, lname_, geomtyp, feldtypen, alle)
                fuer_projekt.append((lname_, gruppe, lizenz))
            else:
                n = 0
            zeilen.append((lname_, quelle, url, ", ".join(typen), n, round(time.time() - t0, 1), "ok", lizenz))
            log(f"{lname_:45s} {n:6d} Objekte  ({time.time() - t0:.1f} s)")
        except Exception as e:  # ein ausgefallener Dienst soll den Rest nicht verhindern
            zeilen.append((lname_, quelle, url, typ or "", 0, round(time.time() - t0, 1), f"FEHLER: {e}"[:250], lizenz))
            log(f"{lname_:45s} FEHLER: {e}")

    # Kreise und Gemeinden des Abrufgebiets (Auswahl der Download-Dateien des LGRB-Geoportals), einmal bestimmen
    _orte = []

    def orte():
        if not _orte:
            alt, AKTUELL[0] = AKTUELL[0], "orte"
            _orte.append(orte_im_gebiet(rect, info))
            AKTUELL[0] = alt
            log(f"LGRB-Geoportal: Kreise im Abrufgebiet: {', '.join(_orte[0]['kreise']) or 'keine gefunden'}; "
                f"Gemeinden: {len(_orte[0]['gemeinden'])}")
        return _orte[0]

    def kreis_liste():
        return orte()["kreise"]

    # BK50 aus dem LGRB-Geoportal (Bodenfunktionen als Attribute)
    if "lgrb" in nur and gewaehlt("lgrb_bk50"):
        AKTUELL[0] = "lgrb_bk50 (Quelle)"
        t0 = time.time()
        try:
            bk50_objekte = bk50_download(kreis_liste(), rect, gebiet)
            zeilen.append(("lgrb_bk50 (Quelle)", "lgrb_geoportal", BK50_ZIP, "bod_ke", len(bk50_objekte[2]),
                           round(time.time() - t0, 1), "ok", LIZ_LGRB))
            log(f"{'BK50 (LGRB-Download, bod_ke)':45s} {len(bk50_objekte[2]):6d} Objekte  ({time.time() - t0:.0f} s)")
        except Exception as e:
            bk50_objekte = None
            zeilen.append(("lgrb_bk50 (Quelle)", "lgrb_geoportal", BK50_ZIP, "bod_ke", 0, round(time.time() - t0, 1),
                           f"FEHLER: {e}"[:250], LIZ_LGRB))
            log(f"{'BK50 (LGRB-Download)':45s} FEHLER: {e}")

    # BK50: ein Layer, vollflächig, Bodenfunktionen aus den Attributen des Downloads
    if bk50_objekte and bk50_objekte[2]:
        geomtyp, feldtypen, alle = bk50_objekte
        zusatz = bk50_funktionen(feldtypen, alle)
        n = in_gpkg(gpkg, "lgrb_bk50", geomtyp, feldtypen, alle, zusatz)
        TITEL.setdefault("lgrb_bk50", "BK50 – Bodenkarte")
        fuer_projekt.append(("lgrb_bk50", "Boden", LIZ_LGRB))
        log(f"{'lgrb_bk50':45s} {n:6d} Objekte  (BK50 je Landkreis, mit Bodenfunktionen)")

    raster = []
    if downloads:
        try:
            orte_ = orte()
        except Exception as e:
            orte_ = {"kreise": [], "gemeinden": set(), "kreisnamen": set()}
            log(f"LGRB-Geoportal: Kreise/Gemeinden nicht bestimmbar ({e})")
        for e in downloads:
            AKTUELL[0] = e["key"]
            t0 = time.time()
            try:
                leer = 0
                for lname_, n, url_ in geoportal_download(e, orte_, rect, gebiet, gpkg, ordner, name, fuer_projekt,
                                                          raster):
                    zeilen.append((lname_, "lgrb_geoportal", url_, "Download", n, round(time.time() - t0, 1), "ok",
                                   e.get("lizenz") or LIZ_LGRB))
                    if n:
                        log(f"{lname_:45s} {n:6d} Objekte  ({e['titel'][:60]}, {time.time() - t0:.0f} s)")
                    else:
                        leer += 1
                if leer:
                    log(f"{e['key']:45s} {leer} Tabelle(n) ohne Objekte im Abrufgebiet ({e['titel'][:60]})")
            except KeineDaten as ex:
                zeilen.append((e["key"], "lgrb_geoportal", e["url"], "Download", 0, round(time.time() - t0, 1),
                               f"keine Daten: {ex}"[:250], e.get("lizenz") or LIZ_LGRB))
                log(f"{e['key']:45s} keine Daten: {ex}")
            except Exception as ex:
                zeilen.append((e["key"], "lgrb_geoportal", e["url"], "Download", 0, round(time.time() - t0, 1),
                               f"FEHLER: {ex}"[:250], e.get("lizenz") or LIZ_LGRB))
                log(f"{e['key']:45s} FEHLER: {ex}")
    if "dgm" in nur:
        for produkt, cfg in ODP_PRODUKTE.items():
            if auswahl is not None:
                if produkt not in auswahl:
                    continue
            elif not ((produkt == "dgm1") or (produkt == "dom1" and mit_dom) or (produkt == "dop20" and mit_dop)):
                continue
            titel, art = cfg["titel"], cfg["art"]
            t0 = time.time()
            ziel = ordner / f"{produkt.upper()}_{name}.tif"
            AKTUELL[0] = ziel.name
            try:
                anzahl = odp_raster(produkt, rect, ziel, gebiet)
                raster.append((ziel, titel, art))
                einheit = "5×5-km-Kacheln" if cfg["raster"] == 5 else "1-km-Kacheln"
                zeilen.append((ziel.name, "lgl", f"{ODP_BASIS}/{cfg['pfad']}/", f"{anzahl} {einheit}", anzahl,
                               round(time.time() - t0, 1), "ok", LIZ_LGL))
                log(f"{ziel.name:45s} aus {anzahl} {einheit}, {ziel.stat().st_size / 1e6:.0f} MB "
                    f"({time.time() - t0:.0f} s)")
            except Exception as e:
                zeilen.append((ziel.name, "lgl", "opengeodata.lgl-bw.de", produkt, 0, round(time.time() - t0, 1),
                               f"FEHLER: {e}"[:250], LIZ_LGL))
                log(f"{ziel.name:45s} FEHLER: {e}")

    # Protokoll-Tabelle
    tab = QgsVectorLayer("None", "abrufprotokoll", "memory")
    tab.dataProvider().addAttributes([QgsField(n, t) for n, t in (
        ("layer", T.String), ("quelle", T.String), ("url", T.String),
        ("wfs_typ", T.String), ("objekte", T.Int), ("sekunden", T.Double),
        ("status", T.String), ("lizenz", T.String), ("abruf", T.String))])
    tab.updateFields()
    jetzt = datetime.now().isoformat(timespec="seconds")
    fs = []
    for z in zeilen:
        f = QgsFeature(tab.fields())
        f.setAttributes(list(z) + [jetzt])
        fs.append(f)
    tab.dataProvider().addFeatures(fs)
    o = QgsVectorFileWriter.SaveVectorOptions()
    o.driverName, o.layerName = "GPKG", "abrufprotokoll"
    o.actionOnExistingFile = QgsVectorFileWriter.ActionOnExistingFile.CreateOrOverwriteLayer
    QgsVectorFileWriter.writeAsVectorFormatV3(tab, str(gpkg), QgsProject.instance().transformContext(), o)

    if TITEL:  # offizielle Namen auch im GeoPackage (gpkg_contents.identifier), z. B. für die Erfassungsvorlage
        try:
            import sqlite3
            with sqlite3.connect(str(gpkg)) as db:
                db.executemany("UPDATE gpkg_contents SET identifier = ? WHERE table_name = ?",
                               [(t, n) for n, t in TITEL.items()])
        except Exception as e:
            log(f"Hinweis: Anzeigenamen nicht im GeoPackage gespeichert ({e})")

    qgz = ordner / f"Grundlagen_{name}.qgz"
    projekt_schreiben(gpkg, qgz, fuer_projekt, gebiet, raster)
    log(f"\nGeoPackage: {gpkg}\nQGIS-Projekt: {qgz}\nLaufzeit {time.time() - start:.0f} s")
    (ordner / f"Abrufprotokoll_{name}.txt").write_text("\n".join(protokoll), encoding="utf-8")
    AKTUELL[0] = None
    try:
        ziel_q = ordner / f"Datenquellen_{name}.txt"
        ziel_q.write_text(datenquellen_text(name, grenze, info, puffer, rect, zeilen), encoding="utf-8")
        log(f"Datenquellen: {ziel_q}")
    except Exception as e:
        log(f"Hinweis: Datenquellen-Datei nicht geschrieben ({e})")
    import shutil
    shutil.rmtree(tmp, ignore_errors=True)  # GML-Zwischendateien
    beenden()



QUELLE_TEXT = {"alkis": "LGL – ALKIS (WFS)", "lgl": "LGL", "ogcapi": "LGL – OGC API Features",
               "lubw": "LUBW (WFS)", "lgrb": "LGRB", "lgrb_geoportal": "LGRB-Geoportal (Download)"}


def datenquellen_text(name, grenze, info, puffer, rect, zeilen):
    """Textdatei mit den exakten Datenquellen: je Layer Anbieter, Dienst, Objektart, Quellenvermerk und jede
    tatsächlich ausgeführte Abfrage bzw. jede geladene Datei (URL)."""
    z = [f"DATENQUELLEN – Abruf {name}", "=" * 78,
         f"Abgerufen am:   {datetime.now():%d.%m.%Y %H:%M} Uhr",
         f"Werkzeug:       GeoLoader (LB) {_version()}, gebiet_abrufen.py",
         "Bezugssystem:   ETRS89 / UTM Zone 32N (EPSG:25832)",
         "Gebiet:         " + (f"Datei {grenze}" if grenze else
                                f"Gemeinde {info.get('gemeinde_name')} ({info.get('kreis_name')}), "
                                f"AGS {info.get('gemeinde_id')} – ATKIS Basis-DLM über LGL OGC API"),
         f"Abrufgebiet:    Rechteck {rect.xMinimum():.0f}, {rect.yMinimum():.0f}, {rect.xMaximum():.0f}, "
         f"{rect.yMaximum():.0f} (Bounding Box + {puffer:.0f} m je Seite)", ""]
    gezeigt = set()

    def anfragen(schluessel):
        for k in sorted(ANFRAGEN, key=len, reverse=True):
            if k not in gezeigt and (schluessel == k or schluessel.startswith(k + "_")):
                gezeigt.add(k)
                return ANFRAGEN[k]
        return []

    if ANFRAGEN.get("untersuchungsgebiet"):
        z += ["Untersuchungsgebiet (Gemeindegrenze)", "-" * 78, "  Quellenvermerk: " + LIZ_LGL, "  Abfragen:"]
        z += [f"    {u}" for u in ANFRAGEN["untersuchungsgebiet"]] + [""]
        gezeigt.add("untersuchungsgebiet")
    lizenzen = []
    for lname_, quelle, url, typ, n, _sek, status, lizenz in zeilen:
        titel = TITEL.get(lname_) or LAYERNAME.get(lname_) or lname_
        z += [f"{titel}" + (f"  [{lname_}]" if titel != lname_ else ""), "-" * 78,
              f"  Anbieter:       {QUELLE_TEXT.get(quelle, quelle)}",
              f"  Dienst/Quelle:  {url}"]
        if typ:
            z.append(f"  Objektart:      {typ}")
        z += [f"  Ergebnis:       {n} Objekte, {status}", f"  Quellenvermerk: {lizenz}"]
        liste = anfragen(lname_)
        if liste:
            z.append(f"  Abfragen/Downloads ({len(liste)}):")
            z += [f"    {u}" for u in liste]
        z.append("")
        if lizenz and lizenz not in lizenzen:
            lizenzen.append(lizenz)
    if ANFRAGEN.get("orte"):
        z += ["Hilfsabfragen (Kreise/Gemeinden für die LGRB-Downloads)", "-" * 78]
        z += [f"    {u}" for u in ANFRAGEN["orte"]] + [""]
    z += ["Quellenvermerke (zur Angabe in Plänen und Berichten)", "-" * 78] + [f"  {l}" for l in lizenzen]
    z += ["", "Lizenz dl-de/by-2-0: https://www.govdata.de/dl-de/by-2-0"]
    return "\n".join(z) + "\n"


def lyrx_export(projekt, qgz):
    """Zusätzlich ArcGIS-Pro-Layerdatei (.lyrx) mit Gruppen und Symbolisierung neben das QGIS-Projekt legen."""
    try:
        import arcgis_export
        ziel = Path(qgz).with_suffix(".lyrx")
        n, ohne = arcgis_export.lyrx_schreiben(projekt, ziel)
        log(f"ArcGIS-Pro-Layerdatei: {ziel} ({n} Layer"
            + (f"; nicht übertragbar: {', '.join(ohne)}" if ohne else "") + ")")
    except Exception as e:  # die .lyrx ist eine Zugabe und darf den Lauf nicht abbrechen
        log(f"ArcGIS-Pro-Layerdatei konnte nicht erstellt werden: {e}")


def beenden():
    """Sauber beenden: den Prozess direkt verlassen. app.exitQgis() stürzt unter Windows
    nach dem Speichern teils mit einer Zugriffsverletzung ab (Exit-Code -1073741819), obwohl alles geschrieben
    ist; die Ergebnisse sind zu diesem Zeitpunkt vollständig auf der Platte."""
    import os
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(0)


if __name__ == "__main__":
    main()
