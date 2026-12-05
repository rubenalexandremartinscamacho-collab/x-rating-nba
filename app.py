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
# LISTA DE ÉPOCAS
# -------------------------

# 1977-78 é a primeira época com as estatísticas
# necessárias à fórmula X suficientemente completas.

season_options = ["Época atual"]

for year in range(2025, 1976, -1):
    season_options.append(
        f"{year}-{str(year + 1)[-2:]}"
    )


# -------------------------
# FILTROS
# -------------------------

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


# -------------------------
# DEFINIR ÉPOCA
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
# ATUALIZAR
# -------------------------

if st.button("Atualizar dados", type="primary"):
    st.cache_data.clear()
    st.rerun()


# -------------------------
# OBTER DADOS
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
    df["MP"] = pd.to_numeric(
        df["MP"],
        errors="coerce"
    )

    df = df[
        df["MP"].fillna(0) >= min_minutes
    ]


# -------------------------
# ESCOLHA DE EQUIPA
# -------------------------

if "Tm" in df.columns:

    # Excluir TOT da lista de equipas.
    # TOT representa o total do jogador na época,
    # não uma equipa real.
    real_teams = (
        df.loc[
            df["Tm"].notna()
            & df["Tm"].ne("TOT")
            & df["Tm"].ne("—"),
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

        # Mostrar apenas a linha correspondente à equipa.
        df = df[
            df["Tm"].astype(str) == selected_team
        ].copy()

    else:
        # Na vista geral, utilizar a linha TOT quando existe.
        # Caso contrário, utilizar a linha da equipa.
        df["_is_tot"] = df["Tm"].astype(str).eq("TOT")

        df = (
            df.sort_values(
                ["_is_tot", "MP"],
                ascending=[False, False]
            )
            .drop_duplicates(
                subset=["Player", "Competition"],
                keep="first"
            )
            .drop(columns=["_is_tot"])
        )


# -------------------------
# VERIFICAR RESULTADOS
# -------------------------

if df.empty:
    st.warning(
        "Nenhum jogador corresponde aos filtros selecionados."
    )
    st.stop()


if "X Rating" not in df.columns:
    st.error(
        "A coluna X Rating não foi calculada."
    )
    st.write("Colunas recebidas:", list(df.columns))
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
    f"Ranking — {len(df)} jogadores"
)

st.caption(
    f"Época {season_name} | "
    f"Equipa: {selected_team if 'selected_team' in locals() else 'Todas'}"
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

        **Temporadas:**

        Estão disponíveis as épocas desde 1977-78 até 2026-27.
        A disponibilidade efetiva depende da existência de dados
        publicados pelo Basketball-Reference.

        **Equipas:**

        Na opção Todas, os jogadores que mudaram de equipa
        aparecem uma única vez, usando a linha TOT quando existe.

        Ao selecionar uma equipa, são utilizadas as estatísticas
        específicas desse jogador nessa equipa.

        **Rookies:**

        A identificação é feita através da lista de rookies
        publicada pelo Basketball-Reference.

        **Playoffs:**

        Quando incluídos, os resultados de Regular Season e
        Playoffs são apresentados separadamente.

        **Limitações:**

        O ranking histórico de carreira ainda necessita de
        implementação e validação.

        As estatísticas antigas que não existem não são
        preenchidas artificialmente com zero.
        """
    )
