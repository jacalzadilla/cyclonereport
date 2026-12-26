"""Lectura y limpieza de IBTrACS, homogeneización global de vientos (1-min/10-min) y filtro espacial."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from cyclonereport.config import CycloneConfig

logger = logging.getLogger(__name__)

KT_TO_MS = 0.5144444444444445
NM_TO_KM = 1.852
EARTH_RADIUS_KM = 6371.0088

# Factores WMO (Harper et al., 2010): V_10min / V_1min = 0.88 (mar abierto)
WMO_10MIN_TO_1MIN_RATIO = 0.88
WMO_3MIN_TO_1MIN_RATIO = 0.93
WMO_2MIN_TO_1MIN_RATIO = 0.95

# Periodo de promediado estándar por agencia reportada en WMO_AGENCY de IBTrACS
_AGENCY_TO_1MIN_DIVISOR: dict[str, float] = {
    # Agencias de 1 minuto (EE. UU.)
    "nhc": 1.0,
    "cphc": 1.0,
    "jtwc": 1.0,
    "hurdat_atl": 1.0,
    "hurdat_epa": 1.0,
    "atcf": 1.0,
    "usa": 1.0,
    "neumann": 1.0,
    # 2 minutos (China)
    "cma": WMO_2MIN_TO_1MIN_RATIO,
    "sti": WMO_2MIN_TO_1MIN_RATIO,
    # 3 minutos (India)
    "newdelhi": WMO_3MIN_TO_1MIN_RATIO,
    "imd": WMO_3MIN_TO_1MIN_RATIO,
    # 10 minutos (WMO estándar en el resto del planeta)
    "tokyo": WMO_10MIN_TO_1MIN_RATIO,
    "jma": WMO_10MIN_TO_1MIN_RATIO,
    "bom": WMO_10MIN_TO_1MIN_RATIO,
    "reunion": WMO_10MIN_TO_1MIN_RATIO,
    "meteofrance": WMO_10MIN_TO_1MIN_RATIO,
    "nadi": WMO_10MIN_TO_1MIN_RATIO,
    "wellington": WMO_10MIN_TO_1MIN_RATIO,
    "fiji": WMO_10MIN_TO_1MIN_RATIO,
    "hko": WMO_10MIN_TO_1MIN_RATIO,
}

# Columnas a cargar de IBTrACS v04r01 (reduce memoria y acelera la lectura ~4x)
_IBTRACS_COLUMNS: set[str] = {
    "SID",
    "SEASON",
    "BASIN",
    "SUBBASIN",
    "NAME",
    "ISO_TIME",
    "NATURE",
    "LAT",
    "LON",
    "WMO_WIND",
    "WMO_PRES",
    "WMO_AGENCY",
    "DIST2LAND",
    "LANDFALL",
    "STORM_SPEED",
    "STORM_DIR",
    "USA_WIND",
    "USA_PRES",
    "USA_RMW",
    "USA_ROCI",
    "USA_POCI",
    "USA_SSHS",
    "USA_STATUS",
    "USA_R34_NE",
    "USA_R34_SE",
    "USA_R34_SW",
    "USA_R34_NW",
    "USA_R50_NE",
    "USA_R50_SE",
    "USA_R50_SW",
    "USA_R50_NW",
    "USA_R64_NE",
    "USA_R64_SE",
    "USA_R64_SW",
    "USA_R64_NW",
}

_EXCLUDED_NATURES_TROPICAL_ONLY = {"ET", "MX", "NR"}


@dataclass
class IBTrACSDataset:
    """Contenedor estandarizado de trayectorias ciclónicas filtradas para un sitio."""

    tracks: pd.DataFrame
    storms_summary: pd.DataFrame
    metadata: dict[str, Any] = field(default_factory=dict)


def haversine_km(
    lat1: float | np.ndarray,
    lon1: float | np.ndarray,
    lat2: float | np.ndarray,
    lon2: float | np.ndarray,
) -> np.ndarray:
    """Distancia geodésica en kilómetros (fórmula de Haversine vectorizada)."""
    phi1 = np.radians(lat1)
    phi2 = np.radians(lat2)
    dphi = np.radians(np.asarray(lat2) - np.asarray(lat1))
    dlam = np.radians(np.asarray(lon2) - np.asarray(lon1))
    a = np.sin(dphi / 2.0) ** 2 + np.cos(phi1) * np.cos(phi2) * np.sin(dlam / 2.0) ** 2
    return 2.0 * EARTH_RADIUS_KM * np.arcsin(np.sqrt(np.clip(a, 0.0, 1.0)))


def classify_saffir_simpson(wind_1min_kt: float | np.ndarray | pd.Series) -> pd.Series | str:
    """Clasifica velocidad sostenida de 1 min (kt) en escala Saffir-Simpson."""
    is_scalar = np.isscalar(wind_1min_kt)
    arr = np.atleast_1d(np.asarray(wind_1min_kt, dtype=float))
    labels = np.full(arr.shape, "UNK", dtype=object)

    valid = np.isfinite(arr)
    labels[valid & (arr < 34.0)] = "TD"
    labels[valid & (arr >= 34.0) & (arr < 64.0)] = "TS"
    labels[valid & (arr >= 64.0) & (arr < 83.0)] = "Cat 1"
    labels[valid & (arr >= 83.0) & (arr < 96.0)] = "Cat 2"
    labels[valid & (arr >= 96.0) & (arr < 113.0)] = "Cat 3"
    labels[valid & (arr >= 113.0) & (arr < 137.0)] = "Cat 4"
    labels[valid & (arr >= 137.0)] = "Cat 5"

    if is_scalar:
        return str(labels[0])
    return pd.Series(labels)


def _to_numeric_clean(series: pd.Series, min_valid: float | None = None, max_valid: float | None = None) -> pd.Series:
    vals = pd.to_numeric(series.astype(str).str.strip(), errors="coerce")
    if min_valid is not None:
        vals = vals.where(vals >= min_valid)
    if max_valid is not None:
        vals = vals.where(vals <= max_valid)
    return vals


def _mean_quadrant_radius_km(df: pd.DataFrame, prefix: str) -> pd.Series:
    cols = [f"{prefix}_{q}" for q in ("NE", "SE", "SW", "NW") if f"{prefix}_{q}" in df.columns]
    if not cols:
        return pd.Series(np.nan, index=df.index, dtype=float)
    num_df = pd.DataFrame({c: _to_numeric_clean(df[c], min_valid=0.1) for c in cols}, index=df.index)
    return num_df.mean(axis=1, skipna=True) * NM_TO_KM


def _read_single_ibtracs_csv(csv_path: Path) -> pd.DataFrame:
    """Lee un CSV de IBTrACS preservando 'NA' (Atlántico Norte) y omitiendo fila de unidades."""
    df = pd.read_csv(
        csv_path,
        skiprows=[1],
        usecols=lambda c: c in _IBTRACS_COLUMNS,
        dtype=str,
        keep_default_na=False,
        low_memory=False,
    )
    return df


def _homogenize_wind_1min_kt(df: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    """Combina USA_WIND (1-min) con respaldo WMO_WIND convertido a 1-min según agencia."""
    usa_w = _to_numeric_clean(df["USA_WIND"], min_valid=1.0, max_valid=250.0) if "USA_WIND" in df else pd.Series(np.nan, index=df.index)
    wmo_w = _to_numeric_clean(df["WMO_WIND"], min_valid=1.0, max_valid=250.0) if "WMO_WIND" in df else pd.Series(np.nan, index=df.index)
    agency = (
        df["WMO_AGENCY"].astype(str).str.strip().str.lower()
        if "WMO_AGENCY" in df
        else pd.Series("", index=df.index)
    )

    # Por defecto en cuencas no-US, WMO reporta en 10 min (divisor 0.88)
    divisors = agency.map(_AGENCY_TO_1MIN_DIVISOR).fillna(WMO_10MIN_TO_1MIN_RATIO)
    wmo_as_1min = wmo_w / divisors

    wind_1min_kt = usa_w.where(usa_w.notna(), wmo_as_1min)
    wind_source = pd.Series("NONE", index=df.index, dtype=object)
    wind_source = wind_source.mask(usa_w.notna(), "USA_1MIN")
    wmo_used = usa_w.isna() & wmo_as_1min.notna()
    wind_source = wind_source.mask(
        wmo_used,
        "WMO:" + agency.where(agency != "", "unknown"),
    )
    return wind_1min_kt, wind_source


def load_ibtracs_for_site(
    csv_paths: list[Path] | Path,
    cfg: CycloneConfig,
    *,
    buffer_extra_km: float = 150.0,
) -> IBTrACSDataset:
    """Carga, limpia, homogeneiza y filtra trayectorias IBTrACS alrededor del sitio."""
    paths = [csv_paths] if isinstance(csv_paths, (str, Path)) else list(csv_paths)
    frames = [_read_single_ibtracs_csv(Path(p)) for p in paths]
    raw = pd.concat(frames, ignore_index=True)

    # Deduplicar si se cargaron 2 cuencas adyacentes (ej. NA + EP cerca del Istmo)
    raw["SID"] = raw["SID"].astype(str).str.strip()
    raw["ISO_TIME"] = raw["ISO_TIME"].astype(str).str.strip()
    raw = raw.drop_duplicates(subset=["SID", "ISO_TIME"], keep="first").reset_index(drop=True)

    # Coordenadas y tiempo
    lat = _to_numeric_clean(raw["LAT"], min_valid=-90.0, max_valid=90.0)
    lon = _to_numeric_clean(raw["LON"], min_valid=-360.0, max_valid=360.0)
    lon = ((lon + 180.0) % 360.0) - 180.0  # Normalizar [-180, 180]
    season = _to_numeric_clean(raw["SEASON"], min_valid=1840, max_valid=2100)
    iso_time = pd.to_datetime(raw["ISO_TIME"], format="mixed", utc=True, errors="coerce")

    valid_geo = lat.notna() & lon.notna() & iso_time.notna() & season.notna()
    raw = raw.loc[valid_geo].copy()
    raw["lat"] = lat.loc[valid_geo].to_numpy(dtype=float)
    raw["lon"] = lon.loc[valid_geo].to_numpy(dtype=float)
    raw["season"] = season.loc[valid_geo].astype(int).to_numpy()
    raw["iso_time"] = iso_time.loc[valid_geo]

    # Ventana temporal configurada
    start_year = int(cfg.data.get("start_year", 1980))
    end_year = cfg.data.get("end_year")
    max_avail_year = int(raw["season"].max()) if not raw.empty else start_year
    eff_end_year = int(end_year) if end_year is not None else max_avail_year
    raw = raw[(raw["season"] >= start_year) & (raw["season"] <= eff_end_year)].copy()

    n_total_storms = int(raw["SID"].nunique())
    if raw.empty:
        return IBTrACSDataset(
            tracks=pd.DataFrame(),
            storms_summary=pd.DataFrame(),
            metadata={
                "source_files": [Path(p).name for p in paths],
                "start_year": start_year,
                "end_year": eff_end_year,
                "n_years": max(1, eff_end_year - start_year + 1),
                "n_total_storms_in_period": 0,
                "n_storms_in_buffer": 0,
                "n_storms_in_primary_radius": 0,
                "basins_present": [],
            },
        )

    # Filtro espacial preliminar (con holgura para no cortar trayectorias al interpolar en Fase 2)
    search_radius_km = cfg.max_search_radius_km + float(buffer_extra_km)
    raw["dist_km"] = haversine_km(cfg.lat, cfg.lon, raw["lat"].to_numpy(), raw["lon"].to_numpy())

    # Opcional: filtrar naturaleza no tropical al evaluar cercanía
    raw["nature"] = raw["NATURE"].astype(str).str.strip().str.upper()
    include_et = bool(cfg.data.get("include_extratropical", False))
    if not include_et:
        near_mask = (raw["dist_km"] <= search_radius_km) & (~raw["nature"].isin(_EXCLUDED_NATURES_TROPICAL_ONLY))
    else:
        near_mask = raw["dist_km"] <= search_radius_km

    candidate_sids = raw.loc[near_mask, "SID"].unique()
    sub = raw[raw["SID"].isin(candidate_sids)].copy()

    if not include_et:
        sub = sub[~sub["nature"].isin(_EXCLUDED_NATURES_TROPICAL_ONLY)].copy()

    # Homogeneización de vientos, presión y radios
    wind_1min_kt, wind_source = _homogenize_wind_1min_kt(sub)
    sub["wind_1min_kt"] = wind_1min_kt
    sub["wind_1min_ms"] = wind_1min_kt * KT_TO_MS
    sub["wind_10min_kt"] = wind_1min_kt * WMO_10MIN_TO_1MIN_RATIO
    sub["wind_10min_ms"] = sub["wind_10min_kt"] * KT_TO_MS
    sub["wind_source"] = wind_source

    usa_p = _to_numeric_clean(sub["USA_PRES"], min_valid=850.0, max_valid=1030.0) if "USA_PRES" in sub else pd.Series(np.nan, index=sub.index)
    wmo_p = _to_numeric_clean(sub["WMO_PRES"], min_valid=850.0, max_valid=1030.0) if "WMO_PRES" in sub else pd.Series(np.nan, index=sub.index)
    sub["pres_hpa"] = usa_p.where(usa_p.notna(), wmo_p)

    sub["rmw_km"] = (
        _to_numeric_clean(sub["USA_RMW"], min_valid=1.0, max_valid=300.0) * NM_TO_KM
        if "USA_RMW" in sub
        else np.nan
    )
    sub["roci_km"] = (
        _to_numeric_clean(sub["USA_ROCI"], min_valid=5.0, max_valid=1000.0) * NM_TO_KM
        if "USA_ROCI" in sub
        else np.nan
    )
    sub["poci_hpa"] = (
        _to_numeric_clean(sub["USA_POCI"], min_valid=980.0, max_valid=1040.0)
        if "USA_POCI" in sub
        else np.nan
    )
    sub["r34_km"] = _mean_quadrant_radius_km(sub, "USA_R34")
    sub["r50_km"] = _mean_quadrant_radius_km(sub, "USA_R50")
    sub["r64_km"] = _mean_quadrant_radius_km(sub, "USA_R64")

    sub["storm_speed_kt"] = (
        _to_numeric_clean(sub["STORM_SPEED"], min_valid=0.0, max_valid=120.0)
        if "STORM_SPEED" in sub
        else np.nan
    )
    sub["storm_speed_ms"] = sub["storm_speed_kt"] * KT_TO_MS
    sub["storm_dir_deg"] = (
        _to_numeric_clean(sub["STORM_DIR"], min_valid=0.0, max_valid=360.0)
        if "STORM_DIR" in sub
        else np.nan
    )
    sub["dist2land_km"] = (
        _to_numeric_clean(sub["DIST2LAND"], min_valid=0.0)
        if "DIST2LAND" in sub
        else np.nan
    )

    sub["basin"] = sub["BASIN"].astype(str).str.strip().str.upper()
    sub["subbasin"] = sub["SUBBASIN"].astype(str).str.strip().str.upper() if "SUBBASIN" in sub else ""
    sub["name"] = (
        sub["NAME"].astype(str).str.strip().str.upper().replace({"": "UNNAMED", "NOT_NAMED": "UNNAMED"})
    )
    sub["category"] = classify_saffir_simpson(sub["wind_1min_kt"]).to_numpy()

    # Filtrar tormentas que nunca alcancen min_wind_kt dentro de su ciclo (ej. < 34 kt)
    min_wind_kt = float(cfg.data.get("min_wind_kt", 34.0))
    if min_wind_kt > 0.0 and not sub.empty:
        peak_by_sid = sub.groupby("SID")["wind_1min_kt"].max()
        keep_sids = peak_by_sid[peak_by_sid >= min_wind_kt].index
        sub = sub[sub["SID"].isin(keep_sids)].copy()

    # Seleccionar columnas limpias ordenadas
    clean_cols = [
        "SID", "season", "basin", "subbasin", "name", "iso_time", "nature",
        "lat", "lon", "dist_km", "wind_1min_kt", "wind_1min_ms",
        "wind_10min_kt", "wind_10min_ms", "wind_source", "category",
        "pres_hpa", "rmw_km", "roci_km", "poci_hpa",
        "r34_km", "r50_km", "r64_km",
        "storm_speed_kt", "storm_speed_ms", "storm_dir_deg", "dist2land_km",
    ]
    tracks = (
        sub[clean_cols]
        .rename(columns={"SID": "sid"})
        .sort_values(["sid", "iso_time"])
        .reset_index(drop=True)
    )

    # Resumen por tormenta (útil para auditoría rápida y pruebas de Fase 1)
    primary_r = cfg.primary_radius_km
    summary_rows: list[dict[str, Any]] = []
    for sid, grp in tracks.groupby("sid", sort=False):
        idx_cpa = grp["dist_km"].idxmin()
        cpa_row = grp.loc[idx_cpa]
        near_grp = grp[grp["dist_km"] <= primary_r]
        max_w_global = float(grp["wind_1min_kt"].max()) if grp["wind_1min_kt"].notna().any() else np.nan
        max_w_near = float(near_grp["wind_1min_kt"].max()) if (not near_grp.empty and near_grp["wind_1min_kt"].notna().any()) else np.nan
        min_p_near = float(near_grp["pres_hpa"].min()) if (not near_grp.empty and near_grp["pres_hpa"].notna().any()) else np.nan

        summary_rows.append(
            {
                "sid": sid,
                "season": int(grp["season"].iloc[0]),
                "basin": str(grp["basin"].iloc[0]),
                "name": str(grp["name"].iloc[0]),
                "cpa_time_utc": cpa_row["iso_time"],
                "cpa_dist_km": round(float(cpa_row["dist_km"]), 2),
                "cpa_wind_1min_kt": round(float(cpa_row["wind_1min_kt"]), 1) if pd.notna(cpa_row["wind_1min_kt"]) else np.nan,
                "max_wind_near_kt": round(max_w_near, 1) if np.isfinite(max_w_near) else np.nan,
                "max_wind_global_kt": round(max_w_global, 1) if np.isfinite(max_w_global) else np.nan,
                "min_pres_near_hpa": round(min_p_near, 1) if np.isfinite(min_p_near) else np.nan,
                "category_near": classify_saffir_simpson(max_w_near) if np.isfinite(max_w_near) else "OUT",
                "in_primary_radius": bool(cpa_row["dist_km"] <= primary_r),
            }
        )

    storms_summary = (
        pd.DataFrame(summary_rows)
        .sort_values(["cpa_dist_km", "max_wind_near_kt"], ascending=[True, False])
        .reset_index(drop=True)
        if summary_rows
        else pd.DataFrame()
    )

    n_primary = int(storms_summary["in_primary_radius"].sum()) if not storms_summary.empty else 0
    basins_present = sorted(tracks["basin"].dropna().unique().tolist()) if not tracks.empty else []

    metadata: dict[str, Any] = {
        "source": "NOAA IBTrACS v04r01",
        "source_files": [Path(p).name for p in paths],
        "dataset_scope": cfg.data.get("dataset_scope"),
        "start_year": start_year,
        "end_year": eff_end_year,
        "n_years": max(1, eff_end_year - start_year + 1),
        "search_radius_km": search_radius_km,
        "primary_radius_km": primary_r,
        "min_wind_kt": min_wind_kt,
        "include_extratropical": include_et,
        "n_total_storms_in_period": n_total_storms,
        "n_storms_in_buffer": int(tracks["sid"].nunique()),
        "n_storms_in_primary_radius": n_primary,
        "basins_present": basins_present,
        "wind_standardization": "1-min sustained prioritized (USA_WIND); WMO fallback converted via Harper et al. (2010) factors; 10-min = 0.88 * 1-min.",
    }

    logger.info(
        "IBTrACS cargado (%d-%d): %d tormentas en buffer (<=%.0f km), %d dentro de %.0f km | cuencas=%s",
        start_year,
        eff_end_year,
        metadata["n_storms_in_buffer"],
        search_radius_km,
        n_primary,
        primary_r,
        basins_present,
    )
    return IBTrACSDataset(tracks=tracks, storms_summary=storms_summary, metadata=metadata)