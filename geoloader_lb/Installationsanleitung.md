# GeoLoader V1.0 (LB) – Installationsanleitung

Der GeoLoader ist ein QGIS-Plugin. Er lädt Grundlagendaten für Baden-Württemberg direkt aus den öffentlichen Diensten von LGL, LGRB und LUBW in ein QGIS-Projekt, zum Beispiel ALKIS, Schutzgebiete, Böden, Höhenmodelle, Luftbilder und topographische Karten.

## Voraussetzungen

- QGIS 3.34 oder neuer, empfohlen ist die aktuelle LTR-Version (qgis.org)
- Windows, Linux und macOS sollten gehen, getestet ist das Plugin unter Windows
- Internetzugang zu `*.lgl-bw.de`, `*.lgrb-bw.de` und `*.lubw.baden-wuerttemberg.de`. In Firmennetzen muss die IT diese Adressen eventuell freigeben.
- Genug Speicherplatz für Luftbilder und Höhenmodelle. Ein DOP20 für eine ganze Gemeinde braucht mehrere GB.
- Zusätzliche Python-Pakete sind nicht nötig.

## Installation mit automatischen Updates (empfohlen)

1. QGIS starten und **Erweiterungen › Erweiterungen verwalten und installieren…** öffnen.
2. Links **Einstellungen** wählen.
3. Unter **Erweiterungsrepositorys** auf **Hinzufügen…** klicken.
4. Als Name `GeoLoader` und als URL `https://raw.githubusercontent.com/LB8196/geoloader/main/plugins.xml` eintragen und mit **OK** bestätigen.
5. Links **Alle** wählen, nach „GeoLoader“ suchen und auf **Erweiterung installieren** klicken.
6. Den GeoLoader über **Erweiterungen › GeoLoader (LB)** oder über den Knopf in der Werkzeugleiste starten.

Neue Versionen meldet QGIS danach selbst. Sie erscheinen unter **Aktualisierbar**.

## Installation aus ZIP (ohne Update-Hinweise)

1. Die Datei `geoloader_lb.zip` aus dem neuesten Versionsordner unter https://github.com/LB8196/geoloader/tree/main/dist speichern. Die ZIP **nicht entpacken**.
2. In QGIS **Erweiterungen › Erweiterungen verwalten und installieren…** öffnen.
3. Links **Aus ZIP installieren** wählen, die ZIP-Datei auswählen und auf **Erweiterung installieren** klicken.
4. Eine Sicherheitswarnung zu Erweiterungen aus fremden Quellen mit **Ja** bestätigen.

## Erster Start

- Beim ersten Öffnen lädt der GeoLoader die aktuelle Liste der verfügbaren Dienste. Das dauert einige Sekunden.
- Arbeitsdaten wie die Dienstliste, Darstellungen und der Zwischenspeicher für Kacheln liegen im Ordner `GeoLoader_LB` in deinem Benutzerordner. Unter **Einstellungen…** lässt sich ein anderer Ordner wählen.

## Bedienung in Kürze

- **Ohne geöffnetes Projekt** legt der GeoLoader ein neues Projekt mit Unterordnern am gewählten Speicherort an.
- **Mit geöffnetem Projekt** fügt er die gewählten Layer in die Gruppe „GeoLoader“ ein. Die Dateien landen direkt am gewählten Ort, wahlweise als GeoPackage oder als Shapefiles.
- Bei jedem Abruf entsteht eine Datei `Datenquellen_<Name>.txt` mit allen Abfrage- und Download-Adressen und den Quellenvermerken.

## Aktualisieren und Entfernen

- **Aktualisieren:** Mit eingetragenem Repository unter **Aktualisierbar** auf **Erweiterung aktualisieren** klicken. Ohne Repository die neue ZIP wie oben über **Aus ZIP installieren** einspielen und QGIS danach neu starten.
- **Entfernen:** Unter **Erweiterungen verwalten und installieren… › Installiert › GeoLoader V1.0 (LB) › Deinstallieren** klicken. Den Ordner `GeoLoader_LB` im Benutzerordner kannst du danach von Hand löschen.

## Wenn etwas nicht klappt

- **„Python-Programm konnte nicht gestartet werden“:** Unter **Einstellungen…** das Python von QGIS eintragen. Unter Windows ist das zum Beispiel `C:\Program Files\QGIS 3.40.x\bin\python-qgis-ltr.bat`.
- **Dienste antworten nicht oder es kommen keine Daten:** Internetverbindung und Firewall prüfen. Die Ausgabe im Fenster zeigt, welcher Dienst nicht erreichbar war.
- **Der Abruf dauert lange:** Luftbilder und das DGM025 sind sehr groß. Beim zweiten Abruf kommen sie aus dem Zwischenspeicher.

## Daten und Haftung

Die Daten stammen von LGL, LGRB und LUBW. Die Datensätze von LGL und LGRB stehen unter der Datenlizenz Deutschland – Namensnennung 2.0. Bitte die Quellenvermerke aus `Datenquellen_<Name>.txt` bei jeder Weitergabe und auf Karten angeben.

Für die Daten gibt es keine Gewähr. Sie sind kein amtlicher Nachweis, zum Beispiel für Flurstücksgrenzen.
