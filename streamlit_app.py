"""Ponto de entrada do ADAM no Streamlit Community Cloud.

O Streamlit Cloud executa **um arquivo** (`Main file path`) e não permite escolher a pasta de trabalho.
Este arquivo ajusta o caminho de importação — para `adam` e `nucleo` serem encontrados —, descarta os
módulos já importados quando o código no disco mudou, e entrega a execução ao `adam/app.py`, que é a
página de verdade. Assim a estrutura do projeto continua a mesma: nada foi movido nem duplicado para
o deploy.

Por que não apontar direto para `adam/app.py` no painel: ali dentro há `from adam import ...`, e o
intérprete não acharia o pacote, porque a raiz do repositório não estaria no `sys.path`.

Por que invalidar módulos: o Streamlit Cloud sincroniza os arquivos do repositório e reexecuta este
ponto de entrada a cada rerun, mas não reinicia o processo Python. `adam/app.py` chega novo, enquanto
`adam.planilha` continua o objeto antigo em `sys.modules` — foi o que aconteceu no deploy de
05/12/2026: a tela mostrava a versão nova e chamava uma função que só existia na versão nova do
módulo, resultando em `module 'adam.planilha' has no attribute ...`. A assinatura abaixo compara a
data dos arquivos e, quando muda, remove `adam*` e `nucleo*` do cache antes de executar a página.
"""
from __future__ import annotations

import runpy
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

PACOTES = ("adam", "nucleo")


def _assinatura() -> tuple:
    """Maior data de modificação e soma dos tamanhos dos .py dos dois pacotes."""
    marcas = []
    for pacote in PACOTES:
        for arquivo in sorted((RAIZ / pacote).glob("**/*.py")):
            estado = arquivo.stat()
            marcas.append((arquivo.name, estado.st_mtime_ns, estado.st_size))
    return tuple(marcas)


def _esquecer_modulos() -> None:
    for nome in [n for n in sys.modules if n.split(".")[0] in PACOTES]:
        del sys.modules[nome]


_assinatura_atual = _assinatura()
if getattr(sys, "_adam_assinatura", None) != _assinatura_atual:
    _esquecer_modulos()
    sys._adam_assinatura = _assinatura_atual          # type: ignore[attr-defined]

runpy.run_path(str(RAIZ / "adam" / "app.py"), run_name="__main__")
