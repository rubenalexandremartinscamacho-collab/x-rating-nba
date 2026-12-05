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


def _fix_encoding(value) -> str:
    if pd.isna(value):
        return ""

    return unicodedata.normalize("NFC", str(value))


def _normalise_player_name(value) -> str:
    text = _fix_encoding(value)
    text = text.replace("*", "")
    return re.sub(r"\s+", " ", text).strip()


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


def _clean_columns(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()

    if isinstance(df.columns, pd.MultiIndex):
        df.columns = [
            str(col[-1]).strip()
            for col in df.columns
        ]

    df.columns = [
        re.sub(r"\s+", " ", str(col)).strip()
        for col in df.columns
    ]

    return df


def _standardise_team_column(df: pd.DataFrame) -> pd.DataFrame:
    """
    Uniformiza os diferentes nomes possíveis da coluna da equipa.
    """

    df = df.copy()

    aliases = [
        "Tm",
        "TM",
        "Team",
        "TEAM",
        "Team_ID",
        "team",
        "team_id",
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

    # Verificar se a informação das equipas está disponível.
    has_team_totals = "Tm" in totals.columns
    has_team_per100 = "Tm" in per100.columns

    if not has_team_totals and not has_team_per100:
        raise RuntimeError(
            "Não foi encontrada a coluna da equipa nas tabelas "
            "do Basketball-Reference. "
            f"Colunas da tabela de totais: {list(totals.columns)}. "
            f"Colunas da tabela por 100 posses: {list(per100.columns)}."
        )

    # Quando ambas as tabelas têm equipa, cruzar jogador + equipa.
    # Isto mantém as linhas individuais de cada equipa e a linha TOT.
    if has_team_totals and has_team_per100:
        merge_keys = ["Player", "Tm"]
    else:
        merge_keys = ["Player"]

    merged = totals.merge(
        per100,
        on=merge_keys,
        suffixes=("_total", "_rate"),
        how="inner"
    )

    # Recuperar a coluna da equipa, mesmo que só existisse
    # numa das duas tabelas originais.
    if "Tm" not in merged.columns:
        if "Tm_total" in merged.columns:
            merged["Tm"] = merged["Tm_total"]
        elif "Tm_rate" in merged.columns:
            merged["Tm"] = merged["Tm_rate"]

    if "Tm" not in merged.columns:
        raise RuntimeError(
            "A coluna da equipa desapareceu durante o cruzamento "
            "das tabelas."
        )

    merged["Tm"] = (
        merged["Tm"]
        .astype(str)
        .str.strip()
        .str.upper()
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

    rate_name_map = {
        "PTS": ["PTS_rate", "PTS_y"],
        "TRB": ["TRB_rate", "TRB_y"],
        "AST": ["AST_rate", "AST_y"],
        "STL": ["STL_rate", "STL_y"],
        "BLK": ["BLK_rate", "BLK_y"],
        "TOV": ["TOV_rate", "TOV_y"],
    }

    for stat, candidates in rate_name_map.items():
        col = next(
            (
                candidate
                for candidate in candidates
                if candidate in merged.columns
            ),
            None
        )

        if col is None:
            merged[f"{stat}_per100"] = pd.NA
        else:
            merged[f"{stat}_per100"] = pd.to_numeric(
                merged[col],
                errors="coerce"
            )

    required = [
        f"{stat}_per100"
        for stat in STAT_COLUMNS
    ]

    merged = merged.dropna(subset=required)

    merged["X Rating"] = (
        merged["PTS_per100"]
        + merged["TRB_per100"]
        + merged["AST_per100"]
        + merged["STL_per100"]
        + merged["BLK_per100"]
        - merged["TOV_per100"]
    )

    merged["Competition"] = (
        "Regular Season"
        if competition == "leagues"
        else "Playoffs"
    )

    return merged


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

    combined = pd.concat(
        frames,
        ignore_index=True,
        sort=False
    )

    return combined
