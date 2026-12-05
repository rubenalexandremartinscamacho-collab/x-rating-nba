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

# Épocas disponíveis
season_options = ["Época atual"]

for year in range(2025, 1976, -1):
    season_options.append(
        f"{year}-{str(year + 1)[-2:]}"
    )

with st.sidebar:
    st.header("Filtros")

    season_label = st.selectbox(
        "Época",
        season_options,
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
        "do Basketball-Reference."
    )

if season_label == "Época atual":
    season = 2027
else:
    season = int(season_label[:4]) + 1

season_name = f"{season - 1}-{str(season)[-2:]}"


@st.cache_data(ttl=60 * 60 * 12, show_spinner=False)
def get_data(season, include_playoffs):
    return load_season(
        season,
        include_playoffs=include_playoffs
    )


@st.cache_data(ttl=60 * 60 * 24, show_spinner=False)
def get_rookies(season):
    return load_rookie_names(season)


if st.button("Atualizar dados", type="primary"):
    st.cache_data.clear()
    st.rerun()


try:
    with st.spinner(
        f"A obter os dados da época {season_name}..."
    ):
        df = get_data(
            season,
            include_playoffs
        )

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


# Filtro de rookies
if rookie_only:
    try:
        with st.spinner("A identificar os rookies..."):
            rookie_names = get_rookies(season)

        df = df[
            df["Player"].isin(rookie_names)
        ].copy()

    except Exception as exc:
        st.error(
            "Não foi possível obter a lista de rookies."
        )
        st.exception(exc)
        st.stop()


# Filtro de minutos
if "MP" in df.columns:
    df["MP"] = pd.to_numeric(
        df["MP"],
        errors="coerce"
    )

    df = df[
        df["MP"].fillna(0) >= min_minutes
    ].copy()


# Filtro de equipa
selected_team = "Todas"

if "Tm" in df.columns:
    real_teams = (
        df.loc[
            df["Tm"].notna()
            & ~df["Tm"].astype(str).isin(
                ["TOT", "2TM", "3TM", "4TM", "5TM", "—"]
            ),
            "Tm"
        ]
        .astype(str)
        .unique()
        .tolist()
    )

    teams = ["Todas"] + sorted(real_teams)

    selected_team = st.sidebar.selectbox(
        "Equipa a analisar",
        teams
    )

    if selected_team != "Todas":
        df = df[
            df["Tm"].astype(str) == selected_team
        ].copy()


if df.empty:
    st.warning(
        "Nenhum jogador corresponde aos filtros selecionados."
    )
    st.stop()


if "X Rating" not in df.columns:
    st.error(
        "A coluna X Rating não foi calculada."
    )
    st.write(
        "Colunas recebidas:",
        list(df.columns)
    )
    st.stop()


# Ordenar ranking
df = df.sort_values(
    "X Rating",
    ascending=False
).reset_index(drop=True)

df.insert(
    0,
    "Rank",
    range(1, len(df) + 1)
)


display_cols = [
    col
    for col in [
        "Rank",
        "Player",
        "Tm",
        "MP",
        "X Rating",
        "Competition"
    ]
    if col in df.columns
]


st.subheader(
    f"Ranking — {len(df)} registos"
)

st.caption(
    f"Época {season_name} | "
    f"Equipa: {selected_team} | "
    f"Competições: "
    f"{'Regular Season + Playoffs' if include_playoffs else 'Regular Season'}"
)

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


# Exportar CSV
csv = df[display_cols].to_csv(
    index=False
).encode("utf-8-sig")

st.download_button(
    "Exportar ranking (CSV)",
    csv,
    f"x-rating-nba-{season_name}.csv",
    "text/csv"
)


with st.expander("Sobre o cálculo e limitações"):
    st.markdown(
        """
        **Fórmula X Rating:**

        PTS/100 poss + TRB/100 poss + AST/100 poss
        + STL/100 poss + BLK/100 poss − TOV/100 poss.

        **Regular Season + Playoffs:**

        Quando a opção Playoffs está ativa, os totais das duas
        competições são somados antes de calcular os valores
        por 100 posses.

        O X Rating não é a média dos dois valores separados.

        **Equipas:**

        Os jogadores aparecem associados às equipas em que
        efetivamente jogaram naquela época.

        Um jogador que tenha representado duas equipas aparece
        em duas linhas, uma por equipa.

        As linhas agregadas 2TM, 3TM, TOT, etc. são excluídas.

        **Minutos:**

        Os minutos apresentados correspondem à soma dos minutos
        de Regular Season e Playoffs quando ambas as competições
        estão incluídas.

        **Rookies:**

        A identificação é feita através da lista de rookies
        publicada pelo Basketball-Reference.

        **Limitações:**

        A estimativa de posses é calculada a partir dos totais
        e dos valores por 100 posses publicados pelo
        Basketball-Reference.

        As estatísticas históricas inexistentes não são
        preenchidas artificialmente com zero.
        """
    )
