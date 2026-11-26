"""Menüeintrag und Werkzeugleistenknopf; öffnet den Dialog (eine Instanz je QGIS-Sitzung)."""
from pathlib import Path

from qgis.PyQt.QtGui import QIcon
try:  # Qt6 (QGIS 4): QAction liegt in QtGui
    from qgis.PyQt.QtGui import QAction
except ImportError:  # Qt5 (QGIS 3)
    from qgis.PyQt.QtWidgets import QAction

HIER = Path(__file__).resolve().parent
MENUE = "&GeoLoader (LB)"
TITEL = "GeoLoader V1.0 (LB)"


class GeoLoaderPlugin:
    def __init__(self, iface):
        self.iface = iface
        self.aktion = None
        self.dialog = None

    def initGui(self):  # noqa: N802
        self.aktion = QAction(QIcon(str(HIER / "icon.png")), f"{TITEL} …", self.iface.mainWindow())
        self.aktion.setToolTip("Grundlagendaten BW als Layer laden")
        self.aktion.triggered.connect(self.zeigen)
        self.iface.addPluginToMenu(MENUE, self.aktion)
        self.iface.addToolBarIcon(self.aktion)

    def unload(self):
        if self.dialog is not None:
            self.dialog.beenden()
            self.dialog.deleteLater()
            self.dialog = None
        self.iface.removePluginMenu(MENUE, self.aktion)
        self.iface.removeToolBarIcon(self.aktion)

    def zeigen(self):
        if self.dialog is None:
            from .dialog import Maske
            self.dialog = Maske(self.iface)
        self.dialog.modus_erkennen()
        self.dialog.show()
        self.dialog.raise_()
        self.dialog.activateWindow()
        self.dialog.erstes_oeffnen()
