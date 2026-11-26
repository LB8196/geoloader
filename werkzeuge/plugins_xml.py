"""Erzeugt plugins.xml für ein eigenes QGIS-Plugin-Repository (Updates über den QGIS-Erweiterungsmanager).

Aufruf:  python plugins_xml.py <Pfad zu geoloader_lb> <Download-URL der ZIP> [plugins.xml]
Die Nutzer tragen die Adresse der plugins.xml einmal unter Erweiterungen › Erweiterungen verwalten › Einstellungen ›
Repositorys ein; danach meldet QGIS neue Versionen selbst.
"""
import configparser
import sys
from datetime import date
from pathlib import Path
from xml.sax.saxutils import escape

ordner, url = Path(sys.argv[1]), sys.argv[2]
ziel = Path(sys.argv[3]) if len(sys.argv) > 3 else Path("plugins.xml")
cp = configparser.ConfigParser(interpolation=None)
cp.read(ordner / "metadata.txt", encoding="utf-8")
m = cp["general"]
g = lambda k, d="": escape(m.get(k, d))
xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<plugins>
  <pyqgis_plugin name="{g('name')}" version="{g('version')}" plugin_id="{ordner.name}">
    <description><![CDATA[{m.get('description', '')}]]></description>
    <about><![CDATA[{m.get('about', '')}]]></about>
    <version>{g('version')}</version>
    <qgis_minimum_version>{g('qgisMinimumVersion')}</qgis_minimum_version>
    <qgis_maximum_version>{g('qgisMaximumVersion', '3.99')}</qgis_maximum_version>
    <supports_qt6>{g('supportsQt6', 'False')}</supports_qt6>
    <homepage>{g('homepage')}</homepage>
    <file_name>{escape(Path(url).name)}</file_name>
    <icon>{g('icon')}</icon>
    <author_name>{g('author')}</author_name>
    <download_url>{escape(url)}</download_url>
    <uploaded_by>{g('author')}</uploaded_by>
    <create_date>{date.today().isoformat()}</create_date>
    <update_date>{date.today().isoformat()}</update_date>
    <experimental>{g('experimental', 'False')}</experimental>
    <deprecated>{g('deprecated', 'False')}</deprecated>
    <tracker>{g('tracker')}</tracker>
    <repository>{g('repository')}</repository>
    <tags>{g('tags')}</tags>
  </pyqgis_plugin>
</plugins>
"""
ziel.write_text(xml, encoding="utf-8")
print(f"{ziel} geschrieben: {m.get('name')} {m.get('version')} -> {url}")
