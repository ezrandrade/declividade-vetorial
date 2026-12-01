# Declividade Vetorial: plugin para QGIS

O plugin gera um mapa **vetorial** de classes de declividade a partir de um Modelo Digital de
Elevação (MDE). É compatível com QGIS **3.40+** (Qt5) e **4.x** (Qt6).

![Diálogo](docs/img/dialogo.png)

## Recursos
* Declividade em **graus ou percentual**, calculada com GDAL pelo método de Horn.
* Classificadores:
  * **Embrapa (1979)**, **Crepani et al. (2001)**, **Ross (1994)**, **FAO (2006)** e
    **legislação brasileira** (Lei 6.766/79 e Lei 12.651/12);
  * **Jenks**, **quantis**, **intervalos iguais** ou **limites personalizados**.
* Remoção de **pixels isolados** antes da vetorização (GDAL Sieve).
* Resultado **suavizado com topologia preservada** (sem lacunas nem sobreposições) ou **baseado em
  pixels**.
* Saída em GeoPackage (padrão), qualquer formato OGR ou camada temporária, com **simbologia YlOrRd**
  automática.
* Funciona como algoritmo de Processamento: barra de progresso, modo em lote, Modelador e PyQGIS.
* Sem dependências externas.

## Documentação
📘 **[Manual de utilização](docs/MANUAL.md)**

## Instalação
* **Repositório oficial do QGIS:** *Complementos ▸ Gerenciar e instalar* ▸ procurar
  "Declividade Vetorial".
* **ZIP:** baixe a versão em [Releases](https://github.com/ezrandrade/declividade-vetorial/releases) e
  instale em *Complementos ▸ Instalar a partir do ZIP*.

## Desenvolvimento
```bash
./scripts/package.sh
```
O comando acima gera `dist/declividade_vetorial-<versão>.zip` sem `__pycache__`, sem `.pyc` e sem
arquivos ocultos.

O GitHub Actions executa os mesmos verificadores do plugins.qgis.org em cada push: Flake8, Bandit e
detect-secrets. Ao publicar uma Release no GitHub, ele anexa o ZIP automaticamente.

## Licença
[GNU GPL v3 ou posterior](LICENSE).
