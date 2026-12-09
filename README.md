# GeoLoader (LB)

QGIS-Plugin, das Grundlagendaten für Baden-Württemberg direkt aus den öffentlichen Diensten von **LGL**, **LGRB** und **LUBW** als Layer lädt: ALKIS, Schutzgebiete, Böden (BK50), Höhenmodelle (DGM1, DGM025, DOM1), Luftbilder (DOP20) und topographische Karten (DTK10, DTK25).

- Reiter **Neues Projekt**: legt ein neues QGIS-Projekt an.
- Reiter **Daten zu bestehendem Projekt hinzufügen**: fügt die Layer in die Gruppe „GeoLoader“ des geöffneten Projekts ein.
- Reiter **Shapefiles herunterladen**: legt die Daten für ein Gemeinde- oder Plangebiet als einzelne Shapefiles bzw. GeoTIFF mit Darstellung (`.qml`, optional `.sld`) in einem Ordner ab, optional zusätzlich als GeoPackage und als ArcGIS-Pro-Layerdatei (`.lyrx`).
- Läuft unter QGIS 3.34 oder neuer und unter QGIS 4 (Qt6). Zusätzliche Python-Pakete sind nicht nötig.

## Installation mit automatischen Updates (empfohlen)

1. In QGIS **Erweiterungen › Erweiterungen verwalten und installieren…** öffnen.
2. Links **Einstellungen** wählen.
3. Unter **Erweiterungsrepositorys** auf **Hinzufügen…** klicken.
4. Name: `GeoLoader`, URL:
   ```
   https://raw.githubusercontent.com/LB8196/geoloader/main/plugins.xml
   ```
   Mit **OK** bestätigen.
5. Links **Alle** wählen, nach „GeoLoader“ suchen und **Erweiterung installieren** klicken.
6. Neue Versionen zeigt QGIS danach selbst unter **Aktualisierbar** an.

## Installation aus ZIP

Die Datei `geoloader_lb.zip` aus dem neuesten Versionsordner unter [`dist/`](dist/) herunterladen, **nicht entpacken**, und in QGIS unter **Erweiterungen verwalten und installieren… › Aus ZIP installieren** einspielen. So gibt es keine automatischen Update-Hinweise.

Ausführliche Anleitung: [Installationsanleitung](geoloader_lb/Installationsanleitung.md)

## Aufbau des Repositorys

| Pfad | Inhalt |
|---|---|
| `geoloader_lb/` | Quellcode des Plugins |
| `dist/` | Installierbare ZIP-Dateien je Version |
| `plugins.xml` | Plugin-Repository für den QGIS-Erweiterungsmanager |
| `werkzeuge/plugins_xml.py` | Erzeugt `plugins.xml` aus `metadata.txt` |

### Neue Version veröffentlichen

1. `version` und `changelog` in `geoloader_lb/metadata.txt` erhöhen.
2. ZIP mit dem Ordner `geoloader_lb` bauen und als `dist/<version>/geoloader_lb.zip` (der Dateiname muss genau `geoloader_lb.zip` sein, sonst erkennt QGIS das Plugin nicht) ablegen.
3. `python werkzeuge/plugins_xml.py geoloader_lb https://raw.githubusercontent.com/LB8196/geoloader/main/dist/<version>/geoloader_lb.zip plugins.xml`
4. Alles committen und pushen.

## Daten und Haftung

Die Daten stammen von LGL, LGRB und LUBW. Die Datensätze von LGL und LGRB stehen unter der [Datenlizenz Deutschland – Namensnennung 2.0](https://www.govdata.de/dl-de/by-2-0). Bei jedem Abruf schreibt der GeoLoader eine Datei `Datenquellen_<Name>.txt` mit allen Quellenvermerken. Bitte diese bei jeder Weitergabe angeben.

Für die Daten gibt es keine Gewähr. Sie sind kein amtlicher Nachweis, zum Beispiel für Flurstücksgrenzen. Der GeoLoader ist kein Angebot von LGL, LGRB oder LUBW.

## Lizenz

GNU General Public License v2 oder neuer, siehe [LICENSE](LICENSE).

Fehler und Wünsche bitte als [Issue](https://github.com/LB8196/geoloader/issues) melden.
