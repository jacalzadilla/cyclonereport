"""Interpolación fina de trayectorias (15 min), distancia mínima CPA, rumbo, velocidad Vf y cuadrante."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from cyclonereport.config import CycloneConfig
from cyclonereport.loaders import (
    IBTrACSDataset,
    KT_TO_MS,
    WMO_10MIN_TO_1MIN_RATIO,
    classify_saffir_simpson,
    haversine_km,
)

SECTORS_16 = (
    "N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
    "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW",
)


@dataclass
class StormTrackAnalysis:
    """Trayectoria interpolada y geometría respecto al sitio para un ciclón."""

    sid: str
    season: int
    basin: str
    name: str
    track_interp: pd.DataFrame
    cpa_time_utc: pd.Timestamp
    cpa_dist_km: float
    cpa_lat: float
    cpa_lon: float
    cpa_wind_1min_kt: float
    cpa_pres_hpa: float
    cpa_vf_ms: float
    cpa_heading_deg: float
    cpa_bearing_to_site_deg: float
    cpa_relative_angle_deg: float
    quadrant: str               # right_front | right_rear | left_front | left_rear
    side: str                   # dangerous | navigable
    approach_from_deg: float    # Dirección DESDE la cual llega el ciclón (0=N, 90=E, 180=S, 270=W)
    approach_sector: str        # 16 sectores
    max_wind_in_primary_kt: float
    min_pres_in_primary_hpa: float
    category_in_primary: str
    min_dist_radii_hit: dict[str, bool]


def initial_bearing_deg(
    lat1: float | np.ndarray,
    lon1: float | np.ndarray,
    lat2: float | np.ndarray,
    lon2: float | np.ndarray,
) -> np.ndarray:
    """Azimut geodésico inicial (0-360°, horario desde el Norte) de punto 1 a punto 2."""
    phi1 = np.radians(lat1)
    phi2 = np.radians(lat2)
    dlam = np.radians(np.asarray(lon2) - np.asarray(lon1))
    y = np.sin(dlam) * np.cos(phi2)
    x = np.cos(phi1) * np.sin(phi2) - np.sin(phi1) * np.cos(phi2) * np.cos(dlam)
    return (np.degrees(np.arctan2(y, x)) + 360.0) % 360.0


def azimuth_to_sector16(deg: float) -> str:
    """Convierte un azimut en grados [0, 360) al sector cardinal de 16 rumbos."""
    if not np.isfinite(deg):
        return "UNK"
    idx = int(((deg % 360.0) + 11.25) // 22.5) % 16
    return SECTORS_16[idx]


def classify_quadrant_and_side(
    relative_angle_deg: float,
    storm_lat: float,
) -> tuple[str, str]:
    """Determina cuadrante relativo a la trayectoria y lado peligroso/navegable (HN y HS).

    relative_angle_deg = wrap(bearing_storm_to_site - heading) en [-180, 180):
      > 0: lado derecho de la trayectoria (peligroso en HN, navegable en HS)
      < 0: lado izquierdo de la trayectoria (navegable en HN, peligroso en HS)
    """
    if not np.isfinite(relative_angle_deg):
        return "unknown", "unknown"

    if 0.0 <= relative_angle_deg <= 90.0:
        quad = "right_front"
    elif 90.0 < relative_angle_deg <= 180.0:
        quad = "right_rear"
    elif -90.0 <= relative_angle_deg < 0.0:
        quad = "left_front"
    else:
        quad = "left_rear"

    is_nh = storm_lat >= 0.0
    is_right = relative_angle_deg >= 0.0
    side = "dangerous" if (is_nh == is_right) else "navigable"
    return quad, side


def _unwrap_longitudes(lons: np.ndarray) -> np.ndarray:
    """Desenvuelve longitudes para interpolar sin saltos al cruzar el meridiano ±180°."""
    return np.degrees(np.unwrap(np.radians(lons)))


def _wrap_longitudes(lons: np.ndarray) -> np.ndarray:
    return ((lons + 180.0) % 360.0) - 180.0


def _interp_numeric(t_src: np.ndarray, y_src: np.ndarray, t_dst: np.ndarray) -> np.ndarray:
    valid = np.isfinite(y_src)
    n_valid = int(np.sum(valid))
    if n_valid == 0:
        return np.full(t_dst.shape, np.nan, dtype=float)
    if n_valid == 1:
        return np.full(t_dst.shape, float(y_src[valid][0]), dtype=float)
    return np.interp(t_dst, t_src[valid], y_src[valid], left=np.nan, right=np.nan)


def interpolate_single_track(
    grp: pd.DataFrame,
    site_lat: float,
    site_lon: float,
    step_minutes: int = 15,
) -> pd.DataFrame:
    """Interpola una trayectoria individual a paso constante y calcula geometría instantánea."""
    g = grp.sort_values("iso_time").drop_duplicates(subset=["iso_time"]).reset_index(drop=True)
    times = pd.to_datetime(g["iso_time"], utc=True)

    if len(g) == 1:
        out = pd.DataFrame(
            {
                "iso_time": times,
                "lat": g["lat"].to_numpy(dtype=float),
                "lon": g["lon"].to_numpy(dtype=float),
                "wind_1min_kt": g["wind_1min_kt"].to_numpy(dtype=float),
                "pres_hpa": g["pres_hpa"].to_numpy(dtype=float),
                "rmw_km": g["rmw_km"].to_numpy(dtype=float),
                "poci_hpa": g["poci_hpa"].to_numpy(dtype=float),
                "r34_km": g["r34_km"].to_numpy(dtype=float),
                "vf_ms": g["storm_speed_ms"].fillna(0.0).to_numpy(dtype=float),
                "heading_deg": g["storm_dir_deg"].fillna(0.0).to_numpy(dtype=float),
            }
        )
    else:
        t_start = times.iloc[0]
        t_end = times.iloc[-1]
        t_grid = pd.date_range(start=t_start, end=t_end, freq=f"{int(step_minutes)}min", tz="UTC")
        if t_grid[-1] < t_end:
            t_grid = t_grid.append(pd.DatetimeIndex([t_end]))

        t_src_s = (times - t_start).dt.total_seconds().to_numpy(dtype=float)
        t_dst_s = (t_grid - t_start).total_seconds().to_numpy(dtype=float)

        lat_interp = np.interp(t_dst_s, t_src_s, g["lat"].to_numpy(dtype=float))
        lon_unwrapped = _unwrap_longitudes(g["lon"].to_numpy(dtype=float))
        lon_interp = _wrap_longitudes(np.interp(t_dst_s, t_src_s, lon_unwrapped))

        # Velocidad y rumbo de traslación con diferencias centrales sobre la malla fina
        n_pts = len(t_grid)
        vf_ms = np.zeros(n_pts, dtype=float)
        heading_deg = np.zeros(n_pts, dtype=float)
        if n_pts >= 2:
            # Diferencia hacia adelante/atrás en extremos y central en interior
            i_prev = np.clip(np.arange(n_pts) - 1, 0, n_pts - 2)
            i_next = np.clip(np.arange(n_pts) + 1, 1, n_pts - 1)
            dt_s = np.maximum(t_dst_s[i_next] - t_dst_s[i_prev], 1.0)
            seg_km = haversine_km(
                lat_interp[i_prev], lon_interp[i_prev],
                lat_interp[i_next], lon_interp[i_next],
            )
            vf_ms = (seg_km * 1000.0) / dt_s
            heading_deg = initial_bearing_deg(
                lat_interp[i_prev], lon_interp[i_prev],
                lat_interp[i_next], lon_interp[i_next],
            )
            # Evitar rumbos ruidosos cuando el ciclón está casi estacionario (< 0.5 m/s)
            slow = vf_ms < 0.5
            if np.any(slow) and "storm_dir_deg" in g.columns:
                fallback_dir = _interp_numeric(t_src_s, g["storm_dir_deg"].to_numpy(dtype=float), t_dst_s)
                heading_deg = np.where(slow & np.isfinite(fallback_dir), fallback_dir, heading_deg)

        out = pd.DataFrame(
            {
                "iso_time": t_grid,
                "lat": lat_interp,
                "lon": lon_interp,
                "wind_1min_kt": _interp_numeric(t_src_s, g["wind_1min_kt"].to_numpy(dtype=float), t_dst_s),
                "pres_hpa": _interp_numeric(t_src_s, g["pres_hpa"].to_numpy(dtype=float), t_dst_s),
                "rmw_km": _interp_numeric(t_src_s, g["rmw_km"].to_numpy(dtype=float), t_dst_s),
                "poci_hpa": _interp_numeric(t_src_s, g["poci_hpa"].to_numpy(dtype=float), t_dst_s),
                "r34_km": _interp_numeric(t_src_s, g["r34_km"].to_numpy(dtype=float), t_dst_s),
                "vf_ms": vf_ms,
                "heading_deg": heading_deg,
            }
        )

    out["wind_1min_ms"] = out["wind_1min_kt"] * KT_TO_MS
    out["wind_10min_ms"] = out["wind_1min_ms"] * WMO_10MIN_TO_1MIN_RATIO
    out["dist_km"] = haversine_km(
        out["lat"].to_numpy(), out["lon"].to_numpy(), site_lat, site_lon
    )
    out["bearing_to_site_deg"] = initial_bearing_deg(
        out["lat"].to_numpy(), out["lon"].to_numpy(), site_lat, site_lon
    )
    rel = ((out["bearing_to_site_deg"] - out["heading_deg"] + 180.0) % 360.0) - 180.0
    out["relative_angle_deg"] = rel
    return out


def analyze_all_tracks(
    dataset: IBTrACSDataset,
    cfg: CycloneConfig,
) -> list[StormTrackAnalysis]:
    """Interpola todas las tormentas filtradas y extrae geometría exacta de aproximación."""
    if dataset.tracks.empty:
        return []

    step_min = int(cfg.analysis.get("track_interp_minutes", 15))
    primary_r = cfg.primary_radius_km
    radii_km = cfg.radii_km
    max_keep_r = cfg.max_search_radius_km
    min_wind_kt = float(cfg.data.get("min_wind_kt", 34.0))

    results: list[StormTrackAnalysis] = []

    for sid, grp in dataset.tracks.groupby("sid", sort=False):
        interp = interpolate_single_track(
            grp=grp,
            site_lat=cfg.lat,
            site_lon=cfg.lon,
            step_minutes=step_min,
        )
        idx_cpa = int(interp["dist_km"].idxmin())
        cpa = interp.loc[idx_cpa]
        cpa_dist = float(cpa["dist_km"])

        if cpa_dist > max_keep_r:
            continue

        near_primary = interp[interp["dist_km"] <= primary_r]
        if not near_primary.empty and near_primary["wind_1min_kt"].notna().any():
            max_w_primary = float(near_primary["wind_1min_kt"].max())
            min_p_primary = (
                float(near_primary["pres_hpa"].min())
                if near_primary["pres_hpa"].notna().any()
                else np.nan
            )
            cat_primary = str(classify_saffir_simpson(max_w_primary))
        else:
            max_w_primary = np.nan
            min_p_primary = np.nan
            cat_primary = "OUT"

        # Exigir intensidad mínima dentro del radio máximo analizado (descarta remanentes débiles)
        near_max = interp[interp["dist_km"] <= max_keep_r]
        peak_in_domain = (
            float(near_max["wind_1min_kt"].max())
            if not near_max.empty and near_max["wind_1min_kt"].notna().any()
            else np.nan
        )
        if min_wind_kt > 0.0 and (not np.isfinite(peak_in_domain) or peak_in_domain < min_wind_kt):
            continue

        # Rumbo desde el cual se aproxima el ciclón (heading + 180° = dirección de procedencia)
        cpa_heading = float(cpa["heading_deg"])
        approach_from = (cpa_heading + 180.0) % 360.0
        approach_sec = azimuth_to_sector16(approach_from)
        quad, side = classify_quadrant_and_side(
            float(cpa["relative_angle_deg"]), float(cpa["lat"])
        )

        # Cuenca predominante en el punto de máxima aproximación
        nearest_raw_idx = (grp["iso_time"] - cpa["iso_time"]).abs().idxmin()
        cpa_basin = str(grp.loc[nearest_raw_idx, "basin"])

        radii_hits = {
            f"{int(r) if float(r).is_integer() else r}": bool(cpa_dist <= float(r))
            for r in radii_km
        }

        results.append(
            StormTrackAnalysis(
                sid=str(sid),
                season=int(grp["season"].iloc[0]),
                basin=cpa_basin,
                name=str(grp["name"].iloc[0]),
                track_interp=interp,
                cpa_time_utc=pd.Timestamp(cpa["iso_time"]),
                cpa_dist_km=round(cpa_dist, 2),
                cpa_lat=round(float(cpa["lat"]), 4),
                cpa_lon=round(float(cpa["lon"]), 4),
                cpa_wind_1min_kt=round(float(cpa["wind_1min_kt"]), 1)
                if np.isfinite(cpa["wind_1min_kt"])
                else np.nan,
                cpa_pres_hpa=round(float(cpa["pres_hpa"]), 1)
                if np.isfinite(cpa["pres_hpa"])
                else np.nan,
                cpa_vf_ms=round(float(cpa["vf_ms"]), 2),
                cpa_heading_deg=round(cpa_heading, 1),
                cpa_bearing_to_site_deg=round(float(cpa["bearing_to_site_deg"]), 1),
                cpa_relative_angle_deg=round(float(cpa["relative_angle_deg"]), 1),
                quadrant=quad,
                side=side,
                approach_from_deg=round(approach_from, 1),
                approach_sector=approach_sec,
                max_wind_in_primary_kt=round(max_w_primary, 1)
                if np.isfinite(max_w_primary)
                else np.nan,
                min_pres_in_primary_hpa=round(min_p_primary, 1)
                if np.isfinite(min_p_primary)
                else np.nan,
                category_in_primary=cat_primary,
                min_dist_radii_hit=radii_hits,
            )
        )

    results.sort(key=lambda s: (s.cpa_dist_km, -(s.cpa_wind_1min_kt if np.isfinite(s.cpa_wind_1min_kt) else -1.0)))
    return results