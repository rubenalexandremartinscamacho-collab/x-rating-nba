import streamlit as st
import pandas as pd
from bref import load_season

st.set_page_config(page_title="X Rating NBA", page_icon="🏀", layout="wide")

st.title("X Rating NBA")
st.caption("Ranking personalizado de jogadores da NBA — dados do Basketball-Reference")

with st.sidebar:
    st.header("Filtros")
    season_label = st.selectbox(
        "Época",
        ["Época atual", "2025-26", "2024-25", "2023-24", "2022-23"],
        index=0,
    )
    min_minutes = st.number_input("Minutos mínimos", min_value=0, value=0, step=100)
    team_options = ["Todas"]
    rookie_only = st.checkbox("Apenas rookies", value=False)
    include_playoffs = st.checkbox("Incluir Playoffs", value=True)
    st.divider()
    st.caption("A recolha é feita a partir das tabelas públicas do Basketball-Reference. O site pode limitar pedidos automáticos.")

season = 2026 if season_label == "Época atual" else int(season_label[:4]) + 1

@st.cache_data(ttl=60 * 60 * 12, show_spinner=False)
def get_data(season, include_playoffs):
    return load_season(season, include_playoffs=include_playoffs)

if st.button("Atualizar dados", type="primary"):
    st.cache_data.clear()
    st.rerun()

try:
    with st.spinner(f"A obter os dados de {season-1}-{str(season)[-2:]}..."):
        df = get_data(season, include_playoffs)
except Exception as exc:
    st.error("Não foi possível obter os dados do Basketball-Reference.")
    st.exception(exc)
    st.info("O Basketball-Reference pode bloquear temporariamente pedidos automáticos. Tenta novamente mais tarde.")
    st.stop()

if df.empty:
    st.warning("Não foram encontradas linhas de dados para esta época.")
    st.stop()

if "MP" in df.columns:
    df = df[pd.to_numeric(df["MP"], errors="coerce").fillna(0) >= min_minutes]

if "Tm" in df.columns:
    teams = ["Todas"] + sorted(df["Tm"].dropna().astype(str).unique().tolist())
    selected_team = st.sidebar.selectbox("Equipa", teams)
    if selected_team != "Todas":
        df = df[df["Tm"].astype(str) == selected_team]

if rookie_only and "Age" in df.columns:
    # A tabela de época não identifica rookies de forma universal; a classificação
    # correta exige cruzar com a época de estreia. Evitamos inferir rookies pela idade.
    st.warning("O filtro de rookies será ativado quando a base histórica de épocas de estreia estiver implementada.")

if "X Rating" not in df.columns:
    st.error("A coluna X Rating não foi calculada. Verifica as colunas recebidas do Basketball-Reference.")
    st.write("Colunas recebidas:", list(df.columns))
    st.stop()

df = df.sort_values("X Rating", ascending=False).reset_index(drop=True)
df.insert(0, "Rank", range(1, len(df) + 1))

display_cols = [c for c in ["Rank", "Player", "Tm", "MP", "X Rating"] if c in df.columns]
st.subheader(f"Ranking — {len(df)} jogadores")
st.dataframe(
    df[display_cols].style.format({"X Rating": "{:.2f}", "MP": "{:,.0f}"}),
    use_container_width=True,
    hide_index=True,
)

csv = df[display_cols].to_csv(index=False).encode("utf-8-sig")
st.download_button("Exportar ranking (CSV)", csv, "x-rating-nba.csv", "text/csv")

with st.expander("Sobre o cálculo e limitações"):
    st.markdown(
        """
        **Fórmula:** PTS/100 poss + TRB/100 poss + AST/100 poss + STL/100 poss
        + BLK/100 poss − TOV/100 poss.

        Esta primeira versão é um protótipo para uma época. A opção de carreira
        (Regular Season + Playoffs), filtros de rookies e histórico completo
        exigem uma base histórica consolidada e validação dos totais/posses.
        Estatísticas de steals, blocks e turnovers não existem para todas as
        épocas antigas; não serão preenchidas artificialmente com zero.
        """
    )
