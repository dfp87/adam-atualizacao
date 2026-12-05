"""Regressão dos casos hostis da entrada (diagnóstico de 05/12/2026).

Nenhum teste aqui chama a API do TCU: quando o cálculo entra, a sessão é falsa.
"""
import pandas as pd
import pytest

from adam import core, planilha
from adam.config import Config
from nucleo.texto import para_numero

BASE = pd.DataFrame({
    "idGenerico": ["11AAAAAAAAAAA"] * 3,
    "dataFato": ["07/04/2021", "09/06/2022", "06/11/2018"],
    "Valor do Registro": ["600.720,50", "-20.000,00", "45.000,00"],
})


def motivos(relatorio):
    return [motivo for _, motivo in relatorio["descartadas"]]


# ---------- entrada ----------

def test_linha_em_branco_no_fim_e_descartada_sem_derrubar():
    com_rodape = pd.concat([BASE, pd.DataFrame(
        {"idGenerico": [None], "dataFato": [None], "Valor do Registro": [None]})],
        ignore_index=True)
    tabela, relatorio = planilha.preprocessar_com_relatorio(com_rodape)
    assert len(tabela) == 3
    assert "linha em branco" in motivos(relatorio)


def test_data_vazia_descarta_a_linha_e_diz_qual():
    com_furo = BASE.copy()
    com_furo.loc[1, "dataFato"] = None
    tabela, relatorio = planilha.preprocessar_com_relatorio(com_furo)
    assert len(tabela) == 2
    descartes = dict(relatorio["descartadas"])
    assert 3 in descartes                      # linha 3 do Excel (cabeçalho + 1)
    assert descartes[3].startswith("data não reconhecida")


def test_valor_em_branco_nao_vira_zero():
    sem_valor = BASE.copy()
    sem_valor.loc[0, "Valor do Registro"] = None
    tabela, relatorio = planilha.preprocessar_com_relatorio(sem_valor)
    assert len(tabela) == 2
    assert "valor em branco" in motivos(relatorio)
    assert (tabela["valorOriginal"] == 0).sum() == 0


def test_valor_ilegivel_e_descartado_com_o_texto_original():
    ilegivel = BASE.copy()
    ilegivel.loc[2, "Valor do Registro"] = "a definir"
    tabela, relatorio = planilha.preprocessar_com_relatorio(ilegivel)
    assert len(tabela) == 2
    assert any("valor ilegível" in m for m in motivos(relatorio))


def test_parenteses_contabeis_sao_credito():
    assert para_numero("(1.500,00)") == -1500.0
    planilha_teste = pd.DataFrame({"idGenerico": ["X"], "dataFato": ["01/03/2020"],
                                   "Valor do Registro": ["(1.500,00)"]})
    tabela, _ = planilha.preprocessar_com_relatorio(planilha_teste)
    assert tabela.loc[0, "indicativoDebitoCredito"] == "C"
    assert tabela.loc[0, "valorOriginal"] == 1500.0


def test_serie_do_excel_vira_data_do_seculo_21():
    serial = pd.DataFrame({"idGenerico": ["X"], "dataFato": [44293],
                           "Valor do Registro": [1000.0]})
    tabela, _ = planilha.preprocessar_com_relatorio(serial)
    assert tabela.loc[0, "dataFato"].year == 2021


def test_rodape_de_total_nao_vira_devedor():
    rodape = pd.DataFrame({"idGenerico": ["11AAAAAAAAAAA", "TOTAL"],
                           "dataFato": ["07/04/2021", "31/12/2022"],
                           "Valor do Registro": ["1.000,00", "1.000,00"]})
    tabela, relatorio = planilha.preprocessar_com_relatorio(rodape)
    assert list(tabela["id"]) == ["11AAAAAAAAAAA"]
    assert any("rodapé de total" in m for m in motivos(relatorio))


def test_id_vazio_nao_gera_grupo_fantasma():
    sem_id = BASE.copy()
    sem_id.loc[2, "idGenerico"] = None
    tabela, relatorio = planilha.preprocessar_com_relatorio(sem_id)
    assert len(tabela) == 2
    assert "id em branco" in motivos(relatorio)


@pytest.mark.parametrize("coluna", ["Valor (R$)", "valorRegistro", "Saldo", "Valor"])
def test_sinonimos_de_coluna_de_valor(coluna):
    tabela, _ = planilha.preprocessar_com_relatorio(
        pd.DataFrame({"idGenerico": ["X"], "dataFato": ["01/03/2020"], coluna: ["1.000,00"]}))
    assert tabela.loc[0, "valorOriginal"] == 1000.0


def test_planilha_vazia_devolve_tabela_vazia_com_colunas():
    vazia = pd.DataFrame(columns=["idGenerico", "dataFato", "Valor do Registro"])
    tabela, relatorio = planilha.preprocessar_com_relatorio(vazia)
    assert tabela.empty
    assert list(tabela.columns) == list(planilha.COLUNAS_SAIDA)
    assert relatorio["linhas_original"] == 0


def test_formato_brasileiro_e_internacional_continuam_corretos():
    assert para_numero("1.847,00") == 1847.0
    assert para_numero("1,847.00") == 1847.0
    assert para_numero("R$ 600.720,50") == 600720.5


# ---------- cálculo ----------

class RespostaFalsa:
    def __init__(self, status=200, corpo=None, texto=""):
        self.status_code = status
        self._corpo = corpo or {}
        self.text = texto

    def json(self):
        return self._corpo


class SessaoFalsa:
    def __init__(self, respostas):
        self.respostas = list(respostas)
        self.chamadas = 0

    def post(self, *args, **kwargs):
        self.chamadas += 1
        return self.respostas.pop(0)


def test_resposta_sem_campo_data_usa_a_data_pedida():
    tabela, _ = planilha.preprocessar_com_relatorio(BASE)
    sessao = SessaoFalsa([RespostaFalsa(corpo={"saldoDebito": 1, "saldoVariacaoSelic": 2,
                                               "saldoJuros": 3, "saldoTotal": 6})])
    resultado, _ = core.calcular_por_devedor(tabela, "31/12/2024", cfg=Config(), sessao=sessao)
    assert resultado.loc[0, "dataAtualizacao"] == "31/12/2024"
    assert resultado.loc[0, "status"] == "Ok"


def test_erro_da_api_mostra_mensagem_e_guarda_o_corpo():
    tabela, _ = planilha.preprocessar_com_relatorio(BASE)
    corpo = ('{"violacoes":[{"tipo":"ERRO","codigo":null,"mensagem":"Data de atualização '
             'menor que o último lançamento"}]}')
    sessao = SessaoFalsa([RespostaFalsa(status=400, texto=corpo)])
    resultado, _ = core.calcular_por_devedor(tabela, "31/12/2024", cfg=Config(), sessao=sessao)
    linha = resultado.loc[0]
    assert linha["status"] == "ERRO: Data de atualização menor que o último lançamento"
    assert "violacoes" in linha["detalhe_erro"]


def test_data_anterior_ao_ultimo_lancamento_e_barrada_antes_da_api():
    tabela, _ = planilha.preprocessar_com_relatorio(BASE)
    sessao = SessaoFalsa([])
    with pytest.raises(ValueError) as erro:
        core.calcular_por_devedor(tabela, "01/01/2019", cfg=Config(), sessao=sessao)
    assert "09/06/2022" in str(erro.value)
    assert sessao.chamadas == 0


def test_falha_transitoria_tenta_de_novo():
    tabela, _ = planilha.preprocessar_com_relatorio(BASE)
    cfg = Config()
    cfg.tentativas, cfg.espera_retry = 2, 0.0
    sessao = SessaoFalsa([
        RespostaFalsa(status=503, texto="indisponível"),
        RespostaFalsa(corpo={"saldoDebito": 1, "saldoVariacaoSelic": 2, "saldoJuros": 3,
                             "saldoTotal": 6, "data": "31/12/2024"}),
    ])
    resultado, _ = core.calcular_por_devedor(tabela, "31/12/2024", cfg=cfg, sessao=sessao)
    assert sessao.chamadas == 2
    assert resultado.loc[0, "status"] == "Ok"
