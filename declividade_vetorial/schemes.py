# -*- coding: utf-8 -*-
"""Sistemas de classificação de declividade e métodos estatísticos de quebra.

Cada sistema fixo é definido na unidade em que foi publicado ('pct' ou 'deg');
os limites são convertidos para a unidade de saída escolhida pelo usuário
(graus <-> percentual) por trigonometria: pct = 100 * tan(graus).

Convenção de intervalo: limite inferior incluso, superior excluso
(ex.: Embrapa "3-8 %" => 3 <= d < 8).
"""
import math

import numpy as np

PCT = 'pct'
DEG = 'deg'

# ---------------------------------------------------------------------------
# Sistemas fixos
# ---------------------------------------------------------------------------
FIXED_SCHEMES = [
    {
        'key': 'embrapa1979',
        'name': 'Embrapa (1979) – classes de relevo',
        'short': 'Embrapa (1979)',
        'unit': PCT,
        'breaks': [3, 8, 20, 45, 75],
        'labels': ['Plano', 'Suave ondulado', 'Ondulado', 'Forte ondulado',
                   'Montanhoso', 'Escarpado'],
        'ref': 'EMBRAPA. Serviço Nacional de Levantamento e Conservação de '
               'Solos. Súmula da 10ª Reunião Técnica de Levantamento de '
               'Solos. Rio de Janeiro, 1979. 83 p.',
    },
    {
        'key': 'crepani2001',
        'name': 'Crepani et al. (2001) – vulnerabilidade (ZEE)',
        'short': 'Crepani et al. (2001)',
        'unit': DEG,
        'breaks': [2, 6, 20, 50],
        'labels': ['Muito baixa (V=1,0)', 'Baixa (V=1,5)', 'Média (V=2,0)',
                   'Alta (V=2,5)', 'Muito alta (V=3,0)'],
        'ref': 'CREPANI, E. et al. Sensoriamento remoto e geoprocessamento '
               'aplicados ao zoneamento ecológico-econômico e ao ordenamento '
               'territorial. São José dos Campos: INPE, 2001 '
               '(INPE-8454-RPQ/722).',
    },
    {
        'key': 'ross1994',
        'name': 'Ross (1994) – fragilidade ambiental',
        'short': 'Ross (1994)',
        'unit': PCT,
        'breaks': [6, 12, 20, 30],
        'labels': ['Muito fraca', 'Fraca', 'Média', 'Forte', 'Muito forte'],
        'ref': 'ROSS, J. L. S. Análise empírica da fragilidade dos ambientes '
               'naturais e antropizados. Revista do Departamento de '
               'Geografia, n. 8, p. 63-74, 1994.',
    },
    {
        'key': 'legal_br',
        'name': 'Legislação brasileira (Lei 6.766/1979 e Lei 12.651/2012)',
        'short': 'Legislação BR',
        'unit': PCT,
        # 30 % (Lei 6.766, art. 3º, p.ú., III);
        # 25° e 45° (Lei 12.651, arts. 11 e 4º, V)
        'breaks': [30.0, 100.0 * math.tan(math.radians(25.0)), 100.0],
        'labels': ['Sem restrição legal por declividade',
                   'Parcelamento urbano restrito (Lei 6.766/79, ≥ 30 %)',
                   'Uso restrito (Lei 12.651/12, art. 11, 25°–45°)',
                   'APP de encosta (Lei 12.651/12, art. 4º, V, > 45°)'],
        'ref': 'BRASIL. Lei nº 6.766/1979; Lei nº 12.651/2012.',
    },
    {
        'key': 'fao2006',
        'name': 'FAO (2006) – Guidelines for Soil Description',
        'short': 'FAO (2006)',
        'unit': PCT,
        'breaks': [0.2, 0.5, 1, 2, 5, 10, 15, 30, 60],
        'labels': ['Flat', 'Level', 'Nearly level', 'Very gently sloping',
                   'Gently sloping', 'Sloping', 'Strongly sloping',
                   'Moderately steep', 'Steep', 'Very steep'],
        'ref': 'FAO. Guidelines for soil description. 4th ed. Rome: FAO, '
               '2006. 97 p.',
    },
]

DATA_SCHEMES = [
    {'key': 'jenks', 'name': 'Quebras naturais (Jenks) – n classes',
     'short': 'Jenks'},
    {'key': 'quantile', 'name': 'Quantis (contagem igual) – n classes',
     'short': 'Quantis'},
    {'key': 'equal', 'name': 'Intervalos iguais – n classes',
     'short': 'Intervalos iguais'},
    {'key': 'custom',
     'name': 'Personalizado – limites informados pelo usuário',
     'short': 'Personalizado'},
]

ALL_SCHEMES = FIXED_SCHEMES + DATA_SCHEMES


def scheme_names():
    return [s['name'] for s in ALL_SCHEMES]


# ---------------------------------------------------------------------------
# Conversões
# ---------------------------------------------------------------------------
def pct_to_deg(p):
    return math.degrees(math.atan(p / 100.0))


def deg_to_pct(d):
    return 100.0 * math.tan(math.radians(d))


def convert_breaks(breaks, from_unit, to_unit):
    if from_unit == to_unit:
        return [float(b) for b in breaks]
    if from_unit == PCT and to_unit == DEG:
        return [pct_to_deg(b) for b in breaks]
    return [deg_to_pct(b) for b in breaks]


def fmt(v):
    """Número com vírgula decimal e no máximo 2 casas."""
    s = ('%.2f' % v).rstrip('0').rstrip('.')
    return s.replace('.', ',')


def interval_labels(breaks, unit):
    sym = '°' if unit == DEG else ' %'
    out = []
    edges = [0.0] + list(breaks)
    for i in range(len(breaks) + 1):
        if i == 0:
            out.append('< %s%s' % (fmt(breaks[0]), sym))
        elif i == len(breaks):
            out.append('≥ %s%s' % (fmt(breaks[-1]), sym))
        else:
            out.append('%s – %s%s' % (fmt(edges[i]), fmt(edges[i + 1]), sym))
    return out


def parse_custom_breaks(text):
    vals = []
    for tok in text.replace(';', ' ').split():
        vals.append(float(tok.replace(',', '.')))
    vals = sorted(set(vals))
    if not vals:
        raise ValueError('Nenhum limite informado.')
    return vals


# ---------------------------------------------------------------------------
# Quebras baseadas nos dados
# ---------------------------------------------------------------------------
def jenks_breaks(values, n_classes):
    """Fisher-Jenks ótimo (programação dinâmica vetorizada).

    Retorna n_classes-1 limites internos. Use sobre uma amostra (~ 2-3 mil
    valores): o custo é O(k·n²).
    """
    x = np.sort(np.asarray(values, dtype='float64'))
    n = x.size
    k = int(n_classes)
    if n <= k:
        return sorted(set(x.tolist()))[1:]
    s1 = np.concatenate([[0.0], np.cumsum(x)])
    s2 = np.concatenate([[0.0], np.cumsum(x * x)])

    def ssd(i, j):  # soma dos desvios² de x[i:j] (i vetor, j escalar)
        cnt = j - i
        tot = s1[j] - s1[i]
        return (s2[j] - s2[i]) - tot * tot / cnt

    inf = np.inf
    cost = np.full((k + 1, n + 1), inf)
    back = np.zeros((k + 1, n + 1), dtype=np.int64)
    js = np.arange(1, n + 1)
    cost[1, 1:] = s2[1:] - s1[1:] * s1[1:] / js
    for c in range(2, k + 1):
        for j in range(c, n + 1):
            i = np.arange(c - 1, j)
            tot = cost[c - 1, i] + ssd(i, j)
            m = int(np.argmin(tot))
            cost[c, j] = tot[m]
            back[c, j] = i[m]
    # reconstrução
    cuts = []
    j = n
    for c in range(k, 1, -1):
        i = back[c, j]
        cuts.append(x[i])  # primeiro valor da classe c => limite inferior
        j = i
    return sorted(cuts)


def quantile_breaks(values, n_classes):
    q = np.linspace(0, 1, int(n_classes) + 1)[1:-1]
    return sorted(set(np.quantile(values, q).tolist()))


def equal_breaks(values, n_classes):
    lo, hi = float(np.min(values)), float(np.max(values))
    step = (hi - lo) / int(n_classes)
    return [lo + step * i for i in range(1, int(n_classes))]
