# -*- coding: utf-8 -*-
"""Suavização que preserva a topologia de uma partição poligonal.

Suavizar cada polígono isoladamente (ex.: 'native:smoothgeometry') gera
lacunas e sobreposições entre classes vizinhas, porque a fronteira comum é
suavizada duas vezes, de formas diferentes. Este módulo suaviza cada
fronteira compartilhada uma única vez:

1. extrai os limites de todos os polígonos e os une (nós nas junções,
   arestas duplicadas eliminadas);
2. funde as linhas em arcos entre nós (junções de 3+ classes ficam fixas);
3. simplifica (Douglas-Peucker) e suaviza (Chaikin) cada arco, mantendo os
   extremos;
4. renoda o conjunto (cruzamentos eventuais viram nós) e repoligoniza
   (GEOS Polygonizer) -> as faces formam uma partição sem lacunas/sobreposição;
5. atribui a classe de cada face pelo polígono original que contém seu
   ponto interior e reagrupa as faces por polígono original.
"""
from qgis.core import QgsFeature, QgsGeometry, QgsSpatialIndex


def _parts(geom):
    if geom is None or geom.isEmpty():
        return []
    if geom.isMultipart():
        return geom.asGeometryCollection()
    return [geom]


def _boundary(g):
    return QgsGeometry(g.constGet().boundary())


def topo_smooth(polys, pixel, iterations, tol_px, feedback, p0, p1):
    """polys: lista [(classe, QgsGeometry)]. Retorna lista no mesmo formato."""
    def prog(frac):
        feedback.setProgress(p0 + (p1 - p0) * frac)

    # 1) rede de limites, nodada e sem duplicatas
    feedback.setProgressText('Suavização: construindo a rede de limites…')
    lines = [_boundary(g) for _, g in polys]
    net = QgsGeometry.unaryUnion(lines)
    if feedback.isCanceled():
        return None
    prog(0.25)

    # 2) arcos entre nós
    arcs = _parts(net.mergeLines())
    prog(0.35)

    # 3) simplificação + Chaikin, arco a arco
    feedback.setProgressText('Suavização: suavizando %d arcos…' % len(arcs))
    tol = tol_px * pixel
    smoothed = []
    n = max(1, len(arcs))
    for i, arc in enumerate(arcs):
        if feedback.isCanceled():
            return None
        g = arc
        if tol > 0:
            s = arc.simplify(tol)
            # anéis muito pequenos podem degenerar: mantém o original
            if s is not None and not s.isEmpty() and s.length() > 0:
                pl = s.asPolyline()
                src = arc.asPolyline()
                closed = bool(src) and src[0] == src[-1]
                if not closed or len(pl) >= 4:
                    g = s
        if iterations > 0:
            sm = g.smooth(iterations, 0.25)
            if sm is not None and not sm.isEmpty():
                g = sm
        smoothed.append(g)
        if i % 2000 == 0:
            prog(0.35 + 0.25 * i / n)

    # 4) renodagem + poligonização
    feedback.setProgressText('Suavização: repoligonizando…')
    noded = QgsGeometry.unaryUnion(smoothed)
    if feedback.isCanceled():
        return None
    faces = _parts(QgsGeometry.polygonize([noded]))
    prog(0.75)

    # 5) classe de cada face pelo polígono original que contém seu interior
    feedback.setProgressText('Suavização: atribuindo classes…')
    index = QgsSpatialIndex()
    for fid, (_, g) in enumerate(polys):
        f = QgsFeature(fid)
        f.setGeometry(g)
        index.addFeature(f)
    engines = {}

    def engine(fid):
        e = engines.get(fid)
        if e is None:
            e = QgsGeometry.createGeometryEngine(polys[fid][1].constGet())
            e.prepareGeometry()
            engines[fid] = e
        return e

    by_orig = {}
    nf = max(1, len(faces))
    for i, face in enumerate(faces):
        if feedback.isCanceled():
            return None
        pt = face.pointOnSurface()
        if pt is None or pt.isEmpty():
            continue
        owner = None
        for fid in index.intersects(pt.boundingBox()):
            if engine(fid).intersects(pt.constGet()):
                owner = fid
                break
        if owner is None:  # face fora dos dados (NoData) -> descartada
            continue
        by_orig.setdefault(owner, []).append(face)
        if i % 2000 == 0:
            prog(0.75 + 0.2 * i / nf)

    out = []
    for fid, fs in by_orig.items():
        g = fs[0] if len(fs) == 1 else QgsGeometry.unaryUnion(fs)
        if not g.isGeosValid():
            g = g.makeValid()
        out.append((polys[fid][0], g))
    prog(1.0)
    return out
