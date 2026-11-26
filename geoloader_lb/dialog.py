"""Dialog des Plugins GeoLoader V1.0 (LB) (aus der Eingabemaske von Tool_v2 abgeleitet).

Zwei Ebenen:
  1. Neues Projekt  – kein Projekt geöffnet: Daten abrufen und daraus ein neues QGIS-Projekt
                      <Speicherort>\\<Name>\\<Name>.qgz anlegen und öffnen.
  2. Hinzufügen     – ein Projekt ist geöffnet: die gewählten Layer abrufen und flach in die Gruppe „GeoLoader“
                      des geöffneten Projekts laden (Dateien direkt am gewählten Speicherort).
Die Arbeit erledigt werkzeuge\\gebiet_abrufen.py als eigener Prozess mit dem Python von QGIS.
"""
import json
import re
import shutil
from datetime import datetime
from pathlib import Path

from qgis.core import (
    Qgis, QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsDataProvider, QgsFeature, QgsGeometry, QgsMapLayerProxyModel,
    QgsProject, QgsRasterLayer, QgsVectorFileWriter, QgsVectorLayer,
)
from qgis.gui import QgsMapLayerComboBox
from qgis.PyQt.QtCore import QProcess, QProcessEnvironment, Qt, QTimer, QUrl
from qgis.PyQt.QtGui import QColor, QDesktopServices, QFont, QTextCursor
from qgis.PyQt.QtWidgets import (
    QButtonGroup, QCheckBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFormLayout, QGridLayout,
    QGroupBox, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton,
    QRadioButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from . import umgebung as U

TITEL = "GeoLoader V1.0 (LB)"
GEO_FILTER = "Geodaten (*.shp *.gpkg *.geojson *.json *.dxf *.kml);;Alle Dateien (*)"
CRS = QgsCoordinateReferenceSystem("EPSG:25832")

# Datengrundlagen: Anbieter -> Gruppe -> (Layer-Schlüssel für gebiet_abrufen.py --layer, Bezeichnung, -).
# Dazu kommen alle weiteren Layer aus dem Dienstkatalog (dienste_katalog.py) in dieselben Gruppen.
ANBIETER = [("LGL", "LGL – Landesamt für Geoinformation und Landentwicklung"),
            ("LGRB", "LGRB – Landesamt für Geologie, Rohstoffe und Bergbau"),
            ("LUBW", "LUBW – Landesanstalt für Umwelt")]
DATEN = {
    "LGL": [
        ("ALKIS (Liegenschaftskataster)", [
            ("alkis_nutzung", "Tatsächliche Nutzung", True), ("alkis_gebaeude", "Gebäude", True),
            ("alkis_flurstueck", "Flurstücke", True), ("alkis_strasse_gewann", "Straßen und Gewanne", True)]),
        ("Topographische Karten (Open GeoData)", [
            ("dtk10", "DTK10 Topographische Karte 1:10 000", False),
            ("dtk25", "DTK25 Topographische Karte 1:25 000", False)]),
        ("Luftbilder (Open GeoData)", [
            ("dop20", "DOP20 Luftbild 20 cm, Echtfarben (ca. 250 MB Download je 4 km²)", False),
            ("dop20rgbi", "DOP20 Luftbild 20 cm, Infrarot/CIR (ca. 340 MB Download je 4 km²)", False)]),
        ("Höhenmodelle (Open GeoData)", [
            ("dgm1", "DGM1 Geländemodell 1 m", False),
            ("dgm025", "DGM025 Geländemodell 0,25 m (ca. 150 MB Download je 4 km²)", False),
            ("dom1", "DOM1 Oberflächenmodell 1 m", False)]),
    ],
    "LGRB": [],  # alle Produkte kommen aus dem LGRB-Geoportal (Dienstkatalog)
    "LUBW": [
        ("Schutzgebiete", [
            ("lubw_naturschutzgebiet", "Naturschutzgebiete", True),
            ("lubw_landschaftsschutzgebiet", "Landschaftsschutzgebiete", True),
            ("lubw_ffh_gebiet", "FFH-Gebiete", True), ("lubw_vogelschutzgebiet_spa", "Vogelschutzgebiete", True),
            ("lubw_naturdenkmal_flaechenhaft", "Naturdenkmale (flächenhaft)", True),
            ("lubw_naturdenkmal_einzelgebilde", "Naturdenkmale (Einzelgebilde)", True),
            ("lubw_naturpark", "Naturparke", True), ("lubw_biosphaerengebiet", "Biosphärengebiete", True)]),
        ("Wasser", [
            ("lubw_wasserschutzgebiet", "Wasserschutzgebiete", True),
            ("lubw_quellenschutzgebiet", "Quellenschutzgebiete", True),
            ("lubw_ueberschwemmungsgebiet", "Überschwemmungsgebiete (HQ100)", True),
            ("lubw_gewaessernetz_awgn", "Gewässernetz (AWGN)", True),
            ("lubw_stehendes_gewaesser_awgn", "Stehende Gewässer (AWGN)", True)]),
        ("Biotope, Arten, Moore", [
            ("lubw_biotopkartierung", "Offenland-/Waldbiotopkartierung (§ 30)", True),
            ("lubw_ffh_maehwiese", "FFH-Mähwiesen", True),
            ("lubw_streuobsterhebung_fernerkundung", "Streuobst (Fernerkundung)", True),
            ("lubw_moorkataster", "Moorkataster", True)]),
        ("Bezugsräume", [
            ("lubw_naturraum", "Naturräume", True),
            ("lubw_vorkommensgebiet_gebietseigener_gehoelze", "Vorkommensgebiete gebietseigener Gehölze", True),
            ("lubw_ursprungsgebiet_gebietseigenen_saatguts", "Ursprungsgebiete gebietseigenen Saatguts", True)]),
    ],
}
# Reihenfolge der Gruppen im Auswahlbaum je Anbieter (Gruppen aus dem Dienstkatalog, die hier fehlen, folgen
# alphabetisch; „Weitere“ und „Blattschnitte“ stehen immer am Ende)
REIHENFOLGE = {
    "LGL": ["ALKIS (Liegenschaftskataster)", "Verwaltungsgrenzen (ATKIS Basis-DLM)",
            "Topographische Karten (Open GeoData)", "Luftbilder (Open GeoData)", "Höhenmodelle (Open GeoData)",
            "Festpunkte (AFIS)"],
    "LGRB": ["Bodenkunde", "Geologie", "Hydrogeologie", "Ingenieurgeologie", "Rohstoffgeologie", "Geotourismus",
             "Geophysik", "Erdbeben"],
    "LUBW": ["Schutzgebiete", "Biotope, Arten, Moore", "Wasser", "Klima, Lärm, Luft, Energie",
             "Abfall, Altlasten, Anlagen", "Bezugsräume"],
}
FEST = {k for gruppen in DATEN.values() for _, e in gruppen for k, _, _ in e}
# Keine Vorauswahl: alle Layer starten ohne Häkchen (die True/False-Werte in DATEN werden nicht verwendet)
FEST_TYPEN = {"nora:v_al_tatsaechliche_nutzung", "nora:v_al_gebaeude", "nora:v_al_flurstueck",
              "nora:v_al_strasse_gewann"}


def jetzt():
    return f"{datetime.now():%Y%m%d_%H%M%S}"


def json_lesen(pfad, standard):
    try:
        return json.loads(Path(pfad).read_text(encoding="utf-8"))
    except Exception:
        return standard


def sauberer_name(t):
    return re.sub(r"[^\w\-]", "_", (t or "").strip())


def vektor_schreiben(vl, ziel, nur_auswahl=False):
    """Layer (bzw. Auswahl) als GeoPackage in EPSG:25832 schreiben."""
    ziel = Path(ziel)
    ziel.parent.mkdir(parents=True, exist_ok=True)
    opt = QgsVectorFileWriter.SaveVectorOptions()
    opt.driverName = "GPKG"
    opt.layerName = ziel.stem
    opt.onlySelectedFeatures = nur_auswahl
    if vl.crs().isValid() and vl.crs() != CRS:
        opt.ct = QgsCoordinateTransform(vl.crs(), CRS, QgsProject.instance())
    ctx = QgsProject.instance().transformContext()
    if hasattr(QgsVectorFileWriter, "writeAsVectorFormatV3"):
        erg = QgsVectorFileWriter.writeAsVectorFormatV3(vl, str(ziel), ctx, opt)
    else:
        erg = QgsVectorFileWriter.writeAsVectorFormatV2(vl, str(ziel), ctx, opt)
    if erg[0] != QgsVectorFileWriter.WriterError.NoError:
        raise RuntimeError(f"{ziel} konnte nicht geschrieben werden: {erg[1] if len(erg) > 1 else erg[0]}")
    return ziel


# ---------------------------------------------------------------- Einstellungen
class EinstellungenDialog(QDialog):
    def __init__(self, eltern):
        super().__init__(eltern)
        self.setWindowTitle(f"{TITEL} – Einstellungen")
        self.resize(760, 200)
        f = QFormLayout(self)
        self.ordner = Pfadfeld("Arbeitsordner für Dienstkatalog, LUBW-Stile und Cache (DGM/DOP-Kacheln, "
                               "LGRB-Downloads). Liegt außerhalb des Plugin-Ordners.")
        self.ordner.setzen(str(U.arbeitsordner()))
        f.addRow("Arbeitsordner", self.ordner)
        self.python = Pfadfeld("Nur nötig, wenn die automatische Erkennung nicht klappt: python-qgis-ltr.bat bzw. "
                               "python-qgis.bat im bin-Ordner von QGIS", False, "Programme (*.bat *.exe);;Alle (*)")
        self.python.setzen(U.einstellung("python", ""))
        self.python.edit.setPlaceholderText("leer = automatisch")
        f.addRow("Python-Programm", self.python)
        prog, art = U.python_programm()
        f.addRow("Automatisch erkannt", QLabel(f"{prog}  ({art})"))
        k = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        k.accepted.connect(self.speichern)
        k.rejected.connect(self.reject)
        f.addRow(k)

    def speichern(self):
        U.einstellung_setzen("arbeitsordner", self.ordner.edit.text().strip())
        U.einstellung_setzen("python", self.python.edit.text().strip())
        self.accept()


# ---------------------------------------------------------------- Bausteine
class Pfadfeld(QWidget):
    """Eingabefeld mit Durchsuchen. Solange nicht von Hand geändert, folgt es dem Vorschlag (auto)."""

    def __init__(self, tooltip, ordner=True, filter_=""):
        super().__init__()
        self.ordner, self.filter_, self.auto = ordner, filter_, True
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.edit = QLineEdit()
        self.edit.setToolTip(tooltip)
        self.edit.textEdited.connect(self._hand)
        k = QPushButton("…")
        k.setToolTip("Durchsuchen")
        k.setMaximumWidth(32)
        k.clicked.connect(self.waehlen)
        lay.addWidget(self.edit, 1)
        lay.addWidget(k)

    def _hand(self, _):
        self.auto = False

    def vorschlag(self, pfad):
        if self.auto:
            self.edit.setText(str(pfad))

    def setzen(self, text, auto=False):
        self.auto = auto
        self.edit.setText(text or "")

    def waehlen(self):
        start = self.edit.text() or str(Path.home())
        if self.ordner:
            p = QFileDialog.getExistingDirectory(self, "Ordner wählen", start)
        else:
            p, _ = QFileDialog.getOpenFileName(self, "Datei wählen", start, self.filter_)
        if p:
            self.edit.setText(str(Path(p)))
            self.auto = False

    def pfad(self):
        t = self.edit.text().strip()
        return Path(t) if t else None


class LayerWahl(QWidget):
    """Polygonlayer aus dem Projekt (optional nur gewählte Objekte) und Knopf zum Zeichnen eines neuen Gebiets."""

    def __init__(self, iface, titel, leer_erlaubt=False):
        super().__init__()
        self.iface, self.titel = iface, titel
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.combo = QgsMapLayerComboBox()
        self.combo.setFilters(Qgis.LayerFilter.PolygonLayer)
        self.combo.setAllowEmptyLayer(leer_erlaubt)
        if leer_erlaubt:
            self.combo.setLayer(None)
        self.nur_auswahl = QCheckBox("nur gewählte")
        self.nur_auswahl.setToolTip("Nur die gewählten Objekte des Layers verwenden")
        zeichnen = QPushButton("Zeichnen")
        zeichnen.setToolTip(f"Neuen Layer „{titel}“ (EPSG:25832) anlegen und das Polygon auf der Karte zeichnen")
        zeichnen.clicked.connect(self.zeichnen)
        lay.addWidget(self.combo, 1)
        lay.addWidget(self.nur_auswahl)
        lay.addWidget(zeichnen)

    def layer(self):
        return self.combo.currentLayer()

    def zeichnen(self):
        vl = QgsVectorLayer("MultiPolygon?crs=EPSG:25832&field=name:string(80)", self.titel, "memory")
        try:
            sym = vl.renderer().symbol()
            sym.symbolLayer(0).setColor(QColor(255, 0, 0, 40))
            sym.symbolLayer(0).setStrokeColor(QColor(255, 0, 0))
            sym.symbolLayer(0).setStrokeWidth(0.8)
        except Exception:
            pass
        QgsProject.instance().addMapLayer(vl)
        self.combo.setLayer(vl)
        self.iface.setActiveLayer(vl)
        vl.startEditing()
        self.iface.actionAddFeature().trigger()
        self.iface.messageBar().pushMessage(
            TITEL, f"{self.titel} auf der Karte zeichnen (Linksklick setzt Punkte, Rechtsklick schließt das "
            "Polygon). Danach im Dialog weitermachen – Speichern des Layers ist nicht nötig.", Qgis.MessageLevel.Info, 15)

    def als_datei(self, ziel):
        vl = self.layer()
        if vl is None:
            return None
        nur = self.nur_auswahl.isChecked()
        anzahl = vl.selectedFeatureCount() if nur else vl.featureCount()
        if anzahl == 0:
            raise RuntimeError(f"Layer „{vl.name()}“ enthält {'keine gewählten Objekte' if nur else 'keine Objekte'}.")
        return vektor_schreiben(vl, ziel, nur)


# ---------------------------------------------------------------- Dialog
class Maske(QDialog):
    def __init__(self, iface):
        super().__init__(iface.mainWindow())
        self.iface = iface
        self.setWindowTitle(TITEL)
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.WindowMinMaxButtonsHint)
        self.resize(1150, 860)
        self.proc = None
        self.kette = []
        self.katalog_geprueft = False
        self.lauf = None  # Angaben des laufenden Vorgangs (Modus, Pfade, Name)
        haupt = QVBoxLayout(self)

        # ---------------- Ebene
        g = QGroupBox("Was soll passieren?")
        v = QVBoxLayout(g)
        z = QHBoxLayout()
        self.r_neu = QRadioButton("Neues Projekt erstellen")
        self.r_neu.setToolTip("Daten abrufen und daraus ein neues QGIS-Projekt <Speicherort>\\<Name>\\<Name>.qgz "
                              "anlegen und öffnen")
        self.r_dazu = QRadioButton("Layer zum geöffneten Projekt hinzufügen")
        self.r_dazu.setToolTip("Die gewählten Layer abrufen und als neue Gruppe in das geöffnete Projekt laden")
        grp = QButtonGroup(self)
        for r in (self.r_neu, self.r_dazu):
            grp.addButton(r)
            z.addWidget(r)
            r.toggled.connect(self.modus_umschalten)
        z.addStretch(1)
        v.addLayout(z)
        self.projekt_info = QLabel()
        self.projekt_info.setStyleSheet("color: #555")
        v.addWidget(self.projekt_info)
        haupt.addWidget(g)

        # ---------------- Projekt, Gebiet, Speicherort
        g = QGroupBox("Gebiet und Speicherort")
        f = QFormLayout(g)
        self.name_label = QLabel("Projektname")
        self.name = QLineEdit()
        self.name.setPlaceholderText("z. B. Wolfschlugen oder BPlan_Hinter_den_Gärten")
        self.name.textChanged.connect(self.pfade_anzeigen)
        f.addRow(self.name_label, self.name)
        gb = QHBoxLayout()
        self.r_gem = QRadioButton("Gemeinde")
        self.r_ausschnitt = QRadioButton("Kartenausschnitt")
        self.r_ausschnitt.setToolTip("Der aktuell sichtbare Kartenausschnitt ist das Gebiet")
        self.r_layer = QRadioButton("Plangebiet aus Layer / zeichnen")
        self.r_datei = QRadioButton("Plangebiet aus Datei")
        self.r_gem.setChecked(True)
        grp = QButtonGroup(self)
        for r in (self.r_gem, self.r_ausschnitt, self.r_layer, self.r_datei):
            grp.addButton(r)
            gb.addWidget(r)
            r.toggled.connect(self.gebiet_umschalten)
        gb.addStretch(1)
        f.addRow("Gebiet", gb)
        self.gemeinde = QLineEdit()
        self.gemeinde.setToolTip("Gemeindename wie im Basis-DLM, z. B. Wolfschlugen; leer = Name oben")
        self.gemeinde.setPlaceholderText("leer = Name oben")
        f.addRow("Gemeinde", self.gemeinde)
        self.plan_layer = LayerWahl(iface, "Plangebiet")
        f.addRow("Plangebiet-Layer", self.plan_layer)
        self.plangebiet = Pfadfeld("Polygon des Plangebiets (Shapefile, GeoPackage, GeoJSON, DXF, KML)", False,
                                   GEO_FILTER)
        self.plangebiet.auto = False
        f.addRow("Plangebietsdatei", self.plangebiet)
        self.ort = Pfadfeld("Speicherort. Neues Projekt: darin entsteht der Ordner <Name> mit Unterordner "
                            "Grundlagen\\. Hinzufügen: alle Dateien direkt in diesen Ordner (Standard: Ordner des "
                            "geöffneten Projekts).")
        self.ort.edit.textChanged.connect(self.pfade_anzeigen)
        f.addRow("Speicherort", self.ort)
        self.ort_info = QLabel()
        self.ort_info.setStyleSheet("color: #555")
        self.ort_info.setWordWrap(True)
        f.addRow("", self.ort_info)
        haupt.addWidget(g)

        # ---------------- Optionen
        g = QGroupBox("Optionen")
        gl = QGridLayout(g)
        self.puffer = QDoubleSpinBox()
        self.puffer.setRange(0, 10000)
        self.puffer.setDecimals(0)
        self.puffer.setSingleStep(100)
        self.puffer.setSuffix(" m")
        self.puffer.setValue(500)
        self.puffer.setToolTip("Abrufgebiet = Bounding Box des Gebiets, je Seite um diesen Abstand vergrößert")
        gl.addWidget(QLabel("Rechteck-Abstand"), 0, 0)
        gl.addWidget(self.puffer, 0, 1)
        self.zuschneiden = QCheckBox("Objekte auf das Abrufgebiet zuschneiden")
        self.zuschneiden.setToolTip("Ohne Häkchen werden alle Objekte, die das Abrufgebiet berühren, vollständig "
                                    "übernommen (z. B. ganze Schutzgebiete).")
        gl.addWidget(self.zuschneiden, 1, 1)
        self.l_format = QLabel("Speichern als")
        gl.addWidget(self.l_format, 2, 0)
        zf = QHBoxLayout()
        self.r_gpkg = QRadioButton("GeoPackage (eine Datei, empfohlen)")
        self.r_shape = QRadioButton("Shapefiles (je Layer <Layername>.shp)")
        self.r_shape.setToolTip("Feldnamen werden auf 10 Zeichen gekürzt; Darstellung als .qml daneben. "
                                "Raster bleiben GeoTIFF.")
        self.r_gpkg.setChecked(True)
        grp_f = QButtonGroup(self)
        for r in (self.r_gpkg, self.r_shape):
            grp_f.addButton(r)
            zf.addWidget(r)
        zf.addStretch(1)
        self.w_format = QWidget()
        self.w_format.setLayout(zf)
        zf.setContentsMargins(0, 0, 0, 0)
        gl.addWidget(self.w_format, 2, 1)
        gl.setRowStretch(3, 1)

        # ---------------- Datengrundlagen
        gd = QGroupBox("Datengrundlagen")
        vd = QVBoxLayout(gd)
        self.baum = QTreeWidget()
        self.baum.setHeaderHidden(True)
        self.baum.setMinimumWidth(300)
        self.layer_items = {}
        self.baum_fuellen()
        vd.addWidget(self.baum, 1)
        zk = QHBoxLayout()
        for txt, zustand in (("Alle", Qt.CheckState.Checked), ("Keine", Qt.CheckState.Unchecked)):
            b = QPushButton(txt)
            b.clicked.connect(lambda _=False, z=zustand: self.alle_layer(z))
            zk.addWidget(b)
        self.k_katalog = QPushButton("Katalog aktualisieren")
        self.k_katalog.setToolTip("Aktuelles Angebot von LGL, LGRB und LUBW neu einlesen")
        self.k_katalog.clicked.connect(self.katalog_aktualisieren)
        zk.addWidget(self.k_katalog)
        zk.addStretch(1)
        self.katalog_info = QLabel("")
        zk.addWidget(self.katalog_info)
        vd.addLayout(zk)
        raster = QHBoxLayout()
        raster.addWidget(g, 1)
        raster.addWidget(gd, 1)
        haupt.addLayout(raster, 2)

        # ---------------- Ausgabe und Knöpfe
        self.ausgabe = QPlainTextEdit()
        self.ausgabe.setReadOnly(True)
        self.ausgabe.setFont(QFont("Consolas", 9))
        haupt.addWidget(self.ausgabe, 1)
        hinweis = QLabel("Daten: © LGL-BW, LGRB, LUBW (Quellenvermerke in Datenquellen_<Name>.txt). Ohne Gewähr – "
                         "kein amtlicher Nachweis, z. B. für Flurstücksgrenzen.")
        hinweis.setStyleSheet("color: #777; font-size: 8pt")
        hinweis.setWordWrap(True)
        haupt.addWidget(hinweis)
        z = QHBoxLayout()
        self.status = QLabel("bereit")
        z.addWidget(self.status, 1)
        b = QPushButton("Einstellungen…")
        b.setToolTip("Arbeitsordner (Katalog, Cache) und Python-Programm")
        b.clicked.connect(self.einstellungen_zeigen)
        z.addWidget(b)
        b = QPushButton("Ordner öffnen")
        b.setToolTip("Speicherort im Dateimanager öffnen")
        b.clicked.connect(self.ordner_oeffnen)
        z.addWidget(b)
        self.abbruch = QPushButton("Abbrechen")
        self.abbruch.setEnabled(False)
        self.abbruch.clicked.connect(self.abbrechen)
        z.addWidget(self.abbruch)
        self.k_los = QPushButton()
        self.k_los.setMinimumHeight(34)
        self.k_los.setMinimumWidth(260)
        f0 = self.k_los.font()
        f0.setBold(True)
        self.k_los.setFont(f0)
        self.k_los.setDefault(True)
        self.k_los.clicked.connect(self.los)
        z.addWidget(self.k_los)
        haupt.addLayout(z)

        pr = QgsProject.instance()
        for signal in (pr.readProject, pr.cleared, pr.projectSaved):
            signal.connect(lambda *_: QTimer.singleShot(0, self.modus_erkennen))
        self.gebiet_umschalten()
        self.katalog_text()
        self.modus_erkennen()

    # ---------------- Ebenen
    def projekt_offen(self):
        pr = QgsProject.instance()
        return bool(pr.fileName()) or bool(pr.mapLayers())

    def modus_erkennen(self):
        """Ebene nach dem Zustand von QGIS: ohne Projekt -> neues Projekt, mit Projekt -> hinzufügen."""
        if self.proc and self.proc.state() != QProcess.ProcessState.NotRunning:
            return
        (self.r_dazu if self.projekt_offen() else self.r_neu).setChecked(True)
        self.modus_umschalten()

    def neu(self):
        return self.r_neu.isChecked()

    def modus_umschalten(self, *_):
        pr = QgsProject.instance()
        self.r_dazu.setEnabled(self.projekt_offen())
        self.l_format.setVisible(not self.neu())
        self.w_format.setVisible(not self.neu())
        if self.neu():
            self.name_label.setText("Projektname")
            self.name.setToolTip("Name des neuen Projekts – Ordner und Dateinamen (<Name>.qgz, Grundlagen_<Name>…)")
            self.k_los.setText("▶  Neues Projekt erstellen")
            self.projekt_info.setText("Es wird ein neues QGIS-Projekt angelegt und geöffnet." +
                                      (" Das geöffnete Projekt wird dabei geschlossen." if self.projekt_offen()
                                       else ""))
            self.ort.auto = True
            self.ort.vorschlag(U.einstellung("letzter_ort", "") or str(U.arbeitsordner() / "Projekte"))
        else:
            datei = pr.fileName()
            self.name_label.setText("Bezeichnung")
            self.name.setToolTip("Bezeichnung des Abrufs (Gruppenname und Dateinamen); Standard = Projektname")
            self.k_los.setText("▶  Layer zum Projekt hinzufügen")
            self.projekt_info.setText(f"Geöffnetes Projekt: {datei}" if datei else
                                      "Geöffnetes Projekt ist noch nicht gespeichert – bitte einen Speicherort "
                                      "angeben (oder das Projekt zuerst speichern).")
            if datei:
                self.ort.auto = True
                self.ort.vorschlag(pr.homePath() or str(Path(datei).parent))
                if not self.name.text().strip() or self.name.text().strip() == getattr(self, "_name_vorschlag", ""):
                    self._name_vorschlag = re.sub(r"^Grundlagen_", "", sauberer_name(pr.baseName()),
                                                  flags=re.I)
                    self.name.setText(self._name_vorschlag)
        self.pfade_anzeigen()

    # ---------------- Pfade
    def nm(self):
        return sauberer_name(self.name.text())

    def ordner_pfade(self):
        """Projektordner, Grundlagen-Ordner und (neues Projekt) .qgz-Datei."""
        ort = self.ort.pfad() or Path()
        if self.neu():
            basis = ort / self.nm()
            return {"projekt": basis, "grundlagen": basis / "Grundlagen",
                    "qgz": basis / f"{self.nm()}.qgz", "hilfe": basis / "Grundlagen"}
        # Hinzufügen: alles direkt am gewählten Ort, keine Unterordner
        return {"projekt": ort, "grundlagen": ort, "qgz": None, "hilfe": None}

    def pfade_anzeigen(self, *_):
        if not self.ort.pfad() or not self.nm():
            self.ort_info.setText("Bitte Name und Speicherort angeben.")
            return
        p = self.ordner_pfade()
        if self.neu():
            self.ort_info.setText(f"Projekt: {p['qgz']}\nUnterordner: {p['grundlagen'].name}\\")
        else:
            self.ort_info.setText(f"Alle Dateien direkt in: {p['grundlagen']}  (keine Unterordner, keine "
                                  "Projektdateien)")

    def gebiet_umschalten(self, *_):
        self.gemeinde.setEnabled(self.r_gem.isChecked())
        self.plan_layer.setEnabled(self.r_layer.isChecked())
        self.plangebiet.setEnabled(self.r_datei.isChecked())

    # ---------------- Katalog und Layerauswahl
    def erstes_oeffnen(self):
        """Beim ersten Öffnen je QGIS-Sitzung den Dienstkatalog aktualisieren (wie Tool_v2 bei jedem Start)."""
        if not self.katalog_geprueft:
            self.katalog_geprueft = True
            QTimer.singleShot(200, self.katalog_aktualisieren)

    def baum_fuellen(self, gewaehlt=None):
        offen = {self.baum.topLevelItem(i).text(0) for i in range(self.baum.topLevelItemCount())
                 if self.baum.topLevelItem(i).isExpanded()} if self.baum.topLevelItemCount() else None
        self.baum.clear()
        self.layer_items = {}

        def eintrag(eltern, key, text, an, tip=""):
            it = QTreeWidgetItem(eltern, [text])
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            an = key in gewaehlt if gewaehlt is not None else False
            it.setCheckState(0, Qt.CheckState.Checked if an else Qt.CheckState.Unchecked)
            it.setData(0, Qt.ItemDataRole.UserRole, key)
            if tip:
                it.setToolTip(0, tip)
            self.layer_items[key] = it

        def gruppe(eltern, text):
            g = QTreeWidgetItem(eltern, [text])
            g.setFlags(g.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsAutoTristate)
            return g

        kat = json_lesen(U.katalog_datei(), None) or {}
        katalog = {}
        for e in kat.get("eintraege", []):
            if e.get("typ") in FEST_TYPEN or e["key"] in FEST:
                continue
            katalog.setdefault(e.get("anbieter", "LGL"), {}).setdefault(e["gruppe"], []).append(e)
        for kurz, langname in ANBIETER:
            oben = gruppe(self.baum, langname)
            gruppen = {}
            for gname, eintraege in DATEN.get(kurz, []):
                gruppen[gname] = gruppe(oben, gname)
                for key, text, an in eintraege:
                    eintrag(gruppen[gname], key, text, an)
            for gname in katalog.get(kurz, {}):
                if gname not in gruppen:
                    gruppen[gname] = gruppe(oben, gname)
            # sinnvolle Reihenfolge der Gruppen (REIHENFOLGE), unbekannte alphabetisch dahinter, Blattschnitte zuletzt
            folge = REIHENFOLGE.get(kurz, [])
            for gname in sorted(gruppen, key=lambda g: (
                    g in ("Weitere", "Blattschnitte"), folge.index(g) if g in folge else len(folge), g)):
                oben.addChild(oben.takeChild(oben.indexOfChild(gruppen[gname])))
            for gname in gruppen:
                for e in sorted(katalog.get(kurz, {}).get(gname, []), key=lambda e: e["titel"].lower()):
                    if e["key"] in self.layer_items:
                        continue
                    hinweis = (e.get("extra") or {}).get("hinweis")
                    tip = f"{e.get('titel_offiziell') or e['titel']}\n{e['url']}" + (
                        f"\n{hinweis}" if hinweis else f"  {e.get('typ') or ''}")
                    eintrag(gruppen[gname], e["key"], e["titel"], False, tip)
            for g in gruppen.values():
                g.setExpanded(any(g.child(i).checkState(0) == Qt.CheckState.Checked for i in range(g.childCount())))
            oben.setExpanded(True if offen is None else langname in offen)

    def katalog_text(self, ok=None):
        kat = json_lesen(U.katalog_datei(), {}) or {}
        stand = kat.get("stand", "")
        if ok is False:
            self.katalog_info.setText("Katalog NICHT aktualisiert – " +
                                      (f"Stand {stand[:10]}" if stand else "nur feste Auswahl"))
        elif stand:
            self.katalog_info.setText(f"Katalog vom {stand[8:10]}.{stand[5:7]}.{stand[:4]} {stand[11:16]}")
        else:
            self.katalog_info.setText("noch kein Katalog – nur feste Auswahl")

    def katalog_aktualisieren(self):
        if self.proc and self.proc.state() != QProcess.ProcessState.NotRunning:
            return
        self.log("Dienstkatalog wird aktualisiert (aktuelles Angebot von LGL, LGRB und LUBW) …")
        self.lauf = None
        self.kette = [("dienste_katalog.py", [])]
        self.naechster()

    def gewaehlte_layer(self):
        return [k for k, it in self.layer_items.items() if it.checkState(0) == Qt.CheckState.Checked]

    def alle_layer(self, zustand):
        for it in self.layer_items.values():
            it.setCheckState(0, zustand)

    def einstellungen_zeigen(self):
        alt = U.arbeitsordner()
        if EinstellungenDialog(self).exec() and U.arbeitsordner() != alt:
            self.baum_fuellen(set(self.gewaehlte_layer()))
            self.katalog_text()
            self.modus_umschalten()

    # ---------------- Hilfen
    def log(self, text):
        self.ausgabe.moveCursor(QTextCursor.MoveOperation.End)
        self.ausgabe.insertPlainText(text if text.endswith("\n") else text + "\n")
        self.ausgabe.moveCursor(QTextCursor.MoveOperation.End)

    def ordner_oeffnen(self):
        p = self.ordner_pfade()["projekt"] if self.nm() else self.ort.pfad()
        if not (p and p.exists()):
            p = self.ort.pfad() if self.ort.pfad() and self.ort.pfad().exists() else U.arbeitsordner()
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(p)))

    def sichern(self, pfad):
        pfad = Path(pfad)
        if pfad.is_dir():
            ziel = pfad.with_name(f"{pfad.name}_Sicherung_{jetzt()}")
            shutil.copytree(pfad, ziel)
        else:
            ziel = pfad.with_name(f"{pfad.stem}_Sicherung_{jetzt()}{pfad.suffix}")
            shutil.copy2(pfad, ziel)
        self.log(f"Sicherung angelegt: {ziel}")
        return ziel

    def gpkg_freigeben(self, pfad):
        """Layer, die auf das GeoPackage zeigen, aus dem aktuellen Projekt nehmen (sonst ist die Datei gesperrt)."""
        pfad = str(Path(pfad)).lower().replace("\\", "/")
        weg = [l.id() for l in QgsProject.instance().mapLayers().values()
               if l.source().lower().replace("\\", "/").split("|")[0] == pfad]
        if weg:
            QgsProject.instance().removeMapLayers(weg)
            self.log(f"{len(weg)} Layer aus {Path(pfad).name} aus dem Projekt entfernt (werden neu geladen).")

    def ausschnitt_als_datei(self, ziel):
        c = self.iface.mapCanvas()
        r = c.extent()
        if r.isEmpty() or r.width() <= 0:
            raise RuntimeError("Kein Kartenausschnitt vorhanden – bitte zuerst auf das Gebiet zoomen.")
        crs = c.mapSettings().destinationCrs()
        vl = QgsVectorLayer(f"Polygon?crs={crs.authid() or 'EPSG:25832'}", "Kartenausschnitt", "memory")
        f = QgsFeature()
        f.setGeometry(QgsGeometry.fromRect(r))
        vl.dataProvider().addFeatures([f])
        return vektor_schreiben(vl, ziel)

    # ---------------- Ablauf
    def pruefen(self):
        if not self.nm():
            QMessageBox.warning(self, TITEL, f"Bitte {'einen Projektnamen' if self.neu() else 'eine Bezeichnung'} "
                                             "eingeben.")
            return None
        if not self.ort.pfad():
            QMessageBox.warning(self, TITEL, "Bitte einen Speicherort angeben.")
            return None
        layer = self.gewaehlte_layer()
        if not layer:
            QMessageBox.warning(self, TITEL, "Bitte mindestens einen Layer wählen.")
            return None
        gross = [t for k, t in (("dop20", "DOP20 Echtfarben (ca. 250 MB je 4 km²)"),
                                ("dop20rgbi", "DOP20 Infrarot (ca. 340 MB je 4 km²)"),
                                ("dgm025", "DGM025 (ca. 150 MB je 4 km²)")) if k in layer]
        if gross and QMessageBox.question(
                self, "Große Downloads", "Diese Daten sind beim ersten Abruf sehr groß (danach aus dem Cache):\n\n"
                + "\n".join("• " + t for t in gross) + "\n\nEine Gemeinde hat oft 20–40 km². Fortfahren?") \
                != QMessageBox.StandardButton.Yes:
            return None
        p = self.ordner_pfade()
        if self.neu() and p["qgz"].exists():
            if QMessageBox.question(self, "Projekt ersetzen?", f"{p['qgz']} gibt es schon. Das Projekt wird neu "
                                    "erstellt (vorher wird der Projektordner gesichert). Fortfahren?") \
                    != QMessageBox.StandardButton.Yes:
                return None
            self.sichern(p["projekt"])
        return layer

    def hilfsordner(self, p):
        if p["hilfe"] is not None:
            return p["hilfe"]
        if not self.lauf.get("tmp"):
            import tempfile
            self.lauf["tmp"] = Path(tempfile.mkdtemp(prefix="geoloader_"))
        return self.lauf["tmp"]

    def gebiet_argumente(self, p):
        if self.r_layer.isChecked():
            if self.plan_layer.layer() is None:
                raise RuntimeError("Bitte einen Polygonlayer wählen oder „Zeichnen“ nutzen.")
            datei = self.plan_layer.als_datei(self.hilfsordner(p) / f"Plangebiet_{self.lauf['abruf']}.gpkg")
            self.log(f"Plangebiet aus Layer „{self.plan_layer.layer().name()}“: {datei}")
            return ["--grenze", str(datei)]
        if self.r_ausschnitt.isChecked():
            datei = self.ausschnitt_als_datei(self.hilfsordner(p) / f"Kartenausschnitt_{self.lauf['abruf']}.gpkg")
            self.log(f"Gebiet = aktueller Kartenausschnitt: {datei}")
            return ["--grenze", str(datei)]
        if self.r_datei.isChecked():
            if not self.plangebiet.pfad() or not self.plangebiet.pfad().exists():
                raise RuntimeError("Bitte eine vorhandene Plangebietsdatei wählen.")
            return ["--grenze", str(self.plangebiet.pfad())]
        return [self.gemeinde.text().strip() or self.name.text().strip()]

    def los(self):
        if self.proc and self.proc.state() != QProcess.ProcessState.NotRunning:
            QMessageBox.information(self, TITEL, "Es läuft noch ein Vorgang.")
            return
        layer = self.pruefen()
        if layer is None:
            return
        p = self.ordner_pfade()
        # Neues Projekt: Dateien heißen wie das Projekt. Hinzufügen: jeder Abruf bekommt eigene Dateien
        # (Name + Zeitstempel), vorhandene Layer im Projekt bleiben unberührt.
        abruf = self.nm() if self.neu() else f"{self.nm()}_{datetime.now():%Y%m%d_%H%M%S}"
        self.lauf = {"neu": self.neu(), "pfade": p, "name": self.nm(), "abruf": abruf, "ziel": p["grundlagen"],
                     "shape": (not self.neu()) and self.r_shape.isChecked()}
        if self.lauf["shape"]:  # Shapefiles: GeoPackage nur als Zwischenstufe im temporären Ordner
            p = dict(p, grundlagen=self.hilfsordner(p))
            self.lauf["pfade"] = p
        self.lauf.update({
                     "grund_qgz": p["grundlagen"] / f"Grundlagen_{abruf}.qgz"})
        self.ausgabe.clear()
        try:
            p["grundlagen"].mkdir(parents=True, exist_ok=True)
            gebiet = self.gebiet_argumente(p)
        except Exception as e:
            QMessageBox.warning(self, TITEL, str(e))
            return
        cache = U.arbeitsordner() / "Cache"
        args = gebiet + ["--name", abruf, "--puffer", f"{self.puffer.value():.0f}", "--projektordner",
                         str(p["projekt"]), "--grundlagen", str(p["grundlagen"]), "--cache", str(cache),
                         "--layer", ",".join(layer)]
        if self.zuschneiden.isChecked():
            args.append("--zuschneiden")
        plangebiet = self.r_layer.isChecked() or self.r_datei.isChecked()
        if self.neu():
            if plangebiet:
                args.append("--plangebiet-layer")  # Umriss des Plangebiets zusätzlich zur Schnittschablone
        else:
            args.append("--ohne-hintergrund")  # beim Hinzufügen kein Luftbild-WMS/OSM (DOP20-Download bleibt)
            if plangebiet:
                args.append("--ohne-schablone")  # Plangebiet ist im Projekt schon vorhanden
        if U.katalog_datei().exists():
            args += ["--katalog", str(U.katalog_datei())]
        gpkg = p["grundlagen"] / f"Grundlagen_{abruf}.gpkg"
        if gpkg.exists():
            self.gpkg_freigeben(gpkg)
        kette = [("gebiet_abrufen.py", args)]
        if self.neu():
            U.einstellung_setzen("letzter_ort", str(self.ort.pfad()))
        self.kette = kette
        self.naechster()

    def abschluss(self):
        """Ergebnisse in QGIS: neues Projekt anlegen bzw. als Gruppe in das geöffnete Projekt laden."""
        l = self.lauf
        pr = QgsProject.instance()
        if l["neu"]:
            if pr.isDirty() and self.projekt_offen():
                a = QMessageBox.question(self, "Geöffnetes Projekt speichern?",
                                         "Das geöffnete Projekt hat ungespeicherte Änderungen. Vorher speichern?",
                                         QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel)
                if a == QMessageBox.StandardButton.Cancel:
                    self.log("Neues Projekt nicht geöffnet. Die Dateien liegen in " + str(l["pfade"]["projekt"]))
                    return
                if a == QMessageBox.StandardButton.Save:
                    self.iface.actionSaveProject().trigger()
            pr.clear()
            pr.setCrs(CRS)
            pr.setTitle(l["name"])
        gruppe = f"Grundlagen {l['name']}"
        if not l["neu"]:  # Hinzufügen: erst in eine Hilfsgruppe, danach flach in die Gruppe „GeoLoader“
            gruppe = f"_geoloader_neu_{datetime.now():%Y%m%d%H%M%S%f}"
        neue = U.qgz_einfuegen(l["grund_qgz"], gruppe)
        if l["shape"] and neue:
            neue = U.als_shapefiles(neue, l["ziel"], self.ersetzen_fragen, self.log)
            self.aus_temp_kopieren(l, neue)
        if not neue:
            pr.layerTreeRoot().removeChildNode(pr.layerTreeRoot().findGroup(gruppe))
        elif not l["neu"]:
            U.in_sammelgruppe(gruppe)
        self.log(f"{len(neue)} Layer der Grundlagen geladen." + ("" if neue else " (Keine Daten – siehe Ausgabe.)"))
        if not l["neu"]:
            self.log(f"Alle neuen Layer stehen oben in der Gruppe „{U.SAMMELGRUPPE}“.")
        self.zoomen(neue)
        if not l["neu"]:
            self.aufraeumen(l)
        if l["neu"]:
            pr.writeEntry("Paths", "/Absolute", False)
            if pr.write(str(l["pfade"]["qgz"])):
                self.log(f"Neues Projekt gespeichert und geöffnet: {l['pfade']['qgz']}")
            else:
                self.log(f"WARNUNG: Projekt konnte nicht gespeichert werden ({l['pfade']['qgz']})")
            QTimer.singleShot(0, self.modus_erkennen)
        else:
            self.iface.messageBar().pushMessage(TITEL, "Layer hinzugefügt – Projekt bei Gelegenheit speichern.",
                                                Qgis.MessageLevel.Success, 8)

    def ersetzen_fragen(self, namen):
        return QMessageBox.question(
            self, "Shapefiles ersetzen?", "Diese Shapefiles gibt es am Speicherort schon:\n\n  " +
            "\n  ".join(namen[:15]) + ("\n  …" if len(namen) > 15 else "") +
            "\n\nJa = ersetzen (gleichnamige Layer im Projekt werden durch die neuen ersetzt)\n"
            "Nein = neue Dateien mit Zusatz _2, _3 …") == QMessageBox.StandardButton.Yes

    def aus_temp_kopieren(self, l, layer):
        """Shapefile-Modus: Raster, Datenquellen und Protokoll aus dem temporären Ordner an den Speicherort."""
        tmp, ziel = l["pfade"]["grundlagen"], Path(l["ziel"])
        for vl in layer:
            quelle = Path(vl.source().split("|")[0])
            if isinstance(vl, QgsRasterLayer) and quelle.parent == tmp and quelle.exists():
                neu = ziel / quelle.name
                shutil.copy2(quelle, neu)
                if Path(str(quelle) + ".aux.xml").exists():
                    shutil.copy2(str(quelle) + ".aux.xml", str(neu) + ".aux.xml")
                vl.setDataSource(str(neu), vl.name(), vl.providerType(), QgsDataProvider.ProviderOptions())
                self.log(f"Raster: {neu.name}")
        for muster in ("Datenquellen_*.txt", "Abrufprotokoll_*.txt"):
            for q in tmp.glob(muster):
                shutil.copy2(q, ziel / q.name)

    def aufraeumen(self, l):
        """Hinzufügen: keine Projektdateien am Ort (nur Daten, Raster, Datenquellen und Protokolle)."""
        weg = [l["grund_qgz"], l["grund_qgz"].with_suffix(".lyrx")]
        for p in weg:
            try:
                if p.exists():
                    p.unlink()
            except Exception as e:
                self.log(f"Hinweis: {p.name} konnte nicht gelöscht werden ({e})")
        if l.get("tmp"):
            shutil.rmtree(l["tmp"], ignore_errors=True)

    def zoomen(self, layer):
        for vl in layer:
            if vl.name().split(" (")[0] in ("Schnittschablone", "Plangebiet"):
                try:
                    ct = QgsCoordinateTransform(vl.crs(), self.iface.mapCanvas().mapSettings().destinationCrs(),
                                                QgsProject.instance())
                    r = ct.transformBoundingBox(vl.extent())
                    r.scale(1.1)
                    self.iface.mapCanvas().setExtent(r)
                    self.iface.mapCanvas().refresh()
                except Exception:
                    pass
                return

    # ---------------- Prozess
    def knoepfe(self, frei):
        for k in (self.k_los, self.k_katalog):
            k.setEnabled(frei)
        self.abbruch.setEnabled(not frei)

    def naechster(self):
        skript, args = self.kette.pop(0)
        self.skript = skript
        prog, art = U.python_programm()
        self.log(f"> {skript} " + " ".join(f'"{a}"' if " " in a else a for a in args) + f"\n  ({art}: {prog})\n")
        self.proc = QProcess(self)
        env = QProcessEnvironment.systemEnvironment()
        for k, v in U.prozess_umgebung().items():
            env.insert(k, v)
        self.proc.setProcessEnvironment(env)
        self.proc.setWorkingDirectory(str(U.WERKZEUGE))
        self.proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.proc.readyReadStandardOutput.connect(self.lesen)
        self.proc.finished.connect(self.fertig)
        self.proc.errorOccurred.connect(self.prozessfehler)
        self.knoepfe(False)
        self.status.setText(f"läuft: {skript} …")
        self.t0 = datetime.now()
        self.letzte_ausgabe = ""
        self.proc.start(prog, [str(U.WERKZEUGE / skript)] + args)

    def prozessfehler(self, fehler):
        if fehler == QProcess.ProcessError.FailedToStart:
            self.log("FEHLER: Das Python-Programm konnte nicht gestartet werden. Unter „Einstellungen…“ das "
                     "Python-Programm von QGIS angeben (bin\\python-qgis-ltr.bat bzw. bin\\python-qgis.bat).")
            self.kette = []
            self.fertig(-1, None)

    def lesen(self):
        t = bytes(self.proc.readAllStandardOutput()).decode("utf-8", "replace")
        self.letzte_ausgabe = (self.letzte_ausgabe + t)[-4000:]
        zeilen = [z for z in t.splitlines() if "DeprecationWarning" not in z and not z.strip().startswith(
            ("fs.append", "fields.append", "warnings.warn"))]
        if zeilen:
            self.log("\n".join(zeilen))

    def fertig(self, code, _status):
        if getattr(self, "_fertig_gemeldet", None) is self.proc:
            return
        self._fertig_gemeldet = self.proc
        s = (datetime.now() - self.t0).seconds
        if code != 0 and "Laufzeit" in self.letzte_ausgabe and \
                ("QGIS-Projekt:" in self.letzte_ausgabe or "QGIS-/QField-Projekt:" in self.letzte_ausgabe):
            self.log(f"Hinweis: Das Werkzeug ist erst beim Beenden abgestürzt (Exit-Code {code}). "
                     "Die Ergebnisse sind vollständig geschrieben.")
            code = 0
        self.log(f"\n{'FERTIG' if code == 0 else 'FEHLER / ABGEBROCHEN'} – Exit-Code {code}, {s} s\n")
        if code == 0 and self.kette:
            return self.naechster()
        if code != 0 and self.kette:
            self.log("Folgeschritt wird wegen des Fehlers nicht gestartet.")
        self.kette = []
        self.knoepfe(True)
        if self.skript == "dienste_katalog.py":
            self.baum_fuellen(set(self.gewaehlte_layer()))
            self.katalog_text(code == 0)
            self.log("Dienstkatalog aktualisiert." if code == 0 else
                     "Dienstkatalog nicht aktualisiert (Internetverbindung?) – letzter Stand bzw. feste Auswahl.")
        elif code == 0 and self.lauf:
            try:
                self.abschluss()
            except Exception as e:
                self.log(f"FEHLER beim Laden der Ergebnisse: {e}")
                code = 1
        self.status.setText("fertig" if code == 0 else f"Fehler: Exit-Code {code} – Ausgabe prüfen")

    def abbrechen(self):
        if self.proc and self.proc.state() != QProcess.ProcessState.NotRunning and \
                QMessageBox.question(self, "Abbrechen?", "Laufenden Vorgang abbrechen?") == QMessageBox.StandardButton.Yes:
            self.kette = []
            self.proc.kill()

    def beenden(self):
        if self.proc and self.proc.state() != QProcess.ProcessState.NotRunning:
            self.kette = []
            self.proc.kill()
            self.proc.waitForFinished(3000)
