# GeoLoader (LB) – QGIS-Plugin

Lädt für eine Gemeinde, einen Kartenausschnitt oder ein Plangebiet in Baden-Württemberg die Grundlagendaten aus
den amtlichen Diensten (LGL, LGRB, LUBW) als Layer in QGIS. Abgeleitet aus Tool_v2, eigenständig. **Nicht enthalten:** Kartiervorlage,
Bewertung, Bilanzierung.

## Drei Reiter

Menü **Erweiterungen › GeoLoader (LB)** oder Knopf in der Werkzeugleiste. Jeder Reiter hat eine eigene Seite mit
Gebiet, Speicherort, Optionen und eigener Datenauswahl. Beim Öffnen wird „Neues Projekt“ (kein Projekt offen)
bzw. „Daten zu bestehendem Projekt hinzufügen“ (Projekt offen) gewählt; „Shapefiles herunterladen“ bleibt
stehen, wenn er gewählt ist.

| | **Neues Projekt** | **Daten zu bestehendem Projekt hinzufügen** |
|---|---|---|
| Speicherort | Eingabezeile; darin entsteht `<Name>\` mit `Grundlagen\` | Ordner des geöffneten Projekts, änderbar; **alles direkt dort**, keine Unterordner, keine `.qgz`/`.lyrx` |
| Format | GeoPackage | **GeoPackage** (Standard) oder **Shapefiles** `<Layername>.shp` mit `.qml` (Darstellung) und `.cpg` (UTF-8) |
| Ergebnis | neues Projekt `<Speicherort>\<Name>\<Name>.qgz`, wird gespeichert und geöffnet | alle neuen Layer flach oben in der Gruppe „GeoLoader“ (wird einmalig angelegt und danach immer verwendet; doppelte Namen bekommen „(2)“); vorhandene Layer bleiben unberührt |
| Dateien | `Grundlagen_<Name>.*` | `Grundlagen_<Name>_<JJJJMMTT_HHMMSS>.gpkg` bzw. Shapefiles, Raster als GeoTIFF |
| Schnittschablone | immer | nur bei Gemeinde und Kartenausschnitt |
| Plangebiet als Layer | bei Plangebiet aus Layer/Datei | nein (ist im Projekt schon vorhanden) |
| Hintergrund | Luftbild-WMS, OpenStreetMap, ggf. DOP20, DOP20 Infrarot, DTK10, DTK25 | nur die ausdrücklich gewählten Luftbilder und Karten |

**Schnittschablone** = tatsächliches Abrufrechteck: Bounding Box von Gemeinde, Ausschnitt bzw. Plangebiet plus
Rechteck-Abstand je Seite. Mit „Objekte zuschneiden“ endet die Datenlage genau an dieser Kante, sonst ragen ganze
Objekte darüber hinaus. Die echte Gemeinde- bzw. Plangebietsgrenze bleibt im GeoPackage (`untersuchungsgebiet`)
(bei Plangebiet aus Layer/Datei im neuen Projekt auch als Layer „Plangebiet“).

Gebiet: **Gemeinde** (LGL OGC API), **Kartenausschnitt** (aktuell sichtbarer Ausschnitt), **Plangebiet aus Layer /
zeichnen** (Polygonlayer, optional nur gewählte Objekte, oder „Zeichnen“ direkt auf der Karte) oder **Datei**.

### Reiter „Shapefiles herunterladen“

Nur Dateien, das geöffnete Projekt bleibt unverändert. Gebiet: **Gemeindegebiet**, Kartenausschnitt oder
**Plangebiet** aus Layer/Zeichnung oder Datei (z. B. Shapefile). Ergebnis in `<Speicherort>\<Bezeichnung>\`
(Standard-Speicherort `<Arbeitsordner>\Downloads`):

| Datei | Inhalt |
|---|---|
| `<Layername>.shp` mit `.shx/.dbf/.prj/.cpg` | je Vektorlayer ein Shapefile (UTF-8, EPSG:25832) |
| `<Layername>.qml` | Darstellung; QGIS lädt sie beim Öffnen des Shapefiles automatisch. Bei mehreren Darstellungen (BK50) weitere `<Layername>_<Darstellung>.qml` |
| `<Layername>.sld` | optional: Darstellung für andere GIS-Programme (teils vereinfacht) |
| `DGM1_<Bezeichnung>.tif` usw. mit `.qml` | Raster als GeoTIFF mit Darstellung |
| `Plangebiet.shp` | Umriss von Gemeinde bzw. Plangebiet |
| `<Bezeichnung>.lyrx` | optional: ArcGIS-Pro-Layerdatei mit allen Shapefiles und Rastern samt Gruppen und Darstellung (Einzelsymbol, Kategorien, Klassen; Beschriftungen und Bildsymbole nicht bzw. vereinfacht). In ArcGIS Pro in die Karte ziehen; nach dem Verschieben des Ordners die Datenquelle neu setzen |
| `<Bezeichnung>.gpkg` | optional: alle Vektorlayer in einem GeoPackage, ungekürzte Feldnamen, Darstellung als Standardstil (Raster bleiben GeoTIFF) |
| `Datenquellen_<Bezeichnung>.txt`, `Abrufprotokoll_<Bezeichnung>.txt` | Quellenvermerke und Protokoll |

Gibt es Dateien schon, fragt der Dialog: ersetzen oder neue Dateien mit `_2`, `_3` … Ein vorhandenes GeoPackage
wird vor dem Ersetzen gesichert.

Rechts die gewünschten Layer anhaken – es ist nichts vorausgewählt („Alle“ / „Keine“).

Knöpfe unten: **Einstellungen…** (Arbeitsordner für Katalog/Cache, Python-Programm), **Ordner öffnen**,
**Abbrechen**, **▶ Neues Projekt erstellen**, **▶ Layer zum Projekt hinzufügen** bzw. **▶ Dateien herunterladen**.

Shapefiles: Feldnamen werden auf 10 Zeichen gekürzt (Darstellung wird angepasst), Texte auf 254 Zeichen.
Gibt es eine Datei schon, fragt der Dialog: ersetzen oder neue Datei mit `_2`, `_3` …

## Dateien je Abruf (neues Projekt: Ordner `Grundlagen\`)

| Datei | Inhalt |
|---|---|
| `Grundlagen_<Name>.gpkg` / `.qgz` / `.lyrx` | alle Layer (EPSG:25832) mit Darstellung; `.lyrx` für ArcGIS Pro |
| `DGM1_<Name>.tif` usw. | Raster (DGM1, DGM025, DOM1, DOP20, DOP20RGBI, DTK10, DTK25, LGRB-Raster) |
| **`Datenquellen_<Name>.txt`** | exakte Datenquellen: je Layer Anbieter, Dienst-URL, Objektart, Ergebnis, Quellenvermerk und **jede tatsächlich ausgeführte Abfrage bzw. jede geladene Datei (URL)**; am Ende die Quellenvermerke zum Übernehmen in Pläne und Berichte |
| `Abrufprotokoll_<Name>.txt` | Ablaufprotokoll |

## Arbeitsordner

Standard `%USERPROFILE%\GeoLoader_LB` (vorhandener Ordner `Landschaftsplanung_BW` der Vorversion wird
weiterbenutzt). Inhalt: `Einstellungen\dienste_katalog.json`, `Stile\` (LUBW-Darstellungen), `Cache\`
(DGM/DOP-Kacheln, LGRB-Downloads). Der Dienstkatalog wird beim ersten Öffnen je QGIS-Sitzung aktualisiert.

## Aufbau

| Datei | Aufgabe |
|---|---|
| `plugin.py`, `dialog.py` | Menüeintrag und Dialog |
| `umgebung.py` | Arbeitsordner, Python-Programm, Laden der Ergebnisse als Layer |
| `werkzeuge\gebiet_abrufen.py` | Daten abrufen, Datenquellen-Datei (aus Tool_v2) |
| `werkzeuge\dienste_katalog.py`, `lubw_stile.py`, `arcgis_export.py` | Dienstkatalog, LUBW-Stile, .lyrx-Export |

Die Werkzeuge laufen als eigener Prozess mit dem Python von QGIS; keine zusätzlichen Pakete nötig.

## Quellen und Lizenzen

© LGL-BW (dl-de/by-2-0), LGRB – Regierungspräsidium Freiburg (dl-de/by-2-0), © LUBW.

## Lizenz und Haftung

Das Plugin steht unter der GNU General Public License, Version 2 oder später (Datei `LICENSE`).
Für die abgerufenen Daten gelten die Lizenzen der Anbieter (siehe `Datenquellen_<Name>.txt`). Ohne Gewähr: Die
Daten sind kein amtlicher Nachweis, z. B. für Flurstücksgrenzen.
