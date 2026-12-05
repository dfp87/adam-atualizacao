# Diagnóstico da entrada de dados do ADAM

Data: 05/12/2026
Escopo: `adam-atualizacao.streamlit.app` (repo `dfp87/adam-atualizacao`, HEAD `133dd89`).
Método: execução do app local (`streamlit run`) e do app publicado, com as duas planilhas
de exemplo, mais bateria de 17 casos hostis contra `planilha.preprocessar` e
`core.calcular_por_devedor`.

## O que foi testado e passa

- Planilha de exemplo "modelo geral" (5 devedores, 20 lançamentos): cálculo OK no local e no publicado.
- Planilha de exemplo "origem TG" (4 devedores, 20 lançamentos): cálculo OK no local e no publicado.
- Geração e preparação do relatório ZIP (resultado + log): OK.
- Suíte do núcleo: 23 testes verdes.

Conclusão parcial: o caminho feliz não está quebrado hoje. O erro relatado vem de
entrada que o app não tolera ou de falha transitória da API.

## Falhas confirmadas

| # | Caso | Comportamento atual | Gravidade |
|---|------|---------------------|-----------|
| 1 | Linha em branco no fim (rodapé de exportação do TG) | `ValueError: Data não reconhecida na coluna dataFato: nan`; o app para no pré-processamento | alta |
| 2 | Célula de data vazia no meio | mesma exceção; nenhuma linha é processada | alta |
| 3 | Valor vazio ou não numérico | vira `0,00` em silêncio (`para_numero` devolve nulo por padrão) | alta |
| 4 | Valor contábil entre parênteses `(1.500,00)` | lido como `+1.500,00` (débito) — inversão de sinal | alta |
| 5 | Data como número de série do Excel (`44293`) | vira `1970-01-01` | alta |
| 6 | Data de atualização anterior ao último lançamento | erro em todos os devedores, um a um, com texto cru da API | média |
| 7 | Mensagem de erro da API | exibida como JSON inteiro na coluna `status` | média |
| 8 | Rodapé com rótulo (`TOTAL`) | vira um "devedor" e é enviado à API | média |
| 9 | `id` vazio | cria grupo com id nulo e envia payload | média |
| 10 | Resposta da API sem o campo `data` | `KeyError` no devedor (campo não está em `CAMPOS_OBRIGATORIOS`) | baixa |
| 11 | Planilha vazia | "Cálculo finalizado com sucesso" com 0 indivíduos | baixa |
| 12 | Colunas `Valor (R$)`, `valorRegistro`, `Saldo` | não reconhecidas | baixa |
| 13 | Tempo total na tela | mostra `0.00s` (o `start_time` é sobrescrito após o cálculo) | cosmética |

## Propostas de correção

**A. Entrada tolerante, sem silêncio**
1. Descartar linhas sem data **e** sem valor, informando quantas foram descartadas.
2. Recusar linha com data válida e valor ilegível, apontando o número da linha.
3. Reconhecer parênteses como negativo; manter negativo com sinal.
4. Converter número de série do Excel em data quando a coluna não vier formatada.
5. Ampliar os sinônimos de coluna de valor: `Valor (R$)`, `valorRegistro`, `Saldo`.

**B. Validação antes do envio**
6. Listar, antes de calcular, os problemas da planilha: linhas descartadas, ids vazios,
   valores ilegíveis.
7. Bloquear data de atualização anterior ao maior `dataFato`, sugerindo a data mínima válida,
   em vez de marcar cada devedor como erro.

**C. Erro da API legível**
8. Extrair `violacoes[].mensagem` da resposta e mostrar só isso na tela; o corpo completo fica no log.
9. Incluir `data` em `CAMPOS_OBRIGATORIOS` com alternativa: se ausente, usar a data pedida.

**D. Estado e telas**
10. Corrigir o "Tempo total" (`start_time` gravado antes do laço, não depois).
11. Recusar planilha vazia com mensagem própria.
12. Mostrar no topo do resultado a contagem de sucesso e de erro por devedor.

**E. Regressão**
13. Levar os 13 casos acima para `tests/` como testes (entrada + mensagens), sem depender da API.

## Aplicado em 05/12/2026

Commit `8d81467`, 18 testes novos (`tests/test_entrada_hostil.py`), suíte de 23 para 41.
Publicado em `adam-atualizacao.streamlit.app` na versão **v1.1.0**.

### Armadilha do deploy no Streamlit Community Cloud

Depois do push, a tela mostrou `module 'adam.planilha' has no attribute
'preprocessar_com_relatorio'`. O `app.py` novo estava no ar (o texto da tela era novo), mas o
`adam.planilha` em `sys.modules` era o objeto antigo: o Cloud sincroniza os arquivos e reexecuta
o ponto de entrada a cada rerun **sem reiniciar o processo Python**. O `runpy` relê o `app.py`;
o `import adam.planilha` devolve o módulo já carregado.

Saída: `streamlit_app.py` compara a assinatura (mtime e tamanho) dos `.py` de `adam/` e `nucleo/`
com a da última execução guardada em `sys` e, quando muda, remove os dois pacotes do cache antes de
executar a página. Custo desprezível e o deploy passa a se corrigir sozinho; sem isso, a única
saída é o Reboot manual no painel do Cloud.

Conferência externa: `st.caption("v1.1.0 — entrada tolerante a planilhas reais")` no topo da
página, para saber qual build está no ar sem abrir o painel.

