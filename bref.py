from __future__ import annotations

import re
import time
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


def _find_table(html: str, table_id: str):
    """Procura uma tabela, incluindo tabelas dentro de comentários HTML."""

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
        available = [
            t.get("id")
            for t in soup.find_all("table")
            if t.get("id")
        ]

        for comment in soup.find_all(
            string=lambda text: isinstance(text, Comment)
        ):
            comment_soup = BeautifulSoup(str(comment), "html.parser")
            available.extend(
                t.get("id")
                for t in comment_soup.find_all("table")
                if t.get("id")
            )

        raise RuntimeError(
            f"Tabela '{table_id}' não encontrada. "
            f"Tabelas disponíveis: {sorted(set(available))}"
        )

    return table


def _clean_columns(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()

    if isinstance(df.columns, pd.MultiIndex):
        df.columns = [str(col[-1]) for col in df.columns]

    df.columns = [
        re.sub(r"\s+", " ", str(col)).strip()
        for col in df.columns
    ]

    return df


def _get_table(
    season: int,
    competition: str,
    table_type: str
) -> pd.DataFrame:

    suffix = "per_poss" if table_type == "per_poss" else "totals"

    url = f"{BASE}/{competition}/NBA_{season}_{suffix}.html"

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

    # O Basketball-Reference pode utilizar IDs diferentes
    # nas páginas de Regular Season e Playoffs.
    if table_type == "per_poss":
        possible_ids = ["per_poss", "per_poss_stats"]
    else:
        possible_ids = ["totals_stats", "totals"]

    last_error = None

    for table_id in possible_ids:
        try:
            table = _find_table(response.text, table_id)

            return _clean_columns(
                pd.read_html(StringIO(str(table)))[0]
            )

        except RuntimeError as exc:
            last_error = exc

    raise RuntimeError(
        f"Não foi encontrada a tabela {table_type} "
        f"na página {url}. {last_error}"
    )


def _normalise_player_name(value) -> str:
    return re.sub(
        r"\s+",
        " ",
        str(value).replace("*", "")
    ).strip()


def _prepare_competition(
    season: int,
    competition: str
) -> pd.DataFrame:

    per100 = _get_table(season, competition, "per_poss")

    time.sleep(3)

    totals = _get_table(season, competition, "totals")

    for frame in (per100, totals):
        if "Player" not in frame.columns:
            raise RuntimeError(
                "A tabela recebida não contém a coluna Player."
            )

        frame["Player"] = frame["Player"].map(
            _normalise_player_name
        )

        frame.dropna(subset=["Player"], inplace=True)

        frame.drop(
            frame[frame["Player"].eq("Player")].index,
            inplace=True
        )

    # Consolidar jogadores que representaram várias equipas.
    def consolidate(frame):
        if "Tm" not in frame.columns:
            return frame.drop_duplicates(
                subset=["Player"],
                keep="last"
            )

        has_tot = set(
            frame.loc[frame["Tm"].eq("TOT"), "Player"]
        )

        frame = frame[
            ~(
                frame["Player"].isin(has_tot)
                & frame["Tm"].ne("TOT")
            )
        ]

        return frame.drop_duplicates(
            subset=["Player"],
            keep="last"
        )

    totals = consolidate(totals)
    per100 = consolidate(per100)

    merged = totals.merge(
        per100,
        on="Player",
        suffixes=("_total", "_rate"),
        how="inner"
    )

    # Recuperar informação geral dos jogadores.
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

    # Ler as estatísticas por 100 posses.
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

    # Exigir todas as estatísticas para calcular o X Rating.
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

    if "Tm_total" in combined.columns:
        combined["Tm"] = combined["Tm_total"]
    elif "Tm" not in combined.columns:
        combined["Tm"] = "—"

    return combined
