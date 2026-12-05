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
        "Mozilla/5.0 (compatible; XRatingNBA/0.1; educational personal project; "
        "+https://github.com/)"
    )
}

STAT_COLUMNS = ["PTS", "TRB", "AST", "STL", "BLK", "TOV"]


def _find_table(html: str, table_id: str) -> pd.DataFrame:
    soup = BeautifulSoup(html, "html.parser")
    table = soup.find("table", id=table_id)

    if table is None:
        for comment in soup.find_all(string=lambda value: isinstance(value, Comment)):
            if table_id in comment:
                fragment = BeautifulSoup(str(comment), "html.parser")
                table = fragment.find("table", id=table_id)
                if table is not None:
                    break

    if table is None:
        raise RuntimeError(f"A tabela '{table_id}' não foi encontrada na página.")

    frames = pd.read_html(StringIO(str(table)))
    if not frames:
        raise RuntimeError(f"Não foi possível ler a tabela '{table_id}'.")
    return frames[0]


def _clean_columns(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = [str(col[-1]) for col in df.columns]
    df.columns = [re.sub(r"\s+", " ", str(c)).strip() for c in df.columns]
    return df


def _get_table(season: int, competition: str, table_type: str) -> pd.DataFrame:
    # competition: "leagues" para regular season, "playoffs" para playoffs
    suffix = "per_poss" if table_type == "per_poss" else "totals"
    url = f"{BASE}/{competition}/NBA_{season}_{suffix}.html"
    response = requests.get(url, headers=HEADERS, timeout=30)
    if response.status_code == 429:
        raise RuntimeError("O Basketball-Reference limitou os pedidos (HTTP 429). Tenta mais tarde.")
    response.raise_for_status()
    table_id = "per_poss_stats" if table_type == "per_poss" else "totals_stats"
    return _clean_columns(_find_table(response.text, table_id))


def _normalise_player_name(value) -> str:
    return re.sub(r"\s+", " ", str(value).replace("*", "")).strip()


def _prepare_competition(season: int, competition: str) -> pd.DataFrame:
    per100 = _get_table(season, competition, "per_poss")
    totals = _get_table(season, competition, "totals")
    time.sleep(3.2)  # respeita o limite aproximado de pedidos do site

    for frame in (per100, totals):
        if "Player" not in frame.columns:
            raise RuntimeError("A tabela recebida não contém a coluna Player.")
        frame["Player"] = frame["Player"].map(_normalise_player_name)
        frame.dropna(subset=["Player"], inplace=True)
        frame = frame[frame["Player"].ne("Player")]

    # As linhas TOT representam o total de um jogador que mudou de equipa.
    # Se não existir TOT, mantemos a linha da equipa (a tabela normalmente lista
    # também uma linha consolidada para jogadores trocados).
    if "Tm" in totals.columns:
        has_tot = set(totals.loc[totals["Tm"].eq("TOT"), "Player"])
        totals = totals[(totals["Tm"].ne("TOT")) | totals["Player"].isin(has_tot)]
    if "Tm" in per100.columns:
        has_tot = set(per100.loc[per100["Tm"].eq("TOT"), "Player"])
        per100 = per100[(per100["Tm"].ne("TOT")) | per100["Player"].isin(has_tot)]

    merged = totals.merge(per100, on="Player", suffixes=("_total", "_rate"), how="inner")
    for col in ["MP", "G", "Age"]:
        total_col = f"{col}_total"
        rate_col = f"{col}_rate"
        if total_col in merged.columns:
            merged[col] = pd.to_numeric(merged[total_col], errors="coerce")
        elif rate_col in merged.columns:
            merged[col] = pd.to_numeric(merged[rate_col], errors="coerce")

    # As taxas per 100 são multiplicadas por posses estimadas, inferidas a partir
    # dos pontos totais e da taxa PTS/100 (arredondada pelo Basketball-Reference).
    # Este método é uma aproximação e será substituído por uma agregação de
    # posses validada na versão histórica.
    pts_total_col = "PTS_total" if "PTS_total" in merged.columns else "PTS_x"
    pts_rate_col = "PTS_rate" if "PTS_rate" in merged.columns else "PTS_y"
    if pts_total_col not in merged.columns or pts_rate_col not in merged.columns:
        raise RuntimeError("Não foi possível identificar PTS totais e PTS por 100 posses.")

    pts_total = pd.to_numeric(merged[pts_total_col], errors="coerce")
    pts_rate = pd.to_numeric(merged[pts_rate_col], errors="coerce")
    merged["_poss_est"] = (pts_total / pts_rate * 100).where(pts_rate > 0)

    rate_name_map = {
        "PTS": ["PTS_rate", "PTS_y", "PTS"],
        "TRB": ["TRB_rate", "TRB_y", "TRB"],
        "AST": ["AST_rate", "AST_y", "AST"],
        "STL": ["STL_rate", "STL_y", "STL"],
        "BLK": ["BLK_rate", "BLK_y", "BLK"],
        "TOV": ["TOV_rate", "TOV_y", "TOV"],
    }

    for stat, candidates in rate_name_map.items():
        col = next((candidate for candidate in candidates if candidate in merged.columns), None)
        if col is None:
            merged[f"{stat}_per100"] = pd.NA
        else:
            merged[f"{stat}_per100"] = pd.to_numeric(merged[col], errors="coerce")

    merged["X Rating"] = (
        merged["PTS_per100"]
        + merged["TRB_per100"]
        + merged["AST_per100"]
        + merged["STL_per100"]
        + merged["BLK_per100"]
        - merged["TOV_per100"]
    )
    merged["Competition"] = "Regular Season" if competition == "leagues" else "Playoffs"
    return merged


def load_season(season: int, include_playoffs: bool = True) -> pd.DataFrame:
    frames = [_prepare_competition(season, "leagues")]
    if include_playoffs:
        try:
            frames.append(_prepare_competition(season, "playoffs"))
        except requests.HTTPError as exc:
            # Uma época sem tabela de playoffs pode não ter jogos ou não ter página.
            if getattr(exc.response, "status_code", None) not in (404, 403):
                raise

    combined = pd.concat(frames, ignore_index=True, sort=False)
    # Na versão inicial, as linhas de playoffs e regular season são apresentadas
    # separadamente. A agregação correta de carreira será feita na fase histórica.
    if "Tm_total" in combined.columns:
        combined["Tm"] = combined["Tm_total"]
    elif "Tm" not in combined.columns:
        combined["Tm"] = "—"
    return combined
