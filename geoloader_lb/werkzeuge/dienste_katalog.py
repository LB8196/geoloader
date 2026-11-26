"""Liest aus, welche herunterladbaren Geodaten LGL, LGRB und LUBW anbieten, und schreibt einen Katalog nach
<Arbeitsordner>\\Einstellungen\\dienste_katalog.json. Das QGIS-Plugin ruft das Skript beim ersten Öffnen auf und ordnet die
Layer unter „Datengrundlagen“ dem jeweiligen Anbieter zu; gebiet_abrufen.py lädt die gewählten Layer.

Aufruf (macht die Maske selbst; von Hand nur zum Prüfen):
    "<QGIS-Ordner>\\bin\\python-qgis-ltr.bat" dienste_katalog.py

Es werden nur maschinenlesbare, amtliche Quellen ausgewertet – nichts wird geraten:
    LUBW   ArcGIS-REST-Verzeichnis …/arcgis/rest/services/wfs (alle WFS-Dienste der LUBW)
    LGL    WFS-Dienste aus dem Metadatenkatalog der GDI-BW (CSW, metadaten.geoportal-bw.de, Dienste auf
           owsproxy.lgl-bw.de), dazu fest der ALKIS-WFS; je Dienst alle Objektarten aus GetCapabilities.
           OGC API Features des LGL (ogcapi.lgl-bw.de): alle Collections, die nicht schon im ALKIS-WFS stecken.
    LGRB   ausschließlich das LGRB-Geoportal: alle Produkte der Produktart Geodaten
           (https://geoportal.lgrb-bw.de/produktsuche/produktart/geodaten, alle Seiten) mit ihren offiziellen
           Namen und allen Download-Dateien (ZIP) der Produktseiten – auch die Bodenschätzung (je Gemarkung).
           Die Seiten werden bei jedem Start neu gelesen; ist das Geoportal nicht erreichbar, bleiben die
           LGRB-Einträge des letzten Katalogs erhalten.
Ein Dienst kommt nur in den Katalog, wenn er beim Lesen tatsächlich antwortet (GetCapabilities mit Objektarten).
INSPIRE-Dienste (…INSP…) werden ausgelassen: gleiche Daten wie die Landesdienste, aber im INSPIRE-Schema.
Nur lesende Abfragen.
"""
import html
import json
import os
import re
import sys
from html.parser import HTMLParser
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
# Arbeitsordner des Plugins (Einstellungen, Stile, Cache, Projekte); setzt das QGIS-Plugin über LPBW_DATEN
DATEN = Path(os.environ.get("LPBW_DATEN") or (Path.home() / "GeoLoader_LB"))
ZIEL = DATEN / "Einstellungen" / "dienste_katalog.json"
def _version():
    try:
        m = re.search(r"^version=(.+)$", (Path(__file__).resolve().parent.parent / "metadata.txt")
                      .read_text(encoding="utf-8"), re.M)
        return m.group(1).strip() if m else "1"
    except OSError:
        return "1"


UA = {"User-Agent": f"GeoLoader-LB/{_version()} (QGIS-Plugin)"}
TIMEOUT = 40

CSW = "https://metadaten.geoportal-bw.de/geonetwork/srv/ger/csw"
LUBW_REST = "https://rips-gdi.lubw.baden-wuerttemberg.de/arcgis/rest/services/wfs"
LUBW_WFS = "https://rips-gdi.lubw.baden-wuerttemberg.de/arcgis/services/wfs/{}/MapServer/WFSServer"
ALKIS = "https://owsproxy.lgl-bw.de/owsproxy/wfs/WFS_LGL-BW_ALKIS"
OGCAPI = "https://ogcapi.lgl-bw.de/beta/pygeoapi"
# Hosts je Anbieter für die Suche im Metadatenkatalog; dazu Dienste, die immer geprüft werden
ANBIETER_HOSTS = {"LGL": "owsproxy.lgl-bw.de"}
IMMER = {"LGL": [ALKIS]}
# schon in der festen Auswahl (gebiet_abrufen.py LAYER) bzw. dort eigens verarbeitet
FEST_TYPEN = {"nora:v_al_tatsaechliche_nutzung", "nora:v_al_gebaeude", "nora:v_al_flurstueck",
              "nora:v_al_strasse_gewann", "app:bodschis.bodenschaetzung_altdaten"}

# LGRB-Geoportal
GEOPORTAL = "https://geoportal.lgrb-bw.de"
GEOPORTAL_LISTE = GEOPORTAL + "/produktsuche/produktart/geodaten"
# Thema der Produkte wie in der Produktliste des Geoportals (für unbekannte Produkte: Thema von der Produktseite)
THEMEN = ["Bodenkunde", "Hydrogeologie", "Ingenieurgeologie", "Geologie", "Rohstoffgeologie", "Erdbeben",
          "Geophysik", "Geotourismus"]
THEMA_BEKANNT = {
    "dgk50": "Geologie", "dgkbw": "Geologie", "dbk50": "Bodenkunde", "dmp": "Bodenkunde",
    "dhk50": "Hydrogeologie", "dighk50": "Ingenieurgeologie", "dkmr": "Rohstoffgeologie", "droh": "Rohstoffgeologie",
    "dbk50moor": "Bodenkunde", "dbodschis": "Bodenkunde", "dbsk": "Bodenkunde", "derdprad": "Erdbeben",
    "dgmp": "Geologie", "d2dseis": "Geophysik", "d3dseis": "Geophysik", "dgtp": "Geotourismus",
    "derosion": "Bodenkunde", "dhwgeo": "Geologie", "dgu500": "Geologie", "dhydsf": "Hydrogeologie",
    "dhge": "Hydrogeologie", "dhgk": "Hydrogeologie"}
# Produkte mit Kartenmappen (Titel/Beschreibung nennen das Gebiet, keine Kreis- oder Gemeindespalte)
AUSWAHL_BEKANNT = {"dhge": "mappe", "dhgk": "mappe"}
# Kurze, gängige Bezeichnungen (Kürzel wie im LGRB-Kartenviewer); der offizielle Name bleibt in "titel_offiziell"
KURZNAME = {
    "dgk50": "GK50 – Geologische Karte", "dgkbw": "GÜK – Geologische Übersichtskarten",
    "dbk50": "BK50 – Bodenkarte", "dmp": "BK50 – Musterprofile", "dbk50moor": "BK50 – Moorböden",
    "dhk50": "HK50 – Hydrogeologische Karte", "dighk50": "IGHK50 – Ingenieurgeologische Gefahrenhinweise",
    "dkmr": "KMR50 – Rohstoffvorkommen", "droh": "ROH – Rohstoffgewinnung",
    "dbodschis": "Bodenschätzung – Bodenfunktionen", "dbsk": "Bodenschätzung – Bodenfunktionen (ALK/ALB 2010)",
    "derdprad": "Erdbeben – Prüfbereiche Windenergie", "dgmp": "Geomorphologische Objekte",
    "d2dseis": "Seismik 2D – Profillinien", "d3dseis": "Seismik 3D – Messflächen", "dgtp": "Geotope",
    "derosion": "Bodenerosion (ABAG)", "dhwgeo": "Geogene Hintergrundwerte", "dgu500": "3D-Landesmodell (GÜK500)",
    "dhydsf": "Schutzfunktion der Grundwasserüberdeckung", "dhge": "Hydrogeologische Erkundung (historisch)",
    "dhgk": "Hydrogeologische Karte (historisch)"}


def kurzname(slug, titel):
    """Kurzname aus der Liste, sonst Kürzel in Klammern (z. B. „(GeoLa BK50MOOR)“) bzw. Titel ohne Maßstab."""
    if slug in KURZNAME:
        return KURZNAME[slug]
    t = re.sub(r",?\s*Vektordaten$", "", titel)
    m = re.search(r"\((?:GeoLa\s+)?([A-ZÄÖÜ][A-ZÄÖÜ0-9]{1,12})\)", t)
    rest = re.sub(r"\s*\([^)]*\)", "", t)
    rest = re.sub(r"\s+(von|in) Baden-Württemberg|\s*1\s*:\s*[\d\s.]+", "", rest).strip(" ,–-")
    return f"{m.group(1)} – {rest}" if m else rest or titel


LIZ = {"LGL": "© LGL-BW, dl-de/by-2-0, www.lgl-bw.de",
       "LGRB": "Datenquelle: Regierungspräsidium Freiburg – LGRB, www.lgrb-bw.de (dl-de/by-2-0)",
       "LUBW": "© LUBW Landesanstalt für Umwelt Baden-Württemberg"}
# LUBW-Dienste nach Themen (Rest: „Weitere“)
LUBW_THEMEN = [
    ("Blattschnitte", ("Blattschnitt",)),
    ("Schutzgebiete", ("schutzgebiet", "Naturdenkmal", "Naturpark", "Nationalpark", "Biosph", "FFH_Gebiet",
                       "Vogelschutz", "Ramsar")),
    ("Wasser", ("Gewaesser", "Wasser", "Quellen", "Ueberschwemm", "Stau", "Oberflaechenwasser", "Fisch",
                "Fliessgewaesser", "SchALVO", "Klaeranlage", "Boje")),
    ("Biotope, Arten, Moore", ("Biotop", "Maehwiese", "Streuobst", "Moor", "Wolf", "Erntebestand", "Oekologische")),
    ("Bezugsräume", ("Naturraum", "Vorkommensgebiet", "Ursprungsgebiet", "Produktionsraum")),
    ("Klima, Lärm, Luft, Energie", ("Globalstrahlung", "Ammoniak", "laerm", "Umweltzone", "Wasserkraft", "Windkraft",
                                    "Solar")),
    ("Abfall, Altlasten, Anlagen", ("Abfall", "Deponie", "Altlast", "Anlage")),
]


def hole(url, params=None, daten=None):
    if params:
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
    kopf = dict(UA)
    if daten is not None:
        kopf["Content-Type"] = "application/xml"
    with urllib.request.urlopen(urllib.request.Request(url, data=daten, headers=kopf), timeout=TIMEOUT) as r:
        return r.read()


def lokal(tag):
    return tag.rsplit("}", 1)[-1]


def wfs_capabilities(url):
    """(Diensttitel, [(Typname, Titel)]) aus GetCapabilities (WFS 2.0.0)."""
    xml = ET.fromstring(hole(url, {"SERVICE": "WFS", "REQUEST": "GetCapabilities", "VERSION": "2.0.0"}))
    if lokal(xml.tag) in ("ExceptionReport", "ServiceExceptionReport"):
        raise RuntimeError("Dienst meldet Fehler")
    titel_dienst = None
    for e in xml.iter():
        if lokal(e.tag) == "ServiceIdentification":
            titel_dienst = next(((k.text or "").strip() for k in e if lokal(k.tag) == "Title"), None)
            break
    typen = []
    for ft in xml.iter():
        if lokal(ft.tag) != "FeatureType":
            continue
        name = titel = None
        for k in ft:
            if lokal(k.tag) == "Name":
                name = (k.text or "").strip()
            elif lokal(k.tag) == "Title" and not titel:
                titel = (k.text or "").strip()
        if name:
            typen.append((name, titel or name))
    if not typen:
        raise RuntimeError("keine Objektarten in den Capabilities")
    return titel_dienst, typen


def csw_wfs(host):
    """WFS-Basis-URLs eines Hosts aus dem Metadatenkatalog der GDI-BW (Dienst-Metadaten, alle Seiten)."""
    urls, start = set(), 1
    while start and start < 3000:
        anfrage = f"""<?xml version="1.0" encoding="UTF-8"?>
<csw:GetRecords xmlns:csw="http://www.opengis.net/cat/csw/2.0.2" xmlns:ogc="http://www.opengis.net/ogc"
  service="CSW" version="2.0.2" resultType="results" startPosition="{start}" maxRecords="100">
 <csw:Query typeNames="csw:Record">
  <csw:ElementSetName>full</csw:ElementSetName>
  <csw:Constraint version="1.1.0"><ogc:Filter><ogc:And>
   <ogc:PropertyIsLike wildCard="%" singleChar="_" escapeChar="!">
    <ogc:PropertyName>AnyText</ogc:PropertyName><ogc:Literal>%{host}%</ogc:Literal></ogc:PropertyIsLike>
   <ogc:PropertyIsEqualTo><ogc:PropertyName>Type</ogc:PropertyName><ogc:Literal>service</ogc:Literal>
   </ogc:PropertyIsEqualTo>
  </ogc:And></ogc:Filter></csw:Constraint>
 </csw:Query>
</csw:GetRecords>""".encode("utf-8")
        xml = ET.fromstring(hole(CSW, daten=anfrage))
        ergebnis = next((e for e in xml.iter() if lokal(e.tag) == "SearchResults"), None)
        if ergebnis is None:
            raise RuntimeError("keine SearchResults in der CSW-Antwort")
        for e in ergebnis.iter():
            text = (e.text or "").strip()
            if lokal(e.tag) in ("URI", "references") and host in text:
                basis = text.split("?")[0].rstrip("/")
                if re.search(r"wfs", basis, re.I) and not re.search(r"INSP", basis):
                    urls.add(basis)
        try:
            weiter = int(ergebnis.get("nextRecord") or 0)
        except ValueError:
            weiter = 0
        start = weiter if weiter > start else 0
    return urls


class Seite(HTMLParser):
    """Liest aus einer Geoportal-Seite: Überschrift, Tabellenzeilen (Zellentexte + ZIP-Links), ZIP-Links außerhalb
    von Tabellen (mit der letzten Zwischenüberschrift), Produkt-Links und Seiten-Links (Blättern)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.h1, self._in_h1 = "", False
        self.zeilen, self._zeile, self._zelle = [], None, None
        self.lose, self.kontext, self._in_ueb = [], "", None
        self.produkte, self.seiten, self._produkt = {}, set(), None
        self.text = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "h1":
            self._in_h1 = True
        if tag in ("h2", "h3", "h4", "strong", "summary"):
            self._in_ueb = ""
        if tag == "tr":
            self._zeile = {"zellen": [], "links": []}
        if tag in ("td", "th") and self._zeile is not None:
            self._zelle = ""
        href = a.get("href") or ""
        if "/produkt/" in href:
            m = re.search(r"/produkt/([\w\-]+)", href)
            if m:
                self._produkt = [m.group(1), ""]
        if "page=" in href:
            self.seiten.add(html.unescape(href))
        for wert in a.values():
            for u in re.findall(r"[^\s\"'<>]+?\.zip\b", wert or ""):
                if self._zeile is not None:
                    self._zeile["links"].append(u)
                else:
                    self.lose.append((u, self.kontext))

    def handle_endtag(self, tag):
        if tag == "h1":
            self._in_h1 = False
        if tag in ("h2", "h3", "h4", "strong", "summary") and self._in_ueb is not None:
            if self._in_ueb.strip():
                self.kontext = " ".join(self._in_ueb.split())
            self._in_ueb = None
        if tag in ("td", "th") and self._zeile is not None and self._zelle is not None:
            self._zeile["zellen"].append(" ".join(self._zelle.split()))
            self._zelle = None
        if tag == "tr" and self._zeile is not None:
            if self._zeile["links"]:
                self.zeilen.append(self._zeile)
            self._zeile = None
        if tag == "a" and self._produkt:
            name = " ".join(self._produkt[1].split())
            if name and self._produkt[0] not in self.produkte:
                self.produkte[self._produkt[0]] = name
            self._produkt = None

    def handle_data(self, d):
        if self._in_h1:
            self.h1 += d
        if self._in_ueb is not None:
            self._in_ueb += d
        if self._zelle is not None:
            self._zelle += d
        if self._produkt:
            self._produkt[1] += d
        self.text.append(d)


def seite_lesen(url):
    p = Seite()
    p.roh = hole(url).decode("utf-8", "replace")
    p.feed(p.roh)
    return p


def alle_seiten(url, max_seiten=60):
    """Seite samt aller Folgeseiten (Drupal-Blättern ?page=N)."""
    def norm(u):
        t = urllib.parse.urlsplit(urllib.parse.urljoin(url, u).split("#")[0])
        q = [(k, v) for k, v in urllib.parse.parse_qsl(t.query) if not (k == "page" and v in ("", "0"))]
        return urllib.parse.urlunsplit((t.scheme, t.netloc, t.path, urllib.parse.urlencode(q), ""))
    erste = seite_lesen(url)
    seiten, gelesen, offen = [erste], {norm(url)}, set(erste.seiten)
    while offen and len(seiten) < max_seiten:
        voll = norm(offen.pop())
        if voll in gelesen or urllib.parse.urlsplit(voll).path != urllib.parse.urlsplit(url).path:
            continue
        gelesen.add(voll)
        p = seite_lesen(voll)
        seiten.append(p)
        offen |= p.seiten
    return seiten


KREIS_MUSTER = re.compile(r"_(\d{3}_[A-Za-z\-]+)_(?:gpkg|shp|tif)\.zip$")


def geoportal_produkt(slug, name_liste):
    """Eintrag für ein Produkt: offizieller Name, Thema, alle Download-Dateien und wie sie auszuwählen sind."""
    url = f"{GEOPORTAL}/produkt/{slug}"
    seiten = alle_seiten(url)
    titel = " ".join((seiten[0].h1 or name_liste or slug).split())
    text = " ".join(" ".join(seiten[0].text).split())
    thema = THEMA_BEKANNT.get(slug) or next((t for t in THEMEN if re.search(rf"\b{t}\b", text)), "Weitere")
    dateien, gesehen = [], set()
    for p in seiten:
        for z in p.zeilen:
            for u in z["links"]:
                u = urllib.parse.urljoin(url, html.unescape(u))
                if u not in gesehen:
                    gesehen.add(u)
                    dateien.append({"url": u, "zeile": z["zellen"]})
        for u, kontext in p.lose:
            u = urllib.parse.urljoin(url, html.unescape(u))
            if u not in gesehen:
                gesehen.add(u)
                dateien.append({"url": u, "zeile": [kontext] if kontext else []})
    # GeoPackage vor Shape: ist dieselbe Datei als _gpkg.zip vorhanden, die _shp.zip weglassen
    gpkg = {d["url"].replace("_gpkg.zip", "") for d in dateien if d["url"].endswith("_gpkg.zip")}
    dateien = [d for d in dateien if not (d["url"].endswith("_shp.zip") and d["url"][:-8] in gpkg)]
    if not dateien:
        # Seite zur Prüfung ablegen (Aufbau der Download-Links unbekannt)
        try:
            ziel = ZIEL.parent / "geoportal_pruefen"
            ziel.mkdir(parents=True, exist_ok=True)
            (ziel / f"{slug}.html").write_text(seiten[0].roh, encoding="utf-8")
        except Exception:
            pass
        raise RuntimeError("keine Download-Dateien (ZIP) auf der Produktseite – Seite unter "
                           "Einstellungen\\geoportal_pruefen abgelegt")
    for d in dateien:
        m = KREIS_MUSTER.search(d["url"])
        if m:
            d["kreis"] = m.group(1)
    if slug in AUSWAHL_BEKANNT:
        auswahl = AUSWAHL_BEKANNT[slug]
    elif all("kreis" in d for d in dateien):
        auswahl = "kreis"
    elif sum(1 for d in dateien if len(d["zeile"]) >= 3) >= len(dateien) * 0.8 and len(dateien) > 3:
        auswahl = "gemeinde"  # Tabelle je Gemarkung/Gemeinde/Landkreis
    elif len(dateien) == 1:
        auswahl = "land"
    else:
        auswahl = "lage"  # mehrere Pakete ohne Ortsangabe: alle laden, nur die im Abrufgebiet übernehmen
    art = "raster" if all("_tif" in d["url"] for d in dateien) else \
        "vektor" if all(re.search(r"_(gpkg|shp)\.zip$", d["url"]) for d in dateien) else "paket"
    hinweis = {"kreis": "Download je Land-/Stadtkreis", "gemeinde": "Download je Gemarkung",
               "land": "Download landesweit",
               "mappe": f"{len(dateien)} Mappen – geladen werden die, deren Titel/Beschreibung eine Gemeinde oder "
                        f"einen Kreis des Gebiets nennt",
               "lage": f"{len(dateien)} Pakete ohne Ortsangabe – beim ersten Abruf werden alle geladen"}[auswahl]
    return {"key": f"lgrb_{re.sub(r'[^0-9a-z]', '_', slug.lower())}", "anbieter": "LGRB", "gruppe": thema,
            "titel": kurzname(slug, titel), "titel_offiziell": titel, "url": url, "typ": None, "limit": 0,
            "quelle": "lgrb_geoportal",
            "extra": {"art": art, "auswahl": auswahl, "dateien": dateien, "hinweis": hinweis},
            "lizenz": LIZ["LGRB"]}


def geoportal_katalog():
    produkte = {}
    for p in alle_seiten(GEOPORTAL_LISTE):
        for slug, name in p.produkte.items():
            produkte.setdefault(slug, name)
    if not produkte:
        raise RuntimeError("keine Produkte in der Produktliste")
    eintraege, fehler = [], []

    def lesen(slug):
        try:
            return geoportal_produkt(slug, produkte[slug]), None
        except Exception as e:
            return None, f"LGRB-Geoportal {slug}: {str(e)[:150]}"

    with ThreadPoolExecutor(6) as pool:
        for e, f in pool.map(lesen, sorted(produkte)):
            if e:
                eintraege.append(e)
                print(f"LGRB – {e['gruppe']}: {e['titel']} ({len(e['extra']['dateien'])} Dateien, "
                      f"{e['extra']['hinweis']})")
            else:
                fehler.append(f)
                print(f)
    return eintraege, fehler, len(produkte)


def ascii_name(t):
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        t = t.replace(a, b)
    return t


def schluessel(praefix, typ):
    kurz = typ.split(":")[-1].lower()
    for p in ("v_al_", "bodschis.", "geola_"):
        kurz = kurz.replace(p, "")
    return f"{praefix}_" + "".join(c if c.isalnum() else "_" for c in kurz).strip("_")


def lubw_thema(name):
    for gruppe, muster in LUBW_THEMEN:
        if any(m.lower() in name.lower() for m in muster):
            return gruppe
    return "Weitere"


def dienst_gruppe(url, titel):
    if url == ALKIS:
        return "ALKIS (Liegenschaftskataster)"
    if "lgrb_erd" in url:
        return "Ingenieurgeologie und Erdbeben"
    t = re.sub(r"^(WFS\s*)?(LGL[- ]BW|LGRB[- ]BW|LGRB)?\s*[:\-–]?\s*", "", titel or "", flags=re.I).strip()
    return t or url.rsplit("/", 1)[-1]


def main():
    eintraege, fehler, quellen = [], [], []
    # ---------------- LUBW: alle WFS-Dienste aus dem ArcGIS-REST-Verzeichnis
    try:
        info = json.loads(hole(LUBW_REST, {"f": "json"}))
        n = 0
        for s in info.get("services", []):
            if s.get("type") != "MapServer":
                continue
            name = s["name"].split("/")[-1]
            eintraege.append({"key": "lubw_" + ascii_name(name.lower()), "anbieter": "LUBW", "gruppe": lubw_thema(name),
                              "titel": name.replace("_", " "), "url": LUBW_WFS.format(name), "typ": None,
                              "limit": 1000, "extra": {}, "quelle": "lubw", "lizenz": LIZ["LUBW"]})
            n += 1
        quellen.append(f"LUBW-REST-Verzeichnis: {n} WFS-Dienste")
        print(f"LUBW: {n} WFS-Dienste (ArcGIS-REST-Verzeichnis)")
    except Exception as e:
        fehler.append(f"LUBW-Verzeichnis: {e}")
        print(f"LUBW-Verzeichnis FEHLER: {e}")

    # ---------------- LGL und LGRB: WFS-Dienste aus dem Metadatenkatalog der GDI-BW
    dienste = []
    for anbieter, host in ANBIETER_HOSTS.items():
        urls = set(IMMER.get(anbieter, []))
        try:
            gefunden = csw_wfs(host)
            urls |= gefunden
            quellen.append(f"Metadatenkatalog GDI-BW ({host}): {len(gefunden)} WFS-Dienste")
            print(f"{anbieter}: {len(gefunden)} WFS-Dienste im Metadatenkatalog der GDI-BW")
        except Exception as e:
            fehler.append(f"Metadatenkatalog GDI-BW ({host}): {str(e)[:150]}")
            print(f"{anbieter}: Metadatenkatalog nicht lesbar ({str(e)[:150]}) – nur fest hinterlegte Dienste")
        dienste += [(anbieter, u) for u in sorted(urls)]

    def pruefen(d):
        try:
            return d, wfs_capabilities(d[1]), None
        except Exception as e:
            return d, None, str(e)[:150]

    with ThreadPoolExecutor(8) as pool:
        for (anbieter, url), caps, fehlertext in pool.map(pruefen, dienste):
            if caps is None:
                fehler.append(f"{url}: {fehlertext}")
                print(f"{anbieter}: nicht verfügbar ({url}): {fehlertext}")
                continue
            titel_dienst, typen = caps
            gruppe = dienst_gruppe(url, titel_dienst)
            praefix = "alkis" if url == ALKIS else anbieter.lower()
            neu = 0
            for typ, titel in typen:
                if typ in FEST_TYPEN or "zuordnung" in typ.lower():  # reine Zuordnungstabellen ohne Geometrie
                    continue
                extra = {"NAMESPACES": "xmlns(app,http://www.deegree.org/app)"} if typ.startswith("app:") else {}
                eintraege.append({"key": schluessel(praefix, typ), "anbieter": anbieter, "gruppe": gruppe,
                                  "titel": titel, "url": url, "typ": typ,
                                  "limit": 5000 if anbieter == "LGRB" else 100000, "extra": extra,
                                  "quelle": "alkis" if url == ALKIS else anbieter.lower(),
                                  "lizenz": LIZ[anbieter]})
                neu += 1
            print(f"{anbieter} – {gruppe}: {neu} Objektarten ({url})")

    # ---------------- LGL: OGC API Features (Collections, die nicht schon im ALKIS-WFS stecken)
    try:
        im_wfs = {e["typ"].split(":")[-1].replace("v_al_", "").replace("_", "")
                  for e in eintraege if e["url"] == ALKIS} | {"tatsaechlichenutzung", "gebaeude", "flurstueck",
                                                              "strassegewann"}
        info = json.loads(hole(f"{OGCAPI}/collections", {"f": "json"}))
        n = 0
        for c in info.get("collections", []):
            cid = c.get("id")
            if not cid or cid.replace("_", "").lower() in im_wfs:
                continue
            t = c.get("title") or cid
            gruppe = ("ALKIS (Liegenschaftskataster)" if t.startswith("ALKIS") else
                      "Festpunkte (AFIS)" if t.startswith("AFIS") else
                      "Verwaltungsgrenzen (ATKIS Basis-DLM)" if "ATKIS" in t or "DLM" in t else "OGC API Features")
            eintraege.append({"key": f"lglapi_{re.sub(r'[^0-9a-z]', '_', cid.lower())}", "anbieter": "LGL",
                              "gruppe": gruppe, "titel": f"{t} (OGC API)", "url": f"{OGCAPI}/collections/{cid}/items",
                              "typ": cid, "limit": 1000, "extra": {}, "quelle": "ogcapi", "lizenz": LIZ["LGL"]})
            n += 1
        quellen.append(f"LGL OGC API Features: {n} Collections")
        print(f"LGL: {n} Collections der OGC API Features")
    except Exception as e:
        fehler.append(f"LGL OGC API: {str(e)[:150]}")
        print(f"LGL OGC API FEHLER: {str(e)[:150]}")

    # ---------------- LGRB: ausschließlich das Geoportal (alle Produkte der Produktart Geodaten)
    try:
        lgrb, lgrb_fehler, n = geoportal_katalog()
        eintraege += lgrb
        fehler += lgrb_fehler
        quellen.append(f"LGRB-Geoportal: {n} Produkte, {len(lgrb)} gelesen")
        print(f"LGRB-Geoportal: {len(lgrb)} von {n} Produkten gelesen")
    except Exception as e:
        fehler.append(f"LGRB-Geoportal: {str(e)[:150]}")
        alt = []
        try:
            alt = [x for x in json.loads(ZIEL.read_text(encoding="utf-8")).get("eintraege", [])
                   if x.get("quelle") == "lgrb_geoportal"]
        except Exception:
            pass
        eintraege += alt
        quellen.append(f"LGRB-Geoportal nicht erreichbar – {len(alt)} Produkte aus dem letzten Katalog")
        print(f"LGRB-Geoportal FEHLER: {str(e)[:150]} – {len(alt)} Produkte aus dem letzten Katalog übernommen")

    # doppelte Schlüssel eindeutig machen
    gesehen = {}
    for e in eintraege:
        k = e["key"]
        if k in gesehen:
            gesehen[k] += 1
            e["key"] = f"{k}_{gesehen[k]}"
        else:
            gesehen[k] = 1
    ZIEL.parent.mkdir(parents=True, exist_ok=True)
    ZIEL.write_text(json.dumps({"stand": datetime.now().isoformat(timespec="seconds"), "quellen": quellen,
                                "eintraege": eintraege, "fehler": fehler}, ensure_ascii=False, indent=1),
                    encoding="utf-8")
    print(f"\nKatalog mit {len(eintraege)} Layern gespeichert: {ZIEL}")
    if fehler:
        print(f"{len(fehler)} Dienst(e) nicht erreichbar (siehe oben)")
    sys.stdout.flush()


if __name__ == "__main__":
    main()
