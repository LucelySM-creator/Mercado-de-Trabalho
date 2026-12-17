# -*- coding: utf-8 -*-
"""Grupo 2 — Mercado de Trabalho.

Tarefas (feedback por aluno/tabela):

- **Ly. (taxa de desemprego)**: o notebook baixava tabelas 4093/4094 por
  Excel manual e o parse do ``sidrapy`` estava quebrado (usava o código
  territorial como período e aplicava ``cumsum`` numa taxa). O loader
  consulta a SIDRA 4093 (taxa de desocupação, Brasil, por sexo)
  diretamente; a tabela 4094 (por idade) segue o mesmo padrão e ficou de
  fora por não estar no escopo observado.
- **J.P. (informalidade)**: o notebook original estava em R com dados
  hardcoded da tabela 8529 (dois trimestres). Refeito em Python via
  SIDRA 8529 (taxa de informalidade, trimestral, Brasil).
- **V. (CAGED)**: o painel original dependia de upload manual de um
  ``Tabelas01.xlsx`` de 44,5 MB (sem URL de download). O loader usa o
  espelho oficial do Novo CAGED no Ipeadata (série mensal "sem ajuste"),
  **validado contra o painel original: saldo de ago/2026 = 165.827**.

O notebook de desemprego internacional (5 países da América Latina)
encontra-se na pasta do Grupo 6, por escopo.
"""
from __future__ import annotations

import pandas as pd

from ..dados import ipeadata, ler_cache, salvar_cache, sidra
from . import Tabela, finalizar

PASTA = "g2_mercado_trabalho"
NOME = "Grupo 2 — Mercado de Trabalho"
DESCRICAO = "Taxa de desocupação (PNAD Contínua), informalidade e Novo CAGED."

CAGED_SERIES = {
    "caged_admissoes": ("CAGED12_ADMISN12", "CAGED - Admissões (pessoas)"),
    "caged_desligamentos": ("CAGED12_DESLIGN12", "CAGED - Desligamentos (pessoas)"),
    "caged_saldo": ("CAGED12_SALDON12", "CAGED - Saldo de empregos (pessoas)"),
}


def baixar():
    baixadas, erros = [], {}
    try:
        base = sidra(4093, "4099", classificacoes={"c2": "all"}, frequencia="T")
        salvar_cache(PASTA, "desocupacao", base)
        baixadas.append("desocupacao")
    except Exception as exc:
        erros["desocupacao"] = str(exc)
    try:
        base = sidra(8529, "12466", frequencia="T")
        salvar_cache(PASTA, "informalidade", base)
        baixadas.append("informalidade")
    except Exception as exc:
        erros["informalidade"] = str(exc)
    for nome, (codigo, rotulo) in CAGED_SERIES.items():
        try:
            base = ipeadata(codigo, rotulo)
            salvar_cache(PASTA, nome, base)
            baixadas.append(nome)
        except Exception as exc:
            erros[nome] = str(exc)
    return baixadas, erros


def tabelas(data_ref: pd.Timestamp | None = None) -> list[Tabela]:
    pnad = pd.concat(
        [ler_cache(PASTA, nome) for nome in ("desocupacao", "informalidade")],
        ignore_index=True,
    )
    caged = pd.concat(
        [ler_cache(PASTA, nome) for nome in CAGED_SERIES],
        ignore_index=True,
    )
    return [
        Tabela(
            titulo="Taxas trimestrais — desocupação (PNAD) e informalidade (%)",
            df=finalizar(pnad, "estoque", "Q", data_ref),
            base=pnad,
            natureza="estoque", frequencia="Q", grafico="linha",
        ),
        Tabela(
            titulo="Novo CAGED mensal — admissões, desligamentos e saldo (pessoas)",
            df=finalizar(caged, "fluxo", "M", data_ref),
            base=caged,
            natureza="fluxo", frequencia="M", grafico="linha",
            observacoes=[
                "Séries mensais 'sem ajuste' (Ipeadata/Novo CAGED); validadas "
                "contra o painel original do grupo (saldo de ago/2026 = 165.827).",
            ],
        ),
    ]
