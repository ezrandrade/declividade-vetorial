# Manual de utilização: Declividade Vetorial (QGIS 3.40+ / 4.x)

Versão do plugin: 1.2.0

## Sumário
1. [Apresentação](#1-apresentação)
2. [Requisitos](#2-requisitos)
3. [Instalação](#3-instalação)
4. [Interface](#4-interface)
5. [Passo a passo](#5-passo-a-passo)
6. [Parâmetros](#6-parâmetros)
7. [Classificadores](#7-classificadores)
8. [Tipo de resultado: suavizado ou baseado em pixels](#8-tipo-de-resultado-suavizado-ou-baseado-em-pixels)
9. [Resultado: campos, formatos e simbologia](#9-resultado-campos-formatos-e-simbologia)
10. [Escolha do MDE e da resolução](#10-escolha-do-mde-e-da-resolução)
11. [Uso em lote, no Modelador e via Python](#11-uso-em-lote-no-modelador-e-via-python)
12. [Solução de problemas](#12-solução-de-problemas)
13. [Referências](#13-referências)

---

## 1. Apresentação
O **Declividade Vetorial** gera um mapa vetorial de classes de declividade a partir de um Modelo
Digital de Elevação (MDE). Tudo é feito em uma única execução:

```
MDE → declividade (° ou %) → reclassificação → remoção de pixels isolados
    → vetorização → [suavização topológica] → camada simbolizada (YlOrRd)
```

O plugin é um algoritmo da caixa de ferramentas de Processamento do QGIS. Por isso ele já vem com
barra de progresso, botão de cancelar, escolha do formato de saída, processamento em lote e uso no
Modelador Gráfico.

## 2. Requisitos
* QGIS **3.40 ou superior** (testado também no QGIS **4.2.3**).
* Nenhuma biblioteca externa. O plugin usa apenas GDAL, NumPy e GEOS, que já vêm com o QGIS.
* MDE em formato raster lido pelo GDAL (GeoTIFF, IMG, VRT etc.), **de preferência em SRC métrico**
  (UTM / SIRGAS 2000).

## 3. Instalação
**Pelo repositório oficial (recomendado):**
1. Abra *Complementos ▸ Gerenciar e instalar complementos…*
2. Na aba *Todos*, procure **Declividade Vetorial** e clique em *Instalar*.

**Por arquivo ZIP:**
1. Baixe o `declividade_vetorial-<versão>.zip` na página
   [Releases](https://github.com/ezrandrade/declividade-vetorial/releases).
2. Em *Complementos ▸ Gerenciar e instalar ▸ Instalar a partir do ZIP*, escolha o arquivo e clique
   em *Instalar complemento*.

Depois de instalado, o plugin pode ser aberto de três formas:
* pelo menu **Raster ▸ Declividade Vetorial**;
* pelo ícone na barra de ferramentas;
* pela **Caixa de Ferramentas de Processamento**, em *Declividade Vetorial ▸ Geomorfometria*.

## 4. Interface

![Diálogo do plugin](img/dialogo.png)

A janela tem duas partes:
* **Parâmetros principais:** o que se usa sempre.
* **Parâmetros avançados**, numa seção recolhida: só é preciso abrir em casos específicos, como os
  classificadores estatísticos, o classificador personalizado, MDE multibanda ou ajustes finos.

O painel da direita resume a ajuda. O botão *Ajuda* abre este manual.

## 5. Passo a passo
1. Carregue o MDE no projeto, ou escolha o arquivo com o botão `…`.
2. Escolha a **unidade**: *Graus* ou *Percentual*.
3. Escolha o **classificador**. O padrão é Embrapa (1979); veja a [seção 7](#7-classificadores).
4. Escolha o **tipo de resultado**:
   * *Suavizado*, para mapas;
   * *Baseado em pixels*, para estatísticas de área.
5. Ajuste **Remover regiões menores que N pixels**, se precisar (veja a [seção 6](#6-parâmetros)).
6. Em **Classes de declividade**, escolha onde gravar:
   * deixe *[Criar camada temporária]* para só visualizar;
   * ou clique em `…` ▸ *Salvar em arquivo…* e escolha o formato. GeoPackage é o padrão; também
     há Shapefile, GeoJSON, FlatGeobuf e outros.
7. Clique em **Executar**. Acompanhe a barra de progresso e a aba *Log*.

Ao terminar, a camada é carregada automaticamente com a simbologia YlOrRd, do claro ao escuro. O
contorno de cada polígono tem a mesma cor do preenchimento.

## 6. Parâmetros

### Principais
| Parâmetro | Padrão | Descrição |
|---|---|---|
| Modelo Digital de Elevação | – | Raster de elevação de entrada |
| Unidade da declividade | Percentual | Graus (°) ou percentual (%). Os limites de cada sistema são convertidos automaticamente por `% = 100 · tan(°)` |
| Classificador | Embrapa (1979) | Sistema de classes ([seção 7](#7-classificadores)) |
| Tipo de resultado vetorial | Suavizado | *Suavizado* ou *Baseado em pixels* ([seção 8](#8-tipo-de-resultado-suavizado-ou-baseado-em-pixels)) |
| Remover regiões menores que N pixels | 4 | Regiões menores que N pixels são incorporadas à classe vizinha dominante **antes** da vetorização (GDAL Sieve). Use **2** para remover só pixels isolados e **0** para desativar |
| Usar vizinhança de 8 pixels | Sim | Pixels que se tocam só pela diagonal contam como conectados |
| Dissolver polígonos por classe | Não | Gera uma única feição multiparte por classe |

**Como escolher N (área mínima mapeável):** N = área mínima desejada ÷ área do pixel.
Exemplos com MDE de 30 m (900 m² por pixel):
* 4 pixels ≈ 0,36 ha;
* 11 pixels ≈ 1 ha;
* 28 pixels ≈ 2,5 ha.

### Avançados
| Parâmetro | Padrão | Quando usar |
|---|---|---|
| Número de classes | vazio = 5 | Só para Jenks, Quantis e Intervalos iguais |
| Limites | vazio | Só para o classificador *Personalizado*. Valores na unidade escolhida, separados por `;` ou espaço (ex.: `3; 8; 20; 45; 75`). O plugin avisa antes de executar se o campo estiver vazio |
| Banda de elevação | 1 | Só para MDE com mais de uma banda |
| Iterações de Chaikin | 3 | Só no resultado suavizado. Mais iterações deixam as curvas mais arredondadas |
| Tolerância de simplificação | 0,75 px | Só no resultado suavizado. Remove o degrau dos pixels antes de suavizar. Com 0, não simplifica |
| Fator de escala | 0 (automático) | Parâmetro `-s` do `gdaldem`: número de unidades verticais por unidade horizontal. Com 0, usa 1 para SRC métrico e 111 120 para MDE em graus. Exemplos: elevação em cm e SRC em m → 100; elevação em pés e SRC em m → 3,2808 |
| Rampa de cores | YlOrRd | Nome de qualquer rampa do estilo do QGIS (ex.: `Reds`, `Viridis`) |
| Inverter rampa | Não | Inverte a ordem das cores |

## 7. Classificadores
Os limites são **internos**. O limite inferior entra na classe e o superior não (`a ≤ d < b`).

### 7.1 Sistemas consagrados
| Sistema | Unidade original | Classes |
|---|---|---|
| **Embrapa (1979)** | % | Plano < 3 · Suave ondulado 3–8 · Ondulado 8–20 · Forte ondulado 20–45 · Montanhoso 45–75 · Escarpado ≥ 75 |
| **Crepani et al. (2001)** | ° | Muito baixa < 2 (V = 1,0) · Baixa 2–6 (1,5) · Média 6–20 (2,0) · Alta 20–50 (2,5) · Muito alta ≥ 50 (3,0) |
| **Ross (1994)** | % | Muito fraca < 6 · Fraca 6–12 · Média 12–20 · Forte 20–30 · Muito forte ≥ 30 |
| **Legislação brasileira** | %/° | < 30 % · 30 % a 25° (parcelamento urbano restrito, Lei 6.766/79, art. 3º) · 25°–45° (uso restrito, Lei 12.651/12, art. 11) · > 45° (APP, Lei 12.651/12, art. 4º, V) |
| **FAO (2006)** | % | Flat < 0,2 · Level 0,2–0,5 · Nearly level 0,5–1 · Very gently sloping 1–2 · Gently sloping 2–5 · Sloping 5–10 · Strongly sloping 10–15 · Moderately steep 15–30 · Steep 30–60 · Very steep ≥ 60 |

> **Nota de rigor:** confira os limites de Crepani et al. (2001) e Ross (1994) na publicação
> original antes de citá-los em trabalhos acadêmicos. Este manual não substitui a fonte primária.

### 7.2 Métodos estatísticos
| Método | Descrição | Observação |
|---|---|---|
| Quebras naturais (Jenks) | Minimiza a variância dentro das classes (algoritmo de Fisher-Jenks, aplicado a uma amostra de até 3 000 pixels) | Os limites variam de área para área. Não servem para comparar regiões |
| Quantis | Cada classe recebe aproximadamente o mesmo número de pixels | Pode separar valores quase iguais em classes diferentes |
| Intervalos iguais | Divide a faixa entre o mínimo e o máximo em partes iguais | É sensível a valores extremos |
| Personalizado | Limites informados por você | Use para normas locais ou para replicar outro estudo |

Classes estatísticas não têm significado físico próprio. Para mapas temáticos comparáveis, prefira
um sistema consagrado.

## 8. Tipo de resultado: suavizado ou baseado em pixels
| Baseado em pixels | Suavizado |
|---|---|
| ![pixels](img/pixels.png) | ![suavizado](img/suavizado.png) |

**Baseado em pixels:** as bordas seguem exatamente o raster classificado, em degraus. É a versão
fiel ao dado. **Use-a para tabelas de área e estatísticas.**

**Suavizado:** cada fronteira entre duas classes é simplificada e suavizada **uma única vez** e
depois os polígonos são reconstruídos. Por isso **não há lacunas nem sobreposições** entre classes.
Já a ferramenta comum do QGIS, *Suavizar*, trata cada polígono separadamente e cria esses erros.

> **Atenção:** a suavização é uma generalização cartográfica e **altera as áreas**. Classes pequenas
> e fragmentadas encolhem e a classe dominante cresce (no teste, de −15 % a +2 % por classe).
> A aba *Log* mostra a variação por classe em cada execução. Use o resultado suavizado para o
> **mapa** e o resultado baseado em pixels para os **números**.

Limitações da suavização:
* fragmentos de poucos pixels podem ser absorvidos pela classe vizinha;
* pontos onde três ou mais classes se encontram ficam fixos;
* em MDEs muito grandes (centenas de milhares de polígonos), a etapa pode demorar e usar bastante
  memória. Nesse caso, aumente *N pixels* ou recorte o MDE.

## 9. Resultado: campos, formatos e simbologia
| Campo | Tipo | Conteúdo |
|---|---|---|
| `classe` | inteiro | Código da classe (1 = mais plana) |
| `descricao` | texto | Nome da classe no sistema escolhido |
| `intervalo` | texto | Intervalo na unidade de saída (ex.: `8 – 20 %`) |
| `unidade` | texto | `°` ou `%` |
| `sistema` | texto | Classificador usado |
| `area_ha` | real | Área elipsoidal em hectares |

* **Formatos:** camada temporária, GeoPackage (padrão), Shapefile, GeoJSON, FlatGeobuf, ou tabela
  em banco (PostGIS, SpatiaLite).
* **Simbologia:** categorizada pelo campo `classe`, com a rampa escolhida (YlOrRd por padrão, do
  claro ao escuro) e contorno da mesma cor do preenchimento. A legenda mostra o nome da classe e o
  intervalo. Para salvar o estilo junto com um GeoPackage, use *Propriedades ▸ Estilo ▸ Salvar
  estilo ▸ No banco de dados*.

## 10. Escolha do MDE e da resolução
* **Nenhum dos sistemas foi definido para uma resolução específica.** O que muda com a resolução é a
  **própria declividade**: pixels maiores suavizam o relevo e **subestimam** os declives
  (Zhang & Montgomery, 1994).
* **MDE de 30 m a 90 m** (SRTM, Copernicus GLO-30, ANADEM): adequados para Embrapa, Crepani e Ross
  em escalas regionais. As classes FAO abaixo de 2 % ficam dentro do erro vertical desses MDEs, e o
  plugin avisa.
* **APP de declividade (> 45°) e outros usos legais:** use MDE de **5 m ou mais fino** (LiDAR ou
  aerofotogrametria). Com 30 m essas áreas ficam sub-representadas, e o plugin avisa.
* **MDE em graus (EPSG:4326 / 4674):** funciona com fator de escala automático, mas o mais correto é
  **reprojetar para UTM** antes (*Raster ▸ Projeções ▸ Reprojetar*).
* Recomenda-se preencher depressões ou remover ruídos do MDE antes, se o produto tiver artefatos.

## 11. Uso em lote, no Modelador e via Python
* **Lote:** no diálogo, clique em *Executar como processo em lote…* para processar vários MDEs.
* **Modelador:** o algoritmo aparece em *Declividade Vetorial ▸ Geomorfometria*.
* **Python (console do QGIS):**

```python
import processing

resultado = processing.run('declividade:declividade_vetorial', {
    'INPUT': '/dados/mde_utm.tif',
    'UNIDADE': 1,            # 0 = graus, 1 = percentual
    'CLASSIFICADOR': 0,      # 0 Embrapa, 1 Crepani, 2 Ross, 3 Legislação, 4 FAO,
                             # 5 Jenks, 6 Quantis, 7 Intervalos iguais, 8 Personalizado
    'TIPO_VETOR': 0,         # 0 = suavizado, 1 = baseado em pixels
    'PIXELS_MINIMOS': 11,
    'OITO_VIZINHOS': True,
    'DISSOLVER': False,
    'OUTPUT': '/dados/declividade.gpkg',
})
print(resultado['OUTPUT'])
```

## 12. Solução de problemas
| Sintoma | Causa provável | Solução |
|---|---|---|
| Quase tudo cai na classe mais íngreme | MDE em graus com fator de escala 1, ou elevação em cm | Deixe o fator de escala em 0 (automático) ou reprojete o MDE. Para elevação em cm, use 100 |
| Quase tudo cai na classe mais plana | SRC horizontal em pés com elevação em metros | Use 0,3048 ou reprojete para um SRC em metros |
| "Classificador Personalizado: informe os limites" | Campo *Limites* vazio | Preencha em *Parâmetros avançados ▸ Limites* |
| Mapa com muitos fragmentos | N pixels baixo demais | Aumente N (ex.: 11 ou 28 com MDE de 30 m) |
| Execução lenta no modo suavizado | MDE muito grande ou fragmentado | Aumente N, recorte o MDE ou use o modo baseado em pixels |
| "O GDAL não conseguiu abrir o MDE" | Camada que não é arquivo (WMS, WCS etc.) | Exporte para GeoTIFF (*Exportar ▸ Salvar como…*) |

Relate erros em [Issues](https://github.com/ezrandrade/declividade-vetorial/issues). Anexe:
* a versão do QGIS;
* o conteúdo da aba *Log*;
* se possível, um recorte do MDE.

## 13. Referências
* BRASIL. Lei nº 6.766, de 19 de dezembro de 1979. Dispõe sobre o parcelamento do solo urbano.
* BRASIL. Lei nº 12.651, de 25 de maio de 2012. Dispõe sobre a proteção da vegetação nativa.
* CREPANI, E. et al. *Sensoriamento remoto e geoprocessamento aplicados ao zoneamento
  ecológico-econômico e ao ordenamento territorial*. São José dos Campos: INPE, 2001
  (INPE-8454-RPQ/722).
* EMBRAPA. Serviço Nacional de Levantamento e Conservação de Solos. *Súmula da 10ª Reunião Técnica
  de Levantamento de Solos*. Rio de Janeiro, 1979.
* FAO. *Guidelines for soil description*. 4. ed. Rome: FAO, 2006.
* HORN, B. K. P. Hill shading and the reflectance map. *Proceedings of the IEEE*, v. 69, n. 1,
  p. 14–47, 1981.
* JENKS, G. F. The data model concept in statistical mapping. *International Yearbook of
  Cartography*, v. 7, p. 186–190, 1967.
* ROSS, J. L. S. Análise empírica da fragilidade dos ambientes naturais e antropizados.
  *Revista do Departamento de Geografia*, n. 8, p. 63–74, 1994.
* ZHANG, W.; MONTGOMERY, D. R. Digital elevation model grid size, landscape representation, and
  hydrologic simulations. *Water Resources Research*, v. 30, n. 4, p. 1019–1028, 1994.
