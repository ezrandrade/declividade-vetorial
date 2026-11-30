# -*- coding: utf-8 -*-
"""Algoritmo de Processing: MDE -> declividade -> classes -> sieve -> vetor.

Todo o processamento raster usa diretamente as bindings GDAL/NumPy, que
acompanham o QGIS em todas as plataformas. Assim o plugin não depende dos
nomes e parâmetros dos algoritmos 'gdal:*' e 'native:*', que mudam entre
versões do QGIS.

/***************************************************************************
 *   This program is free software; you can redistribute it and/or modify  *
 *   it under the terms of the GNU General Public License as published by  *
 *   the Free Software Foundation; either version 3 of the License, or     *
 *   (at your option) any later version.                                   *
 ***************************************************************************/
"""
import contextlib
import math
import os
import uuid

import numpy as np
from osgeo import gdal, ogr, osr

from qgis.core import (
    Qgis,
    QgsCategorizedSymbolRenderer,
    QgsColorBrewerColorRamp,
    QgsDistanceArea,
    QgsFeature,
    QgsField,
    QgsFields,
    QgsGeometry,
    QgsProcessingAlgorithm,
    QgsProcessingException,
    QgsProcessingLayerPostProcessorInterface,
    QgsProcessingParameterBand,
    QgsProcessingParameterBoolean,
    QgsProcessingParameterEnum,
    QgsProcessingParameterFeatureSink,
    QgsProcessingParameterNumber,
    QgsProcessingParameterRasterLayer,
    QgsProcessingParameterString,
    QgsProcessingUtils,
    QgsRendererCategory,
    QgsStyle,
    QgsSymbol,
    QgsVectorLayer,
)
from qgis.PyQt.QtCore import QCoreApplication, QMetaType, QVariant
from qgis.PyQt.QtGui import QColor, QIcon

from . import schemes as S
from .smoothing import topo_smooth

HELP_URL = ('https://github.com/ezrandrade/declividade-vetorial/blob/main/'
            'docs/MANUAL.md')
GTIFF_OPTS = ['COMPRESS=LZW', 'TILED=YES', 'BIGTIFF=IF_SAFER']


# ---------------------------------------------------------------------------
# Compatibilidade QGIS 3.40 … 4.x (enums com e sem escopo)
# ---------------------------------------------------------------------------
def _enum(*candidates):
    """Devolve o primeiro enum existente entre os caminhos informados."""
    import qgis.core as qc
    for path in candidates:
        obj = qc
        try:
            for part in path.split('.'):
                obj = getattr(obj, part)
            return obj
        except AttributeError:
            continue
    raise AttributeError('Nenhum enum encontrado: %s' % (candidates,))


SRC_POLYGON = _enum('Qgis.ProcessingSourceType.VectorPolygon',
                    'QgsProcessing.TypeVectorPolygon')
NUM_INT = _enum('Qgis.ProcessingNumberParameterType.Integer',
                'QgsProcessingParameterNumber.Integer')
NUM_DOUBLE = _enum('Qgis.ProcessingNumberParameterType.Double',
                   'QgsProcessingParameterNumber.Double')
FLAG_ADV = _enum('Qgis.ProcessingParameterFlag.Advanced',
                 'QgsProcessingParameterDefinition.FlagAdvanced')
WKB_MPOLY = _enum('Qgis.WkbType.MultiPolygon',
                  'QgsWkbTypes.MultiPolygon')
FAST_INSERT = _enum('QgsFeatureSink.Flag.FastInsert',
                    'QgsFeatureSink.FastInsert')
AREA_M2 = _enum('Qgis.AreaUnit.SquareMeters',
                'QgsUnitTypes.AreaSquareMeters')

if Qgis.QGIS_VERSION_INT >= 33800:  # QgsField aceita QMetaType
    _FIELD_TYPES = {'int': QMetaType.Type.Int,
                    'double': QMetaType.Type.Double,
                    'str': QMetaType.Type.QString}
else:  # pragma: no cover - versões anteriores (só para testes)
    _FIELD_TYPES = {'int': QVariant.Int, 'double': QVariant.Double,
                    'str': QVariant.String}


def _field(name, kind, length=0, prec=0):
    return QgsField(name, _FIELD_TYPES[kind], '', length, prec)


@contextlib.contextmanager
def gdal_exceptions():
    """Liga exceções GDAL/OGR/OSR só durante o processamento e restaura o
    estado anterior (não altera o comportamento global do QGIS)."""
    mods = (gdal, ogr, osr)
    previous = [m.GetUseExceptions() for m in mods]
    for m in mods:
        m.UseExceptions()
    try:
        yield
    finally:
        for m, was_on in zip(mods, previous):
            if not was_on:
                m.DontUseExceptions()


# ---------------------------------------------------------------------------
# Cores
# ---------------------------------------------------------------------------
# YlOrRd (ColorBrewer, 9 classes): usado se a rampa não existir no estilo
_YLORRD9 = ['#ffffcc', '#ffeda0', '#fed976', '#feb24c', '#fd8d3c',
            '#fc4e2a', '#e31a1c', '#bd0026', '#800026']


def _interpolate(hex_colors, n):
    base = [QColor(h) for h in hex_colors]
    out = []
    for i in range(n):
        t = 0.0 if n == 1 else i / float(n - 1) * (len(base) - 1)
        a = int(math.floor(t))
        b = min(a + 1, len(base) - 1)
        f = t - a
        ca, cb = base[a], base[b]
        out.append(QColor(int(ca.red() + (cb.red() - ca.red()) * f),
                          int(ca.green() + (cb.green() - ca.green()) * f),
                          int(ca.blue() + (cb.blue() - ca.blue()) * f)))
    return out


def _distinct(cols, n):
    return cols is not None and len(set(c.name() for c in cols)) >= min(n, 2)


def ramp_colors(n, ramp_name='YlOrRd', invert=False):
    """n cores da rampa, do claro para o escuro."""
    cols = None
    ramp = QgsStyle.defaultStyle().colorRamp(ramp_name)
    if ramp is not None:
        if n == 1:
            cols = [ramp.color(1.0)]
        else:
            cols = [ramp.color(i / float(n - 1)) for i in range(n)]
        # As rampas ColorBrewer do estilo são discretas (5 cores por
        # padrão): se houver repetição, recria com o número exato de cores.
        if len(set(c.name() for c in cols)) < n and 3 <= n <= 9:
            cb = QgsColorBrewerColorRamp(ramp_name, n)
            if cb.count() == n:
                cols = [cb.color(i / float(n - 1)) for i in range(n)]
    if not _distinct(cols, n):
        cols = _interpolate(_YLORRD9, n)
    if invert:
        cols = list(reversed(cols))
    return cols


# ---------------------------------------------------------------------------
# Pós-processador: simbologia aplicada no thread principal após o carregamento
# ---------------------------------------------------------------------------
_POSTPROCESSORS = []  # mantém referências vivas (evita coleta pelo GC)


class SlopeStyler(QgsProcessingLayerPostProcessorInterface):

    def __init__(self, layer_name, classes, ramp_name, invert):
        super(SlopeStyler, self).__init__()
        self.layer_name = layer_name
        self.classes = classes  # [(valor, rótulo)]
        self.ramp_name = ramp_name
        self.invert = invert

    def postProcessLayer(self, layer, context, feedback):  # noqa: N802
        if not isinstance(layer, QgsVectorLayer):
            return
        layer.setName(self.layer_name)
        colors = ramp_colors(len(self.classes), self.ramp_name, self.invert)
        cats = []
        for (value, label), color in zip(self.classes, colors):
            sym = QgsSymbol.defaultSymbol(layer.geometryType())
            sym.setColor(color)
            sl = sym.symbolLayer(0)
            if sl is not None:
                sl.setStrokeColor(QColor(color))  # contorno = preenchimento
                sl.setStrokeWidth(0.26)
            cats.append(QgsRendererCategory(value, sym, label))
        renderer = QgsCategorizedSymbolRenderer('classe', cats)
        ramp = QgsStyle.defaultStyle().colorRamp(self.ramp_name)
        if ramp is not None:
            renderer.setSourceColorRamp(ramp)
        layer.setRenderer(renderer)
        layer.triggerRepaint()


# ---------------------------------------------------------------------------
# Algoritmo
# ---------------------------------------------------------------------------
class DeclividadeVetorialAlgorithm(QgsProcessingAlgorithm):

    INPUT = 'INPUT'
    BAND = 'BAND'
    UNIT = 'UNIDADE'
    SCHEME = 'CLASSIFICADOR'
    NCLASSES = 'N_CLASSES'
    CUSTOM = 'LIMITES_PERSONALIZADOS'
    SIEVE = 'PIXELS_MINIMOS'
    EIGHT = 'OITO_VIZINHOS'
    ZFACTOR = 'FATOR_Z'
    DISSOLVE = 'DISSOLVER'
    VTYPE = 'TIPO_VETOR'
    SMOOTH_ITER = 'SUAVIZAR_ITERACOES'
    SMOOTH_TOL = 'SUAVIZAR_TOLERANCIA'
    RAMP = 'RAMPA'
    INVERT = 'INVERTER_RAMPA'
    OUTPUT = 'OUTPUT'

    UNITS = ['Graus (°)', 'Percentual (%)']
    VTYPES = ['Suavizado', 'Baseado em pixels']

    # ------------------------------------------------------------ metadados
    def tr(self, s):
        return QCoreApplication.translate('DeclividadeVetorial', s)

    def createInstance(self):  # noqa: N802
        return DeclividadeVetorialAlgorithm()

    def name(self):
        return 'declividade_vetorial'

    def displayName(self):  # noqa: N802
        return self.tr('Declividade vetorial (MDE → classes)')

    def group(self):
        return self.tr('Geomorfometria')

    def groupId(self):  # noqa: N802
        return 'geomorfometria'

    def icon(self):
        return QIcon(os.path.join(os.path.dirname(__file__), 'icon.svg'))

    def helpUrl(self):  # noqa: N802
        return HELP_URL

    def shortHelpString(self):  # noqa: N802
        rows = []
        for s in S.FIXED_SCHEMES:
            u = '°' if s['unit'] == S.DEG else '%'
            rows.append('<li><b>%s</b> (%s): %s</li>' % (
                s['short'], u, ', '.join(S.fmt(b) for b in s['breaks'])))
        return self.tr(
            '<p>Calcula a declividade de um MDE (GDAL, método de Horn), '
            'reclassifica, remove pixels isolados (GDAL Sieve) e '
            'vetoriza.</p>'
            '<p><b>Sistemas fixos</b> (limites internos, na unidade '
            'original; convertidos automaticamente para a unidade '
            'escolhida):</p><ul>%s</ul>'
            '<p><b>Tipo de resultado</b>: <i>Suavizado</i> arredonda os '
            'limites preservando a topologia entre classes (para mapas); '
            '<i>Baseado em pixels</i> mantém as bordas em degrau, fiéis ao '
            'raster (para estatísticas de área).</p>'
            '<p><b>Parâmetros avançados</b>: número de classes (só Jenks, '
            'Quantis e Intervalos iguais), limites (só Personalizado), '
            'banda (só MDE multibanda), suavização, fator de escala e '
            'rampa.</p>'
            '<p><b>Pixels mínimos</b>: regiões com menos pixels que o '
            'limiar são incorporadas à classe vizinha dominante antes da '
            'vetorização. Use 2 para eliminar apenas pixels isolados; '
            'valores maiores definem uma área mínima mapeável (ex.: '
            '11 px × 900 m² ≈ 1 ha em MDE de 30 m).</p>'
            '<p><b>MDE em coordenadas geográficas</b>: o fator de escala é '
            'ajustado automaticamente (≈111 120 m/grau), mas o ideal é '
            'reprojetar para um SRC métrico (UTM/SIRGAS 2000).</p>'
            '<p><b>Resolução</b>: MDEs mais grosseiros subestimam a '
            'declividade; limiares altos (ex.: 45° da APP) tendem a ser '
            'sub-representados em MDE de 30 m ou 90 m.</p>') % ''.join(rows)

    # ---------------------------------------------------------- parâmetros
    def initAlgorithm(self, config=None):  # noqa: N802
        radio = {'widget_wrapper': {'useCheckBoxes': True, 'columns': 2}}

        self.addParameter(QgsProcessingParameterRasterLayer(
            self.INPUT, self.tr('Modelo Digital de Elevação (MDE)')))
        p = QgsProcessingParameterEnum(
            self.UNIT, self.tr('Unidade da declividade'),
            options=self.UNITS, defaultValue=1)
        p.setMetadata(radio)
        self.addParameter(p)
        self.addParameter(QgsProcessingParameterEnum(
            self.SCHEME, self.tr('Classificador'),
            options=S.scheme_names(), defaultValue=0))
        p = QgsProcessingParameterEnum(
            self.VTYPE, self.tr('Tipo de resultado vetorial'),
            options=self.VTYPES, defaultValue=0)
        p.setMetadata(radio)
        self.addParameter(p)
        self.addParameter(QgsProcessingParameterNumber(
            self.SIEVE,
            self.tr('Remover regiões menores que N pixels '
                    '(pixels isolados)'),
            type=NUM_INT, defaultValue=4, minValue=0))
        self.addParameter(QgsProcessingParameterBoolean(
            self.EIGHT, self.tr('Usar vizinhança de 8 pixels (diagonais)'),
            defaultValue=True))
        self.addParameter(QgsProcessingParameterBoolean(
            self.DISSOLVE,
            self.tr('Dissolver polígonos por classe (multipartes)'),
            defaultValue=False))

        # Parâmetros avançados (seção recolhida no diálogo)
        advanced = [
            QgsProcessingParameterNumber(
                self.NCLASSES,
                self.tr('Número de classes – só para Jenks, Quantis e '
                        'Intervalos iguais (vazio = 5)'),
                type=NUM_INT, defaultValue=None, optional=True,
                minValue=2, maxValue=12),
            QgsProcessingParameterString(
                self.CUSTOM,
                self.tr('Limites – só para o classificador Personalizado '
                        '(na unidade escolhida, ex.: 3; 8; 20; 45; 75)'),
                defaultValue='', optional=True),
            QgsProcessingParameterBand(
                self.BAND, self.tr('Banda de elevação (MDE multibanda)'),
                defaultValue=1, parentLayerParameterName=self.INPUT,
                optional=True),
            QgsProcessingParameterNumber(
                self.SMOOTH_ITER,
                self.tr('Suavização: iterações de Chaikin (1–5)'),
                type=NUM_INT, defaultValue=3, minValue=1, maxValue=5),
            QgsProcessingParameterNumber(
                self.SMOOTH_TOL,
                self.tr('Suavização: tolerância de simplificação '
                        '(em pixels; 0 = não simplificar)'),
                type=NUM_DOUBLE, defaultValue=0.75, minValue=0.0,
                maxValue=3.0),
            QgsProcessingParameterNumber(
                self.ZFACTOR,
                self.tr('Fator de escala (unidades verticais por unidade '
                        'horizontal; 0 = automático: 1 em SRC métrico, '
                        '111120 em graus, 100 se a elevação estiver em cm)'),
                type=NUM_DOUBLE, defaultValue=0.0, minValue=0.0),
            QgsProcessingParameterString(
                self.RAMP, self.tr('Rampa de cores (estilo do QGIS)'),
                defaultValue='YlOrRd'),
            QgsProcessingParameterBoolean(
                self.INVERT, self.tr('Inverter rampa'), defaultValue=False),
        ]
        for p in advanced:
            p.setFlags(p.flags() | FLAG_ADV)
            self.addParameter(p)

        self.addParameter(QgsProcessingParameterFeatureSink(
            self.OUTPUT, self.tr('Classes de declividade'),
            type=SRC_POLYGON))

    def checkParameterValues(self, parameters, context):  # noqa: N802
        ok, msg = super(DeclividadeVetorialAlgorithm,
                        self).checkParameterValues(parameters, context)
        if not ok:
            return ok, msg
        scheme = S.ALL_SCHEMES[
            self.parameterAsEnum(parameters, self.SCHEME, context)]
        if scheme['key'] == 'custom':
            txt = self.parameterAsString(parameters, self.CUSTOM, context)
            try:
                S.parse_custom_breaks(txt or '')
            except ValueError:
                return False, self.tr(
                    'Classificador "Personalizado": informe os limites em '
                    '"Parâmetros avançados ▸ Limites" '
                    '(ex.: 3; 8; 20; 45; 75).')
        return True, ''

    # ----------------------------------------------------------- execução
    def processAlgorithm(self, parameters, context, feedback):  # noqa: N802
        tmp = QgsProcessingUtils.tempFolder()
        tag = uuid.uuid4().hex[:8]
        paths = {
            'slope': os.path.join(tmp, 'declividade_%s.tif' % tag),
            'class': os.path.join(tmp, 'classes_%s.tif' % tag),
            'poly': os.path.join(tmp, 'poligonos_%s.gpkg' % tag),
        }
        try:
            with gdal_exceptions():
                return self._run(parameters, context, feedback, paths)
        finally:
            for p in paths.values():
                with contextlib.suppress(OSError):
                    if os.path.exists(p):
                        os.remove(p)

    def _read_params(self, parameters, context):
        P = self.parameterAsInt
        n_cls = 5
        if parameters.get(self.NCLASSES) not in (None, ''):
            n_cls = P(parameters, self.NCLASSES, context) or 5
        unit_idx = self.parameterAsEnum(parameters, self.UNIT, context)
        vtype = self.parameterAsEnum(parameters, self.VTYPE, context)
        return {
            'layer': self.parameterAsRasterLayer(
                parameters, self.INPUT, context),
            'band': P(parameters, self.BAND, context) or 1,
            'unit': S.DEG if unit_idx == 0 else S.PCT,
            'scheme': S.ALL_SCHEMES[
                self.parameterAsEnum(parameters, self.SCHEME, context)],
            'n_cls': n_cls,
            'custom': self.parameterAsString(
                parameters, self.CUSTOM, context),
            'sieve': P(parameters, self.SIEVE, context),
            'eight': self.parameterAsBool(parameters, self.EIGHT, context),
            'dissolve': self.parameterAsBool(
                parameters, self.DISSOLVE, context),
            'zf': self.parameterAsDouble(parameters, self.ZFACTOR, context),
            'ramp': self.parameterAsString(
                parameters, self.RAMP, context) or 'YlOrRd',
            'invert': self.parameterAsBool(
                parameters, self.INVERT, context),
            'smooth': vtype == 0,
            'sm_iter': P(parameters, self.SMOOTH_ITER, context),
            'sm_tol': self.parameterAsDouble(
                parameters, self.SMOOTH_TOL, context),
        }

    def _run(self, parameters, context, feedback, paths):
        prm = self._read_params(parameters, context)
        layer = prm['layer']
        if layer is None:
            raise QgsProcessingException(self.tr('MDE inválido.'))
        unit, scheme = prm['unit'], prm['scheme']

        src_path = layer.source().split('|')[0]
        try:
            src = gdal.Open(src_path)
        except RuntimeError as e:
            raise QgsProcessingException(
                self.tr('O GDAL não conseguiu abrir o MDE (%s): %s')
                % (src_path, e))

        crs = layer.crs()
        px = abs(src.GetGeoTransform()[1])
        zf = prm['zf']
        if zf <= 0:
            zf = 111120.0 if crs.isGeographic() else 1.0
        if crs.isGeographic():
            feedback.pushInfo(self.tr(
                'AVISO: MDE em coordenadas geográficas. Fator de escala = %s. '
                'Recomenda-se reprojetar para SRC métrico.') % zf)
            res_m = px * 111120.0
        else:
            res_m = px
        feedback.pushInfo(self.tr('Resolução aproximada: %.1f m') % res_m)
        self._resolution_advice(res_m, scheme, feedback)

        # 1) Declividade ----------------------------------------------------
        feedback.setProgressText(self.tr('1/5 Calculando declividade…'))
        try:
            gdal.DEMProcessing(
                paths['slope'], src, 'slope', format='GTiff',
                band=prm['band'], scale=zf,
                slopeFormat='degree' if unit == S.DEG else 'percent',
                computeEdges=True, creationOptions=GTIFF_OPTS,
                callback=self._gdal_cb(feedback, 0, 30))
        except RuntimeError as e:
            if feedback.isCanceled():
                return {}
            raise QgsProcessingException(
                self.tr('Falha no cálculo da declividade: %s') % e)
        src = None
        if feedback.isCanceled():
            return {}

        # 2) Limites das classes -------------------------------------------
        feedback.setProgressText(self.tr('2/5 Definindo classes…'))
        sds = gdal.Open(paths['slope'])
        sband = sds.GetRasterBand(1)
        nodata = sband.GetNoDataValue()
        breaks, labels = self._breaks(prm, sband, nodata, feedback)
        intervals = S.interval_labels(breaks, unit)
        n_classes = len(breaks) + 1
        sym = '°' if unit == S.DEG else '%'
        feedback.pushInfo(self.tr('Classificador: %s') % scheme['name'])
        for i in range(n_classes):
            feedback.pushInfo('  %d  %s  %s'
                              % (i + 1, intervals[i], labels[i]))

        # 3) Reclassificação em blocos --------------------------------------
        feedback.setProgressText(self.tr('3/5 Reclassificando…'))
        cds = gdal.GetDriverByName('GTiff').Create(
            paths['class'], sds.RasterXSize, sds.RasterYSize, 1,
            gdal.GDT_Byte, GTIFF_OPTS)
        cds.SetGeoTransform(sds.GetGeoTransform())
        cds.SetProjection(sds.GetProjection())
        cband = cds.GetRasterBand(1)
        cband.SetNoDataValue(0)
        if not self._reclassify(sds, sband, cband, breaks, nodata,
                                feedback):
            return {}
        sband = None
        sds = None

        # 4) Remoção de pixels isolados (sieve) -----------------------------
        conn = 8 if prm['eight'] else 4
        if prm['sieve'] >= 2:
            feedback.setProgressText(self.tr(
                '4/5 Removendo regiões < %d pixels (%d-conectividade)…')
                % (prm['sieve'], conn))
            try:
                gdal.SieveFilter(cband, cband.GetMaskBand(), cband,
                                 prm['sieve'], conn,
                                 callback=self._gdal_cb(feedback, 45, 60))
            except RuntimeError as e:
                if feedback.isCanceled():
                    return {}
                raise QgsProcessingException(
                    self.tr('Falha no sieve: %s') % e)
            cband.FlushCache()
        else:
            feedback.pushInfo(self.tr('Filtro de pixels isolados '
                                      'desativado.'))
        if feedback.isCanceled():
            return {}

        # 5) Vetorização -----------------------------------------------------
        feedback.setProgressText(self.tr('5/5 Vetorizando…'))
        srs = osr.SpatialReference()
        srs.ImportFromWkt(cds.GetProjection())
        ods = ogr.GetDriverByName('GPKG').CreateDataSource(paths['poly'])
        olyr = ods.CreateLayer('poligonos', srs=srs,
                               geom_type=ogr.wkbPolygon)
        olyr.CreateField(ogr.FieldDefn('classe', ogr.OFTInteger))
        opts = ['8CONNECTED=8'] if prm['eight'] else []
        try:
            gdal.Polygonize(cband, cband.GetMaskBand(), olyr, 0, opts,
                            callback=self._gdal_cb(feedback, 60, 70))
        except RuntimeError as e:
            if feedback.isCanceled():
                return {}
            raise QgsProcessingException(
                self.tr('Falha na vetorização: %s') % e)
        olyr = None
        ods = None
        cband = None
        cds = None
        if feedback.isCanceled():
            return {}

        polys = self._read_polygons(paths['poly'], n_classes, feedback)
        if polys is None:
            return {}
        feedback.setProgress(72)

        # Suavização topológica (uma única vez por fronteira compartilhada)
        if prm['smooth'] and polys:
            feedback.pushInfo(self.tr(
                'Suavização topológica: Chaikin %d iterações, '
                'simplificação %.2f px (%.2f m no SRC).')
                % (prm['sm_iter'], prm['sm_tol'], prm['sm_tol'] * px))
            before = self._class_areas(polys)
            polys = topo_smooth(polys, px, prm['sm_iter'], prm['sm_tol'],
                                feedback, 72, 92)
            if polys is None:
                return {}
            self._report_area_change(before, self._class_areas(polys),
                                     feedback)

        # Saída --------------------------------------------------------------
        dest_id = self._write_output(parameters, context, feedback, polys,
                                     crs, prm, labels, intervals, sym)
        if dest_id is None:
            return {}

        # Simbologia automática ao carregar (thread principal)
        if context.willLoadLayerOnCompletion(dest_id):
            classes = [(c, '%s (%s)' % (labels[c - 1], intervals[c - 1]))
                       for c in range(1, n_classes + 1)]
            name = 'Declividade (%s) – %s' % (sym, scheme['short'])
            pp = SlopeStyler(name, classes, prm['ramp'], prm['invert'])
            del _POSTPROCESSORS[:-20]  # limita o histórico de referências
            _POSTPROCESSORS.append(pp)
            context.layerToLoadOnCompletionDetails(
                dest_id).setPostProcessor(pp)

        return {self.OUTPUT: dest_id}

    # ---------------------------------------------------------- auxiliares
    @staticmethod
    def _gdal_cb(feedback, start, end):
        def cb(complete, message=None, data=None):
            feedback.setProgress(start + (end - start) * complete)
            return 0 if feedback.isCanceled() else 1
        return cb

    @staticmethod
    def _reclassify(sds, sband, cband, breaks, nodata, feedback):
        brk = np.asarray(breaks, dtype='float64')
        xs, ys = sds.RasterXSize, sds.RasterYSize
        rows = max(1, min(ys, 4 * 1024 * 1024 // max(1, xs)))
        for y0 in range(0, ys, rows):
            if feedback.isCanceled():
                return False
            h = min(rows, ys - y0)
            a = sband.ReadAsArray(0, y0, xs, h).astype('float64')
            out = (np.digitize(a, brk, right=False) + 1).astype('uint8')
            bad = ~np.isfinite(a)
            if nodata is not None:
                bad |= (a == nodata)
            out[bad] = 0
            cband.WriteArray(out, 0, y0)
            feedback.setProgress(30 + 15.0 * (y0 + h) / ys)
        cband.FlushCache()
        return True

    @staticmethod
    def _read_polygons(path, n_classes, feedback):
        vl = QgsVectorLayer(path + '|layername=poligonos', 'tmp', 'ogr')
        polys = []
        for feat in vl.getFeatures():
            if feedback.isCanceled():
                return None
            cls = int(feat['classe'])
            if 1 <= cls <= n_classes:
                g = QgsGeometry(feat.geometry())
                if not g.isGeosValid():  # anéis que se tocam (8-conect.)
                    g = g.makeValid()
                polys.append((cls, g))
        return polys

    def _write_output(self, parameters, context, feedback, polys, crs,
                      prm, labels, intervals, sym):
        fields = QgsFields()
        fields.append(_field('classe', 'int'))
        fields.append(_field('descricao', 'str', 120))
        fields.append(_field('intervalo', 'str', 40))
        fields.append(_field('unidade', 'str', 8))
        fields.append(_field('sistema', 'str', 60))
        fields.append(_field('area_ha', 'double', 20, 4))

        sink, dest_id = self.parameterAsSink(
            parameters, self.OUTPUT, context, fields, WKB_MPOLY, crs)
        if sink is None:
            raise QgsProcessingException(
                self.invalidSinkError(parameters, self.OUTPUT))

        da = QgsDistanceArea()
        da.setSourceCrs(crs, context.transformContext())
        da.setEllipsoid(context.ellipsoid() or crs.ellipsoidAcronym()
                        or 'EPSG:7019')
        system = prm['scheme']['short']

        def make(cls, geom):
            f = QgsFeature(fields)
            g = QgsGeometry(geom)
            g.convertToMultiType()
            f.setGeometry(g)
            area = da.convertAreaMeasurement(da.measureArea(g), AREA_M2)
            f.setAttributes([cls, labels[cls - 1], intervals[cls - 1], sym,
                             system, round(area / 1e4, 4)])
            return f

        feedback.setProgressText(self.tr('Gravando feições…'))
        groups = {}
        written = 0
        total = max(1, len(polys))
        for i, (cls, g) in enumerate(polys):
            if feedback.isCanceled():
                return None
            if prm['dissolve']:
                groups.setdefault(cls, []).append(g)
            else:
                sink.addFeature(make(cls, g), FAST_INSERT)
                written += 1
            if i % 500 == 0:
                feedback.setProgress(92 + 7.0 * i / total)
        for cls in sorted(groups):
            feedback.setProgressText(
                self.tr('Dissolvendo classe %d…') % cls)
            sink.addFeature(make(cls, QgsGeometry.unaryUnion(groups[cls])),
                            FAST_INSERT)
            written += 1
        feedback.setProgress(100)
        feedback.pushInfo(self.tr('%d feições gravadas.') % written)
        return dest_id

    @staticmethod
    def _class_areas(polys):
        d = {}
        for c, g in polys:
            d[c] = d.get(c, 0.0) + g.area()
        return d

    def _report_area_change(self, before, after, feedback):
        feedback.pushInfo(self.tr(
            'Variação de área por classe causada pela suavização (use as '
            'áreas do resultado baseado em pixels para estatísticas):'))
        for c in sorted(before):
            b, a = before[c], after.get(c, 0.0)
            pct = 100.0 * (a - b) / b if b else 0.0
            feedback.pushInfo('  classe %d: %+.2f %%' % (c, pct))

    @staticmethod
    def _sample(band, nodata, max_side=1000):
        """Lê o raster subamostrado (rápido mesmo para MDEs grandes)."""
        xs, ys = band.XSize, band.YSize
        f = max(1.0, max(xs, ys) / float(max_side))
        bx, by = max(1, int(xs / f)), max(1, int(ys / f))
        a = band.ReadAsArray(0, 0, xs, ys, buf_xsize=bx,
                             buf_ysize=by).astype('float64')
        a = a[np.isfinite(a)]
        if nodata is not None:
            a = a[a != nodata]
        return a

    def _breaks(self, prm, band, nodata, feedback):
        scheme, unit = prm['scheme'], prm['unit']
        key = scheme['key']
        if 'breaks' in scheme:
            breaks = S.convert_breaks(scheme['breaks'], scheme['unit'], unit)
            if scheme['unit'] != unit:
                feedback.pushInfo(self.tr(
                    'Limites convertidos de %s para %s (a classificação '
                    'original foi publicada em %s).') % (
                    scheme['unit'], unit,
                    'graus' if scheme['unit'] == S.DEG else 'percentual'))
            return breaks, list(scheme['labels'])

        if key == 'custom':
            try:
                breaks = S.parse_custom_breaks(prm['custom'] or '')
            except ValueError as e:
                raise QgsProcessingException(self.tr(
                    'Limites personalizados inválidos: %s') % e)
        else:
            vals = self._sample(band, nodata)
            if vals.size == 0:
                raise QgsProcessingException(
                    self.tr('Raster de declividade vazio.'))
            n_cls = prm['n_cls']
            if key == 'jenks':
                rng = np.random.default_rng(42)
                samp = vals if vals.size <= 3000 else rng.choice(
                    vals, 3000, replace=False)
                breaks = S.jenks_breaks(samp, n_cls)
            elif key == 'quantile':
                breaks = S.quantile_breaks(vals, n_cls)
            else:
                breaks = S.equal_breaks(vals, n_cls)
            breaks = sorted(set(round(b, 2) for b in breaks if b > 0))
            if not breaks:
                raise QgsProcessingException(self.tr(
                    'Não foi possível definir classes (declividade '
                    'homogênea?).'))
        labels = ['Classe %d' % (i + 1) for i in range(len(breaks) + 1)]
        return breaks, labels

    def _resolution_advice(self, res_m, scheme, feedback):
        k = scheme['key']
        if res_m >= 25 and k == 'fao2006':
            feedback.pushInfo(self.tr(
                'ATENÇÃO: as classes FAO abaixo de 2 %% exigem MDE de alta '
                'precisão vertical; com %.0f m de resolução elas tendem a '
                'refletir ruído do MDE.') % res_m)
        if res_m >= 25 and k == 'legal_br':
            feedback.pushInfo(self.tr(
                'ATENÇÃO: com %.0f m de resolução a declividade é '
                'subestimada; áreas > 45° (APP) e 25–45° tendem a ser '
                'sub-representadas. Para fins legais prefira MDE ≤ 5 m '
                '(LiDAR/aerofotogrametria).') % res_m)
        if res_m > 35:
            feedback.pushInfo(self.tr(
                'ATENÇÃO: MDE mais grosseiro que 30 m suaviza o relevo e '
                'reduz a frequência das classes mais íngremes.'))
