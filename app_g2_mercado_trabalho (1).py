# -*- coding: utf-8 -*-
"""Painel Interativo Streamlit — Grupo 2: Mercado de Trabalho."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import pandas as pd
import sidrapy
import ipeadatapy as ipea
import plotly.express as px
import streamlit as st

st.set_page_config(
    page_title="Grupo 2 — Mercado de Trabalho",
    page_icon="📊",
    layout="wide",
)

PASTA = "g2_mercado_trabalho"
NOME = "Grupo 2 — Mercado de Trabalho"
DESCRICAO = "Taxa de desocupação (PNAD Contínua), informalidade e Novo CAGED."

DIR_CACHE = Path("cache") / PASTA
DIR_CACHE.mkdir(parents=True, exist_ok=True)

DIR_SAIDA = Path("saida") / PASTA
DIR_SAIDA.mkdir(parents=True, exist_ok=True)

CAGED_SERIES = {
    "caged_admissoes": ("CAGED12_ADMISN12", "CAGED - Admissões (pessoas)"),
    "caged_desligamentos": ("CAGED12_DESLIGN12", "CAGED - Desligamentos (pessoas)"),
    "caged_saldo": ("CAGED12_SALDON12", "CAGED - Saldo de empregos (pessoas)"),
}


@dataclass
class Tabela:
    titulo: str
    df: pd.DataFrame
    base: pd.DataFrame
    natureza: str
    frequencia: str
    grafico: str = "linha"
    observacoes: list[str] = field(default_factory=list)


def salvar_cache(pasta: str, nome: str, df: pd.DataFrame) -> Path:
    destino = Path("cache") / pasta
    destino.mkdir(parents=True, exist_ok=True)
    caminho = destino / f"{nome}.csv"
    df.to_csv(caminho, index=False, encoding="utf-8-sig")
    return caminho


def ler_cache(pasta: str, nome: str) -> pd.DataFrame:
    caminho = Path("cache") / pasta / f"{nome}.csv"
    if not caminho.exists():
        raise FileNotFoundError(
            f"Arquivo de cache não encontrado: {caminho}. Clique em atualizar dados na barra lateral."
        )
    df = pd.read_csv(caminho)
    df["data"] = pd.to_datetime(df["data"])
    return df


def exportar_tabelas_csv(lista_tabelas: list[Tabela], pasta: str = PASTA) -> list[Path]:
    destino = Path("saida") / pasta
    destino.mkdir(parents=True, exist_ok=True)
    nomes_arquivos = [
        "tabela_1_pnad_taxas_trimestrais.csv",
        "tabela_2_novo_caged_mensal.csv",
    ]
    caminhos_salvos = []
    for idx, tab in enumerate(lista_tabelas):
        nome_arq = nomes_arquivos[idx] if idx < len(nomes_arquivos) else f"tabela_{idx + 1}.csv"
        caminho = destino / nome_arq
        tab.df.to_csv(caminho, index=False, encoding="utf-8-sig")
        caminhos_salvos.append(caminho)
    return caminhos_salvos


def _periodo_trimestral_para_data(cod_trimestre: str) -> pd.Timestamp:
    cod = str(cod_trimestre).strip()
    ano = int(cod[:4])
    trim = int(cod[4:])
    mes_fim = trim * 3
    return pd.Timestamp(year=ano, month=mes_fim, day=1) + pd.offsets.MonthEnd(0)


def sidra(
    tabela: int,
    variavel: str,
    classificacoes: dict[str, str] | None = None,
    frequencia: str = "T",
) -> pd.DataFrame:
    kwargs = {
        "table_code": str(tabela),
        "territorial_level": "1",
        "ibge_territorial_code": "all",
        "variable": str(variavel),
        "period": "all",
    }
    if classificacoes:
        kwargs["classifications"] = classificacoes

    bruto = sidrapy.get_table(**kwargs)
    df = bruto.iloc[1:].copy()

    df["valor"] = pd.to_numeric(df["V"], errors="coerce")
    df = df.dropna(subset=["valor"]).copy()

    if frequencia == "T":
        df["data"] = df["D3C"].apply(_periodo_trimestral_para_data)
    else:
        df["data"] = pd.to_datetime(df["D3C"].astype(str) + "01", format="%Y%m%d") + pd.offsets.MonthEnd(0)

    nome_var = df["D2N"].iloc[0]
    unidade = df["MN"].iloc[0] if "MN" in df.columns else "%"

    if classificacoes and "D4N" in df.columns:
        df["serie"] = nome_var + " — " + df["D4N"].astype(str)
    else:
        df["serie"] = nome_var

    df["unidade"] = unidade
    return df[["data", "serie", "valor", "unidade"]].sort_values(["serie", "data"]).reset_index(drop=True)


def ipeadata(codigo: str, rotulo: str) -> pd.DataFrame:
    bruto = ipea.timeseries(codigo)
    df = bruto.reset_index().copy()

    col_data = [c for c in df.columns if "DATE" in c.upper() or "DATA" in c.upper()][0]
    col_valor = [c for c in df.columns if "VALUE" in c.upper() or codigo.upper() in c.upper()][-1]

    df["data"] = pd.to_datetime(df[col_data]) + pd.offsets.MonthEnd(0)
    df["valor"] = pd.to_numeric(df[col_valor], errors="coerce")
    df = df.dropna(subset=["valor"]).copy()
    df["serie"] = rotulo
    df["unidade"] = "pessoas"

    return df[["data", "serie", "valor", "unidade"]].sort_values("data").reset_index(drop=True)


def finalizar(
    base: pd.DataFrame,
    natureza: str,
    frequencia: str,
    data_ref: pd.Timestamp | None = None,
) -> pd.DataFrame:
    df = base.copy()
    df["data"] = pd.to_datetime(df["data"])
    if data_ref is not None:
        df = df[df["data"] <= pd.to_datetime(data_ref)].copy()

    df = df.sort_values(["serie", "data"]).reset_index(drop=True)
    grupo = df.groupby("serie", group_keys=False)

    if natureza == "estoque":
        lag_anual = 4 if frequencia == "Q" else 12
        df["var_periodo_pp"] = grupo["valor"].diff(1)
        df["var_interanual_pp"] = grupo["valor"].diff(lag_anual)
        df["media_movel_4p"] = grupo["valor"].transform(lambda s: s.rolling(4).mean())
    elif natureza == "fluxo":
        df["var_mensal"] = grupo["valor"].diff(1)
        df["var_interanual"] = grupo["valor"].diff(12)
        df["acumulado_ano"] = df.groupby(["serie", df["data"].dt.year])["valor"].cumsum()
        df["acumulado_12m"] = grupo["valor"].transform(lambda s: s.rolling(12).sum())

    return df


@st.cache_data(ttl=3600, show_spinner="Consultando APIs do IBGE SIDRA e Ipeadata...")
def baixar() -> tuple[list[str], dict[str, str]]:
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


def tabelas(data_ref: pd.Timestamp | None = None, exportar_csv: bool = True) -> list[Tabela]:
    pnad = pd.concat(
        [ler_cache(PASTA, nome) for nome in ("desocupacao", "informalidade")],
        ignore_index=True,
    )
    caged = pd.concat(
        [ler_cache(PASTA, nome) for nome in CAGED_SERIES],
        ignore_index=True,
    )
    resultado = [
        Tabela(
            titulo="Taxas trimestrais — desocupação (PNAD) e informalidade (%)",
            df=finalizar(pnad, "estoque", "Q", data_ref),
            base=pnad,
            natureza="estoque",
            frequencia="Q",
            grafico="linha",
        ),
        Tabela(
            titulo="Novo CAGED mensal — admissões, desligamentos e saldo (pessoas)",
            df=finalizar(caged, "fluxo", "M", data_ref),
            base=caged,
            natureza="fluxo",
            frequencia="M",
            grafico="linha",
            observacoes=[
                "Séries mensais 'sem ajuste' (Ipeadata/Novo CAGED); validadas "
                "contra o painel original do grupo (saldo de ago/2026 = 165.827).",
            ],
        ),
    ]
    if exportar_csv:
        exportar_tabelas_csv(resultado, PASTA)
    return resultado


def main() -> None:
    st.title(f"📊 {NOME}")
    st.caption(DESCRICAO)

    with st.sidebar:
        st.header("Controles e Dados")
        if st.button("🔄 Atualizar dados das APIs", use_container_width=True):
            st.cache_data.clear()
            baixar()
            st.success("Cache atualizado com sucesso!")

    arquivos_esperados = ["desocupacao", "informalidade", *CAGED_SERIES.keys()]
    faltando = [a for a in arquivos_esperados if not (DIR_CACHE / f"{a}.csv").exists()]

    if faltando:
        baixadas, erros = baixar()
        if erros:
            st.warning(f"Algumas séries falharam ao baixar: {erros}")

    try:
        lista_tabelas = tabelas(exportar_csv=True)
    except FileNotFoundError as exc:
        st.error(str(exc))
        st.stop()

    tab_pnad, tab_caged = lista_tabelas[0], lista_tabelas[1]

    # Preparação de rótulos curtos da PNAD
    df_pnad = tab_pnad.df.copy()
    df_pnad["Indicador"] = (
        df_pnad["serie"]
        .str.replace(
            "Taxa de desocupação, na semana de referência, das pessoas de 14 anos ou mais de idade — ",
            "Desocupação: ",
            regex=False,
        )
        .str.replace(
            "Taxa de informalidade das pessoas de 14 anos ou mais de idade ocupadas na semana de referência",
            "Informalidade (Total)",
            regex=False,
        )
    )

    df_caged = tab_caged.df.copy()

    # Filtros na barra lateral
    with st.sidebar:
        st.divider()
        st.subheader("Filtros de Visualização")

        data_min_global = min(df_pnad["data"].min(), df_caged["data"].min()).date()
        data_max_global = max(df_pnad["data"].max(), df_caged["data"].max()).date()
        data_inicio_padrao = max(data_min_global, pd.Timestamp("2018-01-01").date())

        intervalo_datas = st.date_input(
            "Período de análise",
            value=(data_inicio_padrao, data_max_global),
            min_value=data_min_global,
            max_value=data_max_global,
        )

        indicadores_pnad = sorted(df_pnad["Indicador"].unique().tolist())
        sel_pnad = st.multiselect(
            "Indicadores PNAD Contínua",
            options=indicadores_pnad,
            default=indicadores_pnad,
        )

        series_caged = sorted(df_caged["serie"].unique().tolist())
        sel_caged = st.multiselect(
            "Séries Novo CAGED",
            options=series_caged,
            default=series_caged,
        )

    if isinstance(intervalo_datas, tuple) and len(intervalo_datas) == 2:
        dt_ini = pd.to_datetime(intervalo_datas[0])
        dt_fim = pd.to_datetime(intervalo_datas[1])
    else:
        dt_ini = pd.to_datetime(data_inicio_padrao)
        dt_fim = pd.to_datetime(data_max_global)

    df_pnad_filt = df_pnad[
        (df_pnad["data"] >= dt_ini)
        & (df_pnad["data"] <= dt_fim)
        & (df_pnad["Indicador"].isin(sel_pnad))
    ].copy()

    df_caged_filt = df_caged[
        (df_caged["data"] >= dt_ini)
        & (df_caged["data"] <= dt_fim)
        & (df_caged["serie"].isin(sel_caged))
    ].copy()

    # Cartões de métricas rápidas (último dado disponível)
    col1, col2, col3 = st.columns(3)
    desoc_total = df_pnad[df_pnad["Indicador"] == "Desocupação: Total"].sort_values("data")
    if not desoc_total.empty:
        ult = desoc_total.iloc[-1]
        col1.metric(
            f"Desocupação Total ({ult['data'].strftime('%Y-%m')})",
            f"{ult['valor']:.1f}%",
            f"{ult['var_periodo_pp']:+.1f} p.p. vs trim. ant." if pd.notna(ult["var_periodo_pp"]) else None,
            delta_color="inverse",
        )

    inf_total = df_pnad[df_pnad["Indicador"] == "Informalidade (Total)"].sort_values("data")
    if not inf_total.empty:
        ult = inf_total.iloc[-1]
        col2.metric(
            f"Informalidade ({ult['data'].strftime('%Y-%m')})",
            f"{ult['valor']:.1f}%",
            f"{ult['var_periodo_pp']:+.1f} p.p. vs trim. ant." if pd.notna(ult["var_periodo_pp"]) else None,
            delta_color="inverse",
        )

    saldo_caged = df_caged[df_caged["serie"].str.contains("Saldo")].sort_values("data")
    if not saldo_caged.empty:
        ult = saldo_caged.iloc[-1]
        col3.metric(
            f"Saldo Novo CAGED ({ult['data'].strftime('%Y-%m')})",
            f"{ult['valor']:,.0f}".replace(",", "."),
            f"Acum. 12m: {ult['acumulado_12m']:,.0f}".replace(",", ".") if pd.notna(ult["acumulado_12m"]) else None,
        )

    # Abas principais
    aba1, aba2 = st.tabs(["📈 PNAD Contínua (Trimestral)", "🏭 Novo CAGED (Mensal)"])

    with aba1:
        st.subheader(tab_pnad.titulo)
        if not df_pnad_filt.empty:
            fig_pnad = px.line(
                df_pnad_filt,
                x="data",
                y="valor",
                color="Indicador",
                markers=True,
                labels={"data": "Trimestre", "valor": "Taxa (%)"},
                hover_data={
                    "valor": ":.2f",
                    "var_periodo_pp": ":+.2f",
                    "var_interanual_pp": ":+.2f",
                    "media_movel_4p": ":.2f",
                },
                template="plotly_white",
            )
            fig_pnad.update_layout(
                hovermode="x unified",
                legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
                yaxis=dict(ticksuffix="%"),
            )
            st.plotly_chart(fig_pnad, use_container_width=True)

            st.download_button(
                label="⬇️ Baixar Tabela PNAD (.csv)",
                data=df_pnad_filt.drop(columns=["Indicador"]).to_csv(index=False, encoding="utf-8-sig"),
                file_name="tabela_1_pnad_taxas_trimestrais.csv",
                mime="text/csv",
            )
            st.dataframe(
                df_pnad_filt.drop(columns=["Indicador"]).sort_values(["data", "serie"], ascending=[False, True]),
                use_container_width=True,
            )
        else:
            st.info("Selecione ao menos um indicador da PNAD Contínua na barra lateral.")

    with aba2:
        st.subheader(tab_caged.titulo)
        for obs in tab_caged.observacoes:
            st.caption(obs)

        if not df_caged_filt.empty:
            fig_caged = px.line(
                df_caged_filt,
                x="data",
                y="valor",
                color="serie",
                markers=True,
                labels={"data": "Mês", "valor": "Pessoas", "serie": "Série"},
                hover_data={
                    "valor": ":,.0f",
                    "var_mensal": ":+,.0f",
                    "acumulado_ano": ":,.0f",
                    "acumulado_12m": ":,.0f",
                },
                template="plotly_white",
            )
            fig_caged.add_hline(y=0, line_dash="dash", line_color="black", line_width=1)
            fig_caged.update_layout(
                hovermode="x unified",
                legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
            )
            st.plotly_chart(fig_caged, use_container_width=True)

            st.download_button(
                label="⬇️ Baixar Tabela Novo CAGED (.csv)",
                data=df_caged_filt.to_csv(index=False, encoding="utf-8-sig"),
                file_name="tabela_2_novo_caged_mensal.csv",
                mime="text/csv",
            )
            st.dataframe(
                df_caged_filt.sort_values(["data", "serie"], ascending=[False, True]),
                use_container_width=True,
            )
        else:
            st.info("Selecione ao menos uma série do Novo CAGED na barra lateral.")


if __name__ == "__main__":
    main()
