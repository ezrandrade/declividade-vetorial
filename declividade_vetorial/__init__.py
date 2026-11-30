# -*- coding: utf-8 -*-
"""Plugin Declividade Vetorial para QGIS 3.x (Qt5) e 4.x (Qt6)."""


def classFactory(iface):  # noqa: N802 (nome exigido pelo QGIS)
    from .plugin import DeclividadeVetorialPlugin
    return DeclividadeVetorialPlugin(iface)
