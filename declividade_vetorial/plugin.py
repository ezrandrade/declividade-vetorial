# -*- coding: utf-8 -*-
import os

from qgis.core import QgsApplication
from qgis.PyQt.QtGui import QIcon

try:  # Qt6 (QGIS 4): QAction está em QtGui
    from qgis.PyQt.QtGui import QAction
except ImportError:  # Qt5 (QGIS 3)
    from qgis.PyQt.QtWidgets import QAction

from .provider import DeclividadeProvider

ALG_ID = 'declividade:declividade_vetorial'
MENU = 'Declividade Vetorial'


class DeclividadeVetorialPlugin(object):

    def __init__(self, iface):
        self.iface = iface
        self.provider = None
        self.action = None

    # Chamado pelo QGIS antes de initGui (hasProcessingProvider=yes)
    def initProcessing(self):  # noqa: N802
        if self.provider is None:
            self.provider = DeclividadeProvider()
            QgsApplication.processingRegistry().addProvider(self.provider)

    def initGui(self):  # noqa: N802
        self.initProcessing()
        icon = QIcon(os.path.join(os.path.dirname(__file__), 'icon.svg'))
        self.action = QAction(icon, 'Declividade vetorial (MDE → classes)…',
                              self.iface.mainWindow())
        self.action.triggered.connect(self.run)
        self.iface.addToolBarIcon(self.action)
        self.iface.addPluginToRasterMenu(MENU, self.action)

    def unload(self):
        if self.action is not None:
            self.iface.removePluginRasterMenu(MENU, self.action)
            self.iface.removeToolBarIcon(self.action)
            self.action = None
        if self.provider is not None:
            QgsApplication.processingRegistry().removeProvider(self.provider)
            self.provider = None

    def run(self):
        # O diálogo de Processing fornece: barra de progresso, cancelamento,
        # seleção de formato ao salvar (GeoPackage por padrão) e camada
        # temporária.
        import processing
        processing.execAlgorithmDialog(ALG_ID, {})
