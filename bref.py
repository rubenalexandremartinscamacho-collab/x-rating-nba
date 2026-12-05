from __future__ import annotations

import re
import time
import unicodedata
from io import StringIO

import pandas as pd
import requests
from bs4 import BeautifulSoup, Comment

BASE = "https://www.basketball-reference.com"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36"
    )
}

STAT_COLUMNS = ["PTS", "TRB", "AST", "STL", "BLK", "TOV"]


def _normalise_player_name(value) -> str:
    if pd.isna(value):
        return ""

    text = unicodedata.normalize("NFC", str(value))
    text = text.replace("*", "")
    return re.sub(r"\s+", " ", text).strip()


def _clean_columns(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()

    if isinstance(df.columns, pd.MultiIndex):
        df.columns = [str(col[-1]).strip() for col in df.columns]

    df.columns = [
        re.sub(r"\s+", " ", str(col)).strip()
        for col in df.columns
    ]

    return df


def _standardise_team_column(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()

    aliases = [
        "Tm", "TM", "Team", "TEAM",
        "Team_ID", "team", "team_id"
    ]

    for column in aliases:
        if column in df.columns:
            if column != "Tm":
                df = df.rename(columns={column: "Tm"})
            break

    if "Tm" in df.columns:
        df["Tm"] = (
            df["Tm"]
            .astype(str)
            .str.strip()
            .str.upper()
        )

        df.loc[
            df["Tm"].isin(["NAN", "NONE", ""]),
            "Tm"
        ] = pd.NA

    return df


def _find_table(html: str, table_id: str):
    soup = BeautifulSoup(html, "html.parser")
    table = soup.find("table", id=table_id)

    if table is None:
        for comment in soup.find_all(
            string=lambda text: isinstance(text, Comment)
        ):
            comment_soup = BeautifulSoup(str(comment), "html.parser")
            table = comment_soup.find("table", id=table_id)

            if table is not None:
                break

    if table is None:
        available = []
        sources = [soup]

        for comment in soup.find_all(
            string=lambda text: isinstance(text, Comment)
        ):
            sources.append(
                BeautifulSoup(str(comment), "html.parser")
            )

        for source in sources:
            available.extend(
                item.get("id")
                for item in source.find_all("table")
                if item.get("id")
            )

        raise RuntimeError(
            f"Tabela '{table_id}' não encontrada. "
            f"Tabelas disponíveis: {sorted(set(available))}"
        )

    return table


def _request_page(url: str):
    response = requests.get(
        url,
        headers=HEADERS,
        timeout=30
    )

    if response.status_code == 429:
        raise RuntimeError(
            "O Basketball-Reference limitou os pedidos (HTTP 429). "
            "Tenta novamente mais tarde."
        )

    response.raise_for_status()
    response.encoding = "utf-8"

    return response


def _get_table(
    season: int,
    competition: str,
    table_type: str
) -> pd.DataFrame:

    suffix = (
        "per_poss"
        if table_type == "per_poss"
        else "totals"
    )

    url = f"{BASE}/{competition}/NBA_{season}_{suffix}.html"
    response = _request_page(url)

    if table_type == "per_poss":
        possible_ids = ["per_poss", "per_poss_stats"]
    else:
        possible_ids = ["totals_stats", "totals"]

    last_error = None

    for table_id in possible_ids:
        try:
            table = _find_table(response.text, table_id)

            df = pd.read_html(
                StringIO(str(table))
            )[0]

            return _standardise_team_column(
                _clean_columns(df)
            )

        except RuntimeError as exc:
            last_error = exc

    raise RuntimeError(
        f"Não foi encontrada a tabela {table_type} "
        f"na página {url}. {last_error}"
    )


def load_rookie_names(season: int) -> set[str]:
    url = f"{BASE}/leagues/NBA_{season}_rookies.html"

    response = _request_page(url)
    soup = BeautifulSoup(response.text, "html.parser")

    tables = list(soup.find_all("table"))

    for comment in soup.find_all(
        string=lambda text: isinstance(text, Comment)
    ):
        comment_soup = BeautifulSoup(str(comment), "html.parser")
        tables.extend(comment_soup.find_all("table"))

    tables.sort(
        key=lambda table: (
            0 if table.get("id") in (
                "rookies",
                "rookies_stats",
                "per_game_stats"
            ) else 1
        )
    )

    for table in tables:
        try:
            df = _clean_columns(
                pd.read_html(StringIO(str(table)))[0]
            )

            if "Player" not in df.columns:
                continue

            names = {
                _normalise_player_name(name)
                for name in df["Player"].dropna()
            }

            names.discard("")
            names.discard("Player")

            if names:
                return names

        except (ValueError, KeyError):
            continue

    raise RuntimeError(
        f"Não foi possível encontrar a lista de rookies "
        f"da época {season}. Página consultada: {url}"
    )


def _estimate_possessions(row) -> float:
    """
    Estima as posses através dos totais e dos valores por 100 posses.
    Usa o primeiro indicador disponível e diferente de zero.
    """

    for stat in STAT_COLUMNS:
        total_col = f"{stat}_total"
        rate_col = f"{stat}_rate"

        total = pd.to_numeric(
            row.get(total_col),
            errors="coerce"
        )

        rate = pd.to_numeric(
            row.get(rate_col),
            errors="coerce"
        )

        if (
            pd.notna(total)
            and pd.notna(rate)
            and total > 0
            and rate > 0
        ):
            return float(total / rate * 100)

    return float("nan")


def _prepare_competition(
    season: int,
    competition: str
) -> pd.DataFrame:

    per100 = _get_table(
        season,
        competition,
        "per_poss"
    )

    time.sleep(3)

    totals = _get_table(
        season,
        competition,
        "totals"
    )

    for frame in (per100, totals):
        if "Player" not in frame.columns:
            raise RuntimeError(
                "A tabela recebida não contém a coluna Player. "
                f"Colunas disponíveis: {list(frame.columns)}"
            )

        frame["Player"] = frame["Player"].map(
            _normalise_player_name
        )

        frame.dropna(subset=["Player"], inplace=True)

        frame.drop(
            frame[frame["Player"].eq("Player")].index,
            inplace=True
        )

    if "Tm" not in totals.columns or "Tm" not in per100.columns:
        raise RuntimeError(
            "Não foi encontrada a coluna Tm nas tabelas "
            "de totais e por 100 posses."
        )

    # Cruzar por jogador e equipa para manter os dados individuais
    # de cada equipa em que o jogador participou.
    merged = totals.merge(
        per100,
        on=["Player", "Tm"],
        suffixes=("_total", "_rate"),
        how="inner"
    )

    merged["Tm"] = (
        merged["Tm"]
        .astype(str)
        .str.strip()
        .str.upper()
    )

    # Excluir linhas agregadas da época.
    # Queremos apenas as equipas reais, como DAL e LAL.
    merged = merged[
        ~merged["Tm"].isin(["TOT", "2TM", "3TM", "4TM", "5TM"])
    ].copy()

    if merged.empty:
        raise RuntimeError(
            f"Não foram encontradas linhas individuais por equipa "
            f"na época {season}, competição {competition}."
        )

    for col in ["MP", "G", "Age"]:
        total_col = f"{col}_total"
        rate_col = f"{col}_rate"

        if total_col in merged.columns:
            merged[col] = pd.to_numeric(
                merged[total_col],
                errors="coerce"
            )
        elif rate_col in merged.columns:
            merged[col] = pd.to_numeric(
                merged[rate_col],
                errors="coerce"
            )

    for stat in STAT_COLUMNS:
        total_col = f"{stat}_total"
        rate_col = f"{stat}_rate"

        if total_col not in merged.columns:
            merged[total_col] = pd.NA

        if rate_col not in merged.columns:
            merged[rate_col] = pd.NA

        merged[total_col] = pd.to_numeric(
            merged[total_col],
            errors="coerce"
        )

        merged[rate_col] = pd.to_numeric(
            merged[rate_col],
            errors="coerce"
        )

    # Estimar as posses de cada linha.
    merged["Possessions"] = merged.apply(
        _estimate_possessions,
        axis=1
    )

    merged["Competition"] = (
        "Regular Season"
        if competition == "leagues"
        else "Playoffs"
    )

    return merged


def _combine_competitions(
    frames: list[pd.DataFrame]
) -> pd.DataFrame:
    """
    Junta Regular Season e Playoffs por jogador e equipa.
    Soma os totais e as posses antes de calcular o X Rating.
    """

    combined = pd.concat(
        frames,
        ignore_index=True,
        sort=False
    )

    # Garantir que só existem equipas individuais.
    combined["Tm"] = (
        combined["Tm"]
        .astype(str)
        .str.strip()
        .str.upper()
    )

    combined = combined[
        ~combined["Tm"].isin(["TOT", "2TM", "3TM", "4TM", "5TM"])
    ].copy()

    numeric_columns = [
        "MP",
        "G",
        "Possessions"
    ] + [
        f"{stat}_total"
        for stat in STAT_COLUMNS
    ]

    for col in numeric_columns:
        if col in combined.columns:
            combined[col] = pd.to_numeric(
                combined[col],
                errors="coerce"
            )

    aggregation = {
        col: "sum"
        for col in numeric_columns
        if col in combined.columns
    }

    # Manter a idade mais recente disponível.
    if "Age" in combined.columns:
        aggregation["Age"] = "max"

    result = (
        combined
        .groupby(
            ["Player", "Tm"],
            as_index=False,
            dropna=False
        )
        .agg(aggregation)
    )

    # Calcular os valores por 100 posses usando os totais
    # combinados de Regular Season e Playoffs.
    for stat in STAT_COLUMNS:
        total_col = f"{stat}_total"
        rate_col = f"{stat}_per100"

        if total_col not in result.columns:
            result[total_col] = pd.NA

        result[rate_col] = (
            result[total_col]
            / result["Possessions"]
            * 100
        )

    required = [
        f"{stat}_per100"
        for stat in STAT_COLUMNS
    ]

    result = result.dropna(
        subset=required + ["Possessions"]
    )

    result = result[
        result["Possessions"] > 0
    ].copy()

    result["X Rating"] = (
        result["PTS_per100"]
        + result["TRB_per100"]
        + result["AST_per100"]
        + result["STL_per100"]
        + result["BLK_per100"]
        - result["TOV_per100"]
    )

    result["Competition"] = "Regular Season + Playoffs"

    return result


def load_season(
    season: int,
    include_playoffs: bool = True
) -> pd.DataFrame:

    frames = [
        _prepare_competition(season, "leagues")
    ]

    if include_playoffs:
        time.sleep(3)

        try:
            frames.append(
                _prepare_competition(season, "playoffs")
            )

        except requests.HTTPError as exc:
            if getattr(exc.response, "status_code", None) not in (
                403,
                404
            ):
                raise

    return _combine_competitions(frames)
