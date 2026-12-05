import streamlit as st
import pandas as pd

from bref import load_season, load_rookie_names

st.set_page_config(
    page_title="X Rating NBA",
    page_icon="🏀",
    layout="wide"
)

st.title("X Rating NBA")
st.caption(
    "Ranking personalizado de jogadores da NBA — "
    "dados do Basketball-Reference"
)

# -------------------------
# FILTROS
# -------------------------

with st.sidebar:
    st.header("Filtros")

    season_label = st.selectbox(
        "Época",
        [
            "Época atual",
            "2026-27",
            "2025-26",
            "2024-25",
            "2023-24",
            "2022-23"
        ],
        index=0
    )

    min_minutes = st.number_input(
        "Minutos mínimos",
        min_value=0,
        value=0,
        step=100
    )

    rookie_only = st.checkbox(
        "Apenas rookies",
        value=False
    )

    include_playoffs = st.checkbox(
        "Incluir Playoffs",
        value=True
    )

    st.divider()

    st.caption(
        "Os dados são recolhidos a partir das tabelas públicas "
        "do Basketball-Reference. O site pode limitar pedidos automáticos."
    )


# -------------------------
# ÉPOCA
# -------------------------

if season_label == "Época atual":
    season = 2027
else:
    season = int(season_label[:4]) + 1

season_name = f"{season - 1}-{str(season)[-2:]}"


# -------------------------
# CACHE
# -------------------------

@st.cache_data(ttl=60 * 60 * 12, show_spinner=False)
def get_data(season, include_playoffs):
    return load_season(
        season,
        include_playoffs=include_playoffs
    )


@st.cache_data(ttl=60 * 60 * 24, show_spinner=False)
def get_rookies(season):
    return load_rookie_names(season)


# -------------------------
# ATUALIZAR DADOS
# -------------------------

if st.button("Atualizar dados", type="primary"):
    st.cache_data.clear()
    st.rerun()


# -------------------------
# RECOLHA DE DADOS
# -------------------------

try:
    with st.spinner(
        f"A obter os dados da época {season_name}..."
    ):
        df = get_data(season, include_playoffs)

except Exception as exc:
    st.error(
        "Não foi possível obter os dados do Basketball-Reference."
    )
    st.exception(exc)

    st.info(
        "Verifica se a página da época está disponível "
        "e tenta novamente mais tarde."
    )

    st.stop()


if df.empty:
    st.warning(
        "Não foram encontrados jogadores para esta época."
    )
    st.stop()


# -------------------------
# FILTRO DE ROOKIES
# -------------------------

if rookie_only:
    try:
        with st.spinner("A identificar os rookies..."):
            rookie_names = get_rookies(season)

        df = df[
            df["Player"].isin(rookie_names)
        ].copy()

        if df.empty:
            st.warning(
                "Não foram encontrados rookies com estatísticas "
                "nesta época e com os filtros selecionados."
            )
            st.stop()

    except Exception as exc:
        st.error(
            "Não foi possível obter a lista de rookies."
        )
        st.exception(exc)
        st.stop()


# -------------------------
# FILTRO DE MINUTOS
# -------------------------

if "MP" in df.columns:
    df = df[
        pd.to_numeric(
            df["MP"],
            errors="coerce"
        ).fillna(0) >= min_minutes
    ]


# -------------------------
# FILTRO DE EQUIPA
# -------------------------

if "Tm" in df.columns:

    teams = (
        ["Todas"]
        + sorted(
            df["Tm"]
            .dropna()
            .astype(str)
            .unique()
            .tolist()
        )
    )

    selected_team = st.sidebar.selectbox(
        "Equipa",
        teams
    )

    if selected_team != "Todas":
        df = df[
            df["Tm"].astype(str) == selected_team
        ]


# -------------------------
# VERIFICAR X RATING
# -------------------------

if "X Rating" not in df.columns:
    st.error(
        "A coluna X Rating não foi calculada."
    )

    st.write(
        "Colunas recebidas:",
        list(df.columns)
    )

    st.stop()


if df.empty:
    st.warning(
        "Nenhum jogador corresponde aos filtros selecionados."
    )
    st.stop()


# -------------------------
# ORDENAR RANKING
# -------------------------

df = df.sort_values(
    "X Rating",
    ascending=False
).reset_index(drop=True)

df.insert(
    0,
    "Rank",
    range(1, len(df) + 1)
)


# -------------------------
# MOSTRAR RESULTADOS
# -------------------------

st.subheader(
    f"Ranking — {len(df)} jogadores"
)

st.caption(
    f"Época {season_name} | "
    f"{'Regular Season + Playoffs' if include_playoffs else 'Regular Season'}"
)

display_cols = [
    col
    for col in [
        "Rank",
        "Player",
        "Tm",
        "MP",
        "X Rating"
    ]
    if col in df.columns
]

st.dataframe(
    df[display_cols].style.format(
        {
            "X Rating": "{:.2f}",
            "MP": "{:,.0f}"
        }
    ),
    use_container_width=True,
    hide_index=True
)


# -------------------------
# EXPORTAR CSV
# -------------------------

csv = df[display_cols].to_csv(
    index=False
).encode("utf-8-sig")

st.download_button(
    "Exportar ranking (CSV)",
    csv,
    f"x-rating-nba-{season_name}.csv",
    "text/csv"
)


# -------------------------
# EXPLICAÇÃO
# -------------------------

with st.expander("Sobre o cálculo e limitações"):

    st.markdown(
        """
        **Fórmula X Rating:**

        PTS/100 poss + TRB/100 poss + AST/100 poss
        + STL/100 poss + BLK/100 poss − TOV/100 poss.

        **Rookies:**

        A identificação é feita através da lista de rookies
        publicada pelo Basketball-Reference para a época selecionada.

        **Nomes:**

        A aplicação utiliza codificação UTF-8 e normalização
        Unicode para preservar caracteres especiais.

        **Limitações:**

        Esta versão calcula classificações por época.
        O ranking histórico de carreira, com agregação de
        Regular Season e Playoffs, ainda necessita de implementação
        e validação.

        Estatísticas históricas de roubos de bola, desarmes e
        turnovers não existem para todas as épocas antigas.
        Não são preenchidas artificialmente com zero.
        """
    )
