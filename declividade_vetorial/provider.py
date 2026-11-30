# -*- coding: utf-8 -*-
import os

from qgis.core import QgsProcessingProvider
from qgis.PyQt.QtGui import QIcon

from .algorithm import DeclividadeVetorialAlgorithm


class DeclividadeProvider(QgsProcessingProvider):

    def loadAlgorithms(self):  # noqa: N802
        self.addAlgorithm(DeclividadeVetorialAlgorithm())

    def id(self):
        return 'declividade'

    def name(self):
        return 'Declividade Vetorial'

    def longName(self):  # noqa: N802
        return self.name()

    def icon(self):
        return QIcon(os.path.join(os.path.dirname(__file__), 'icon.svg'))
