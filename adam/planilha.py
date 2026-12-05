"""Leitura e padronização da planilha de entrada.

Regras de entrada, aprendidas com os casos hostis de 05/12/2026:

1. Linha em branco, rodapé de exportação e rodapé com rótulo (TOTAL, SUBTOTAL,
   SOMA) são descartados com motivo, nunca derrubam o processamento.
2. Valor em branco não vira 0,00 em silêncio: a linha é descartada e o motivo
   aparece na tela.
3. Valor ilegível (texto que não é número) é descartado com o texto original no
   motivo, para o usuário conferir na planilha.
4. Parênteses contábeis são sinal negativo: "(1.500,00)" é crédito.
5. Data em número de série do Excel é convertida; sem isso, a data virava 1970.
6. `id` vazio é descartado: sem devedor não há payload.

O sinal continua na convenção do app: negativo é crédito ('C'), positivo ou zero
é débito ('D'); o valor enviado é sempre positivo.
"""
from __future__ import annotations

import pandas as pd

from nucleo.texto import para_numero

# Rótulos aceitos, na ordem de preferência
COLUNAS_ID = ("idDevedor", "idIndividuo", "idTCE", "idGenerico", "id")
COLUNAS_VALOR = ("Valor do Registro", "valorOriginal", "Valor (R$)", "valorRegistro",
                 "Valor", "valor", "VALOR", "Saldo", "saldo")

COLUNAS_SAIDA = ("id", "dataFato", "indicativoDebitoCredito", "valorOriginal")

ROTULOS_DE_TOTAL = {"total", "subtotal", "soma", "geral", "total geral"}

# série do Excel: 01/01/1900 é o zero; 20.000 a 80.000 cobre 1954 a 2119
SERIE_MINIMA, SERIE_MAXIMA = 20000, 80000


def ler_excel(arquivo) -> pd.DataFrame:
    """Lê a planilha enviada pelo usuário."""
    return pd.read_excel(arquivo)


def _primeira_coluna(df: pd.DataFrame, candidatas) -> str:
    for coluna in candidatas:
        if coluna in df.columns:
            return coluna
    raise ValueError("Nenhuma das colunas esperadas foi encontrada: %s. "
                     "Colunas do arquivo: %s" % (list(candidatas), list(df.columns)))


def _vazio(valor) -> bool:
    if valor is None:
        return True
    if isinstance(valor, float) and valor != valor:      # NaN
        return True
    texto = str(valor).strip()
    return texto == "" or texto.lower() in {"nan", "none", "nat"}


def _parece_serie_excel(serie: pd.Series) -> bool:
    """A coluna inteira é numérica e cai na faixa plausível de série do Excel."""
    try:
        numeros = pd.to_numeric(serie, errors="coerce")
    except (TypeError, ValueError):
        return False
    if numeros.isna().any():
        return False
    return bool(numeros.between(SERIE_MINIMA, SERIE_MAXIMA).all())


def _converter_datas(serie: pd.Series) -> pd.Series:
    """Converte datas aceitando formato brasileiro, ISO e série do Excel.

    Devolve NaT para o que não for data — quem chama decide descartar ou reclamar.
    """
    if _parece_serie_excel(serie):
        return pd.to_datetime(pd.to_numeric(serie), unit="D", origin="1899-12-30")

    convertida = pd.to_datetime(serie, dayfirst=True, errors="coerce")
    if convertida.isna().any():
        alternativa = pd.to_datetime(serie, dayfirst=False, errors="coerce")
        if alternativa.notna().sum() > convertida.notna().sum():
            convertida = alternativa
    return convertida


def _rotulo_de_total(valor_id) -> bool:
    return str(valor_id).strip().lower().rstrip(":") in ROTULOS_DE_TOTAL


def _todas_vazias(tabela: pd.DataFrame) -> pd.Series:
    """Máscara das linhas em que todas as colunas pedidas estão vazias."""
    try:
        return tabela.map(_vazio).all(axis=1)
    except AttributeError:                                # pandas < 2.1
        return tabela.applymap(_vazio).all(axis=1)


def preprocessar_com_relatorio(df: pd.DataFrame):
    """Padroniza e devolve `(tabela, relatorio)`.

    O relatório traz quantas linhas entraram, quantas saíram e por quê, além da
    data mínima aceita para atualização (maior `dataFato` da planilha).
    """
    dados = df.copy()
    relatorio = {"linhas_original": len(dados), "descartadas": [], "coluna_id": None,
                 "coluna_valor": None, "data_minima": None, "ids_repetidos": 0}

    coluna_id = _primeira_coluna(dados, COLUNAS_ID)
    coluna_valor = _primeira_coluna(dados, COLUNAS_VALOR)
    relatorio["coluna_id"], relatorio["coluna_valor"] = coluna_id, coluna_valor

    if "dataFato" not in dados.columns:
        raise ValueError("Coluna 'dataFato' não encontrada. Colunas do arquivo: %s"
                         % list(dados.columns))

    # descarta linhas totalmente vazias antes de qualquer conversão
    vazias = _todas_vazias(dados[["dataFato", coluna_valor]])
    for indice in dados.index[vazias]:
        relatorio["descartadas"].append((int(indice) + 2, "linha em branco"))
    dados = dados[~vazias]

    if dados.empty:
        return pd.DataFrame(columns=list(COLUNAS_SAIDA)), relatorio

    datas = _converter_datas(dados["dataFato"])
    valores_brutos = dados[coluna_valor]
    ids = dados[coluna_id]

    linhas = []
    for indice in dados.index:
        numero_linha = int(indice) + 2          # cabeçalho + índice começando em 1
        rotulo_id = str(ids.loc[indice]).strip()

        if _vazio(ids.loc[indice]):
            relatorio["descartadas"].append((numero_linha, "id em branco"))
            continue
        if _rotulo_de_total(ids.loc[indice]):
            relatorio["descartadas"].append((numero_linha, "rodapé de total (%s)" % rotulo_id))
            continue
        if pd.isna(datas.loc[indice]):
            relatorio["descartadas"].append(
                (numero_linha, "data não reconhecida (%r)" % (dados.loc[indice, "dataFato"],)))
            continue

        bruto = valores_brutos.loc[indice]
        if _vazio(bruto):
            relatorio["descartadas"].append((numero_linha, "valor em branco"))
            continue
        valor = para_numero(bruto, nulo=None)
        if valor is None:
            relatorio["descartadas"].append((numero_linha, "valor ilegível (%r)" % (bruto,)))
            continue

        linhas.append((rotulo_id, datas.loc[indice], valor))

    if not linhas:
        return pd.DataFrame(columns=list(COLUNAS_SAIDA)), relatorio

    tabela = pd.DataFrame(linhas, columns=["id", "dataFato", "valor"])
    tabela["indicativoDebitoCredito"] = tabela["valor"].apply(lambda v: "C" if v < 0 else "D")
    tabela["valorOriginal"] = tabela["valor"].abs()
    tabela = tabela.drop(columns=["valor"])

    relatorio["data_minima"] = tabela["dataFato"].max()
    relatorio["ids_repetidos"] = int(tabela["id"].duplicated().sum())

    return tabela[list(COLUNAS_SAIDA)].reset_index(drop=True), relatorio


def preprocessar(df: pd.DataFrame) -> pd.DataFrame:
    """Compatível com o que existia: devolve só a tabela padronizada."""
    tabela, _ = preprocessar_com_relatorio(df)
    return tabela


def diagnostico(df: pd.DataFrame) -> dict:
    """O que foi reconhecido na planilha — para mostrar ao usuário e no log."""
    bruto = df.copy()
    info = {"colunas_arquivo": list(bruto.columns), "linhas": len(bruto)}
    try:
        info["coluna_id"] = _primeira_coluna(bruto, COLUNAS_ID)
    except ValueError:
        info["coluna_id"] = None
    try:
        info["coluna_valor"] = _primeira_coluna(bruto, COLUNAS_VALOR)
    except ValueError:
        info["coluna_valor"] = None
    if "dataFato" in bruto.columns:
        info["datas_invalidas"] = int(_converter_datas(bruto["dataFato"]).isna().sum())
    return info
