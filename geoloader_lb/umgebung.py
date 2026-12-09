"""Umgebung des Plugins: Arbeitsordner, Python-Programm für die Werkzeuge, Laden der Ergebnisse als Layer.

Die eigentliche Arbeit (Abruf, Dienstkatalog) erledigen die Skripte in werkzeuge\\. Sie laufen
als eigener Prozess mit dem Python, das QGIS mitbringt – so bleibt QGIS bedienbar, ein Fehler im Abruf reißt
QGIS nicht mit, und es werden keine zusätzlichen Python-Pakete gebraucht.
"""
import os
import sys
from pathlib import Path

from qgis.core import (
    Qgis, QgsApplication, QgsLayerTreeGroup, QgsLayerTreeLayer, QgsProject, QgsSettings, QgsTolerance,
    QgsVectorLayer, QgsEditorWidgetSetup,
)


def _version():
    """Versionsnummer aus metadata.txt, damit Fenstertitel und Menü immer die installierte Version zeigen."""
    try:
        for zeile in (Path(__file__).resolve().parent / "metadata.txt").read_text(encoding="utf-8").splitlines():
            if zeile.startswith("version="):
                return zeile.split("=", 1)[1].strip()
    except OSError:
        pass
    return "?"


VERSION = _version()
TITEL = f"GeoLoader V{VERSION} (LB)"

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


HIER = Path(__file__).resolve().parent
WERKZEUGE = HIER / "werkzeuge"
SCHLUESSEL = "geoloader_lb/"


# ---------------------------------------------------------------- Einstellungen
def einstellung(name, standard=""):
    return QgsSettings().value(SCHLUESSEL + name, standard)


def einstellung_setzen(name, wert):
    QgsSettings().setValue(SCHLUESSEL + name, wert)


def arbeitsordner():
    """Ordner für Einstellungen, Dienstkatalog, LUBW-Stile, Cache und (Vorschlag) Projekte.
    Liegt bewusst außerhalb des Plugin-Ordners, der bei jedem Plugin-Update ersetzt wird."""
    p = einstellung("arbeitsordner", "")
    if p:
        return Path(p)
    alt = Path.home() / "Landschaftsplanung_BW"  # Arbeitsordner der Vorversion (Katalog, Cache) weiter nutzen
    return alt if alt.is_dir() and not (Path.home() / "GeoLoader_LB").exists() else Path.home() / "GeoLoader_LB"


def katalog_datei():
    return arbeitsordner() / "Einstellungen" / "dienste_katalog.json"


def zuletzt_datei():
    return arbeitsordner() / "Einstellungen" / "zuletzt.json"


# ---------------------------------------------------------------- Python aus QGIS
def qgis_wurzel():
    """Installationsordner (…\\QGIS 3.40.10 bzw. C:\\OSGeo4W), sonst None (Linux/macOS)."""
    p = Path(QgsApplication.prefixPath())  # …\apps\qgis-ltr
    if p.parent.name.lower() == "apps":
        return p.parent.parent
    return None


def python_programm():
    """(Programm, Beschreibung) zum Starten eines Werkzeug-Skripts.

    Reihenfolge: in den Einstellungen gewählt -> python-qgis(-ltr).bat der laufenden QGIS-Installation (Windows,
    setzt alle Pfade wie Tool_v2) -> python.exe neben QGIS mit der Umgebung von QGIS -> python3 (Linux/macOS)."""
    eigen = einstellung("python", "")
    if eigen and Path(eigen).exists():
        return eigen, "eingestellt"
    wurzel = qgis_wurzel()
    if wurzel is not None and sys.platform.startswith("win"):
        ltr = "ltr" in Path(QgsApplication.prefixPath()).name.lower()
        namen = ["python-qgis-ltr.bat", "python-qgis.bat", "python-qgis-qt6.bat"] if ltr else \
            ["python-qgis.bat", "python-qgis-qt6.bat", "python-qgis-ltr.bat"]
        for n in namen:
            if (wurzel / "bin" / n).exists():
                return str(wurzel / "bin" / n), "QGIS-Startdatei"
    for kandidat in (Path(sys.prefix) / "python.exe", Path(sys.prefix) / "python3.exe",
                     Path(sys.prefix) / "bin" / "python3", Path(sys.executable)):
        if kandidat.exists() and "qgis" not in kandidat.name.lower():
            return str(kandidat), "Python neben QGIS"
    return "python3", "python3 aus dem Suchpfad"


def prozess_umgebung():
    """Umgebungsvariablen für die Werkzeuge (zusätzlich zur Umgebung von QGIS)."""
    env = {
        "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8", "PYTHONWARNINGS": "ignore",
        "LPBW_DATEN": str(arbeitsordner()),
        "QGIS_PREFIX_PATH": QgsApplication.prefixPath(),
    }
    # Pfade von QGIS mitgeben (wichtig, falls python.exe direkt statt der .bat benutzt wird)
    pfade = [p for p in sys.path if p and Path(p).is_dir() and "plugins" not in p.lower()]
    alt = os.environ.get("PYTHONPATH", "")
    env["PYTHONPATH"] = os.pathsep.join(dict.fromkeys(pfade + ([alt] if alt else [])))
    return env


# ---------------------------------------------------------------- Ergebnisse als Layer laden
def _stile_kopieren(alt, neu):
    """Alle benannten Stile (Stilverwaltung, z. B. die Darstellungen der BK50) auf die Kopie übertragen."""
    q, z = alt.styleManager(), neu.styleManager()
    if len(q.styles()) < 2:
        return
    for s_ in q.styles():
        if s_ in z.styles():
            z.removeStyle(s_) if s_ != z.currentStyle() else None
        if s_ not in z.styles():
            z.addStyle(s_, q.style(s_))
    z.setCurrentStyle(q.currentStyle())
    for s_ in [s_ for s_ in z.styles() if s_ not in q.styles()]:
        z.removeStyle(s_)


def _layer_kopieren(knoten, ziel, projekt, neu_ids, auswahl=None):
    """Knoten von knoten nach ziel kopieren. auswahl = Namen von Gruppen/Layern, die übernommen werden
    (eine gewählte Gruppe ganz); None = alles. Gruppen ohne gewählten Inhalt werden nicht angelegt."""
    for kind in knoten.children():
        ganz = auswahl is None or kind.name() in auswahl
        if isinstance(kind, QgsLayerTreeGroup):
            g = ziel.addGroup(kind.name())
            g.setItemVisibilityChecked(kind.itemVisibilityChecked())
            g.setExpanded(kind.isExpanded())
            _layer_kopieren(kind, g, projekt, neu_ids, None if ganz else auswahl)
            if not g.children():
                ziel.removeChildNode(g)
        elif isinstance(kind, QgsLayerTreeLayer) and kind.layer() is not None and ganz:
            alt = kind.layer()
            neu = alt.clone()
            neu.setName(alt.name())
            _stile_kopieren(alt, neu)
            neu_ids[alt.id()] = neu
            projekt.addMapLayer(neu, False)
            k = ziel.addLayer(neu)
            k.setItemVisibilityChecked(kind.itemVisibilityChecked())
            k.setExpanded(False)


def qgz_einfuegen(qgz, gruppenname, auswahl=None, oben=True):
    """Layer eines .qgz mit Gruppen, Darstellung und Formularen als eigene Gruppe in das aktuelle Projekt.
    Eine vorhandene Gruppe gleichen Namens wird ersetzt. Gibt die neuen Layer zurück."""
    quelle = QgsProject()
    if not quelle.read(str(qgz)):
        raise RuntimeError(f"{qgz} konnte nicht gelesen werden")
    ziel = QgsProject.instance()
    wurzel = ziel.layerTreeRoot()
    alt = wurzel.findGroup(gruppenname)
    if alt is not None:
        for kl in alt.findLayers():
            if kl.layer() is not None:
                ziel.removeMapLayer(kl.layer().id())
        wurzel.removeChildNode(alt)
    gruppe = wurzel.insertGroup(0, gruppenname) if oben else wurzel.addGroup(gruppenname)
    neu_ids = {}
    _layer_kopieren(quelle.layerTreeRoot(), gruppe, ziel, neu_ids, auswahl)
    # Auswahllisten (ValueRelation) auf die kopierten Tabellen umstellen
    for neu in neu_ids.values():
        if not isinstance(neu, QgsVectorLayer):
            continue
        for i, feld in enumerate(neu.fields()):
            ws = feld.editorWidgetSetup()
            if ws.type() == "ValueRelation":
                cfg = dict(ws.config())
                ziel_vl = neu_ids.get(cfg.get("Layer"))
                if ziel_vl is not None:
                    cfg.update({"Layer": ziel_vl.id(), "LayerName": ziel_vl.name(), "LayerSource": ziel_vl.source()})
                    neu.setEditorWidgetSetup(i, QgsEditorWidgetSetup("ValueRelation", cfg))
    if not ziel.crs().isValid():
        ziel.setCrs(quelle.crs())
    quelle.clear()
    return list(neu_ids.values())


SAMMELGRUPPE = "GeoLoader"


def in_sammelgruppe(gruppenname, ziel_name=SAMMELGRUPPE):
    """Ebene Hinzufügen: alle Layer der (temporären) Gruppe gruppenname flach – ohne Untergruppen – oben in die
    Gruppe „GeoLoader“ verschieben. Die Gruppe wird bei Bedarf einmalig oben im Projekt angelegt. Layer, deren
    Name dort schon vorkommt, bekommen den Zusatz „(2)“, „(3)“ …; vorhandene Layer bleiben unverändert."""
    wurzel = QgsProject.instance().layerTreeRoot()
    quelle = wurzel.findGroup(gruppenname)
    if quelle is None:
        return
    ziel = next((g for g in wurzel.children() if isinstance(g, QgsLayerTreeGroup) and g.name() == ziel_name), None)
    if ziel is None:
        ziel = wurzel.insertGroup(0, ziel_name)
    vorhanden = {k.name() for k in ziel.findLayers()}
    knoten = [k for k in quelle.findLayers() if k.layer() is not None]
    for i, k in enumerate(knoten):
        vl = k.layer()
        name, n = vl.name(), 2
        while name in vorhanden:
            name, n = f"{vl.name()} ({n})", n + 1
        vorhanden.add(name)
        vl.setName(name)
        neu = ziel.insertLayer(i, vl)
        neu.setItemVisibilityChecked(k.itemVisibilityChecked())
        neu.setExpanded(False)
    ziel.setItemVisibilityChecked(True)
    ziel.setExpanded(True)
    quelle.parent().removeChildNode(quelle)


def dateiname(text):
    """Layername als Dateiname (Windows-taugliche Zeichen, Umlaute bleiben)."""
    import re
    t = re.sub(r'[<>:"/\\|?*]+', "-", text).strip(" .-")
    return re.sub(r"\s+", " ", t) or "Layer"


def _ganzzahl_wandler():
    """Ganzzahlfelder als 64-Bit mit 18 Stellen, Kommazahlen mit 24 Stellen (6 Nachkomma) schreiben (sonst gehen lange IDs wie 1169003000024 im Shapefile
    verloren, weil der Treiber nur 9–10 Stellen anlegt)."""
    from qgis.core import QgsField, QgsVectorFileWriter

    class Wandler(QgsVectorFileWriter.FieldValueConverter):
        def fieldDefinition(self, feld):
            if feld.type() in (T.Int, T.LongLong, T.UInt, T.ULongLong):
                return QgsField(feld.name(), T.LongLong, "integer64", 18, 0)
            if feld.type() == T.Double:  # 24 Stellen, davon 6 Nachkommastellen (13-stellige IDs passen)
                return QgsField(feld.name(), T.Double, "double", 24, 6)
            return QgsField(feld)

        def convert(self, index, wert):
            return wert

        def clone(self):
            return Wandler()

    return Wandler()


def stil_felder_umbenennen(vl, umbenannt):
    """Feldnamen im ganzen Stil ersetzen (Regeln, Klassifizierung, Beschriftung, Ausdrücke), weil das Shapefile
    sie auf 10 Zeichen kürzt – z. B. Regel to_real("gesbew_ln_klasse") -> to_real("gesbew_ln_")."""
    import re
    from qgis.PyQt.QtXml import QDomDocument
    doc = QDomDocument()
    fehler = vl.exportNamedStyle(doc)
    if fehler:
        return False
    xml = doc.toString()
    for alt in sorted(umbenannt, key=len, reverse=True):  # lange Namen zuerst
        xml = re.sub(r"(?<![\w])" + re.escape(alt) + r"(?![\w])", umbenannt[alt], xml)
    neu = QDomDocument()
    if not neu.setContent(xml):
        return False
    ok = vl.importNamedStyle(neu)
    return ok[0] if isinstance(ok, tuple) else bool(ok)


# Teildateien eines Shapefiles (werden beim Ersetzen alle gelöscht, auch die Darstellung daneben)
SHP_TEILE = (".shp", ".shx", ".dbf", ".prj", ".cpg", ".qml", ".sld", ".qix", ".sbn", ".sbx")


def als_shapefiles(layer, ort, ersetzen_fragen, log):
    """Vektorlayer aus dem GeoPackage als <Layername>.shp (UTF-8, mit .qml) nach ort schreiben und die Layer im
    Projekt auf die Shapefiles umstellen. Darstellung bleibt; gekürzte Feldnamen werden im Stil nachgezogen."""
    from qgis.core import QgsDataProvider, QgsVectorFileWriter
    ort = Path(ort)
    projekt = QgsProject.instance()
    plan = []
    for vl in layer:
        if isinstance(vl, QgsVectorLayer) and vl.providerType() == "ogr" and \
                vl.source().split("|")[0].lower().endswith(".gpkg"):
            plan.append([vl, ort / f"{dateiname(vl.name())}.shp"])
    # gleiche Namen innerhalb des Abrufs
    gesehen = {}
    for p in plan:
        n = gesehen.get(p[1].name.lower(), 0) + 1
        gesehen[p[1].name.lower()] = n
        if n > 1:
            p[1] = p[1].with_name(f"{p[1].stem}_{n}.shp")
    vorhanden = [p[1].name for p in plan if p[1].exists()]
    ersetzen = bool(vorhanden) and ersetzen_fragen(vorhanden)
    for p in plan:
        ziel = p[1]
        if not ziel.exists():
            continue
        if ersetzen:
            alt = str(ziel).lower().replace("\\", "/")
            ids = [l.id() for l in projekt.mapLayers().values() if l not in [q[0] for q in plan]
                   and l.source().split("|")[0].lower().replace("\\", "/") == alt]
            projekt.removeMapLayers(ids)
            for e in SHP_TEILE:
                ziel.with_suffix(e).unlink(missing_ok=True)
        else:
            i = 2
            while ziel.with_name(f"{p[1].stem}_{i}.shp").exists():
                i += 1
            p[1] = ziel.with_name(f"{p[1].stem}_{i}.shp")
    ergebnis = [vl for vl in layer if vl not in [q[0] for q in plan]]
    for vl, ziel in plan:
        opt = QgsVectorFileWriter.SaveVectorOptions()
        opt.driverName = "ESRI Shapefile"
        opt.fileEncoding = "UTF-8"
        wandler = _ganzzahl_wandler()
        opt.fieldValueConverter = wandler
        alte_felder = vl.fields().names()
        erg = QgsVectorFileWriter.writeAsVectorFormatV3(vl, str(ziel), projekt.transformContext(), opt)
        if erg[0] != QgsVectorFileWriter.WriterError.NoError:
            log(f"FEHLER: {ziel.name} nicht geschrieben ({erg[1]}) – Layer bleibt im GeoPackage")
            ergebnis.append(vl)
            continue
        neu = QgsVectorLayer(str(ziel), "neu", "ogr")
        neue_felder = neu.fields().names()
        umbenannt = {a: n for a, n in zip(alte_felder, neue_felder) if a != n} \
            if len(alte_felder) == len(neue_felder) else {}
        del neu
        vl.setDataSource(str(ziel), vl.name(), "ogr", QgsDataProvider.ProviderOptions(), False)
        sm = vl.styleManager()
        aktiv = sm.currentStyle()
        stile = sm.styles()
        for s_ in stile:  # alle benannten Stile (z. B. BK50) anpassen, nicht nur den aktiven
            sm.setCurrentStyle(s_)
            if umbenannt:
                stil_felder_umbenennen(vl, umbenannt)
            if len(stile) > 1 and s_ != aktiv:  # weitere Stile als eigene Datei daneben
                vl.saveNamedStyle(str(ziel.with_name(f"{ziel.stem}_{dateiname(s_)}.qml")))
        sm.setCurrentStyle(aktiv)
        vl.saveNamedStyle(str(ziel.with_suffix(".qml")))  # Standardstil, lädt QGIS automatisch mit
        vl.triggerRepaint()
        ergebnis.append(vl)
        log(f"Shapefile: {ziel.name}" + (f"  (Feldnamen gekürzt: {len(umbenannt)})" if umbenannt else ""))
    return ergebnis
