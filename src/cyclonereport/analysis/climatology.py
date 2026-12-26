"""Conteos por radio y categoría Saffir-Simpson, tasas Poisson, probabilidad en vida útil y estacionalidad."""

from __future__ import annotations

from typing import Any

import numpy as np
from scipy import stats

from cyclonereport.analysis.track_geometry import SECTORS_16, StormTrackAnalysis
from cyclonereport.config import CycloneConfig

CATEGORY_ORDER = ("TD", "TS", "Cat 1", "Cat 2", "Cat 3", "Cat 4", "Cat 5")
THRESHOLD_GROUPS = (
    ("all_ts_plus", 34.0),      # >= Tormenta Tropical (34 kt)
    ("hurricane_cat1_plus", 64.0),  # >= Huracán Cat 1 (64 kt)
    ("major_cat3_plus", 96.0),  # >= Huracán Mayor Cat 3 (96 kt)
)


def _poisson_stats(count: int, n_years: int, lifespans: list[int]) -> dict[str, Any]:
    lam = float(count) / float(max(n_years, 1))
    p_annual = 1.0 - float(np.exp(-lam))
    tr_yr = round(1.0 / lam, 1) if lam > 0.0 else None
    p_life = {
        str(int(L)): round(100.0 * (1.0 - float(np.exp(-lam * float(L)))), 1)
        for L in lifespans
    }
    return {
        "count": int(count),
        "rate_per_year": round(lam, 4),
        "return_period_years": tr_yr,
        "annual_prob_pct": round(100.0 * p_annual, 1),
        "lifespan_prob_pct": p_life,
    }


def _theil_sen_slope(x: np.ndarray, y: np.ndarray) -> float:
    if len(x) < 3:
        return 0.0
    res = stats.theilslopes(y, x)
    return float(res.slope)


def compute_climatology(
    analyzed_tracks: list[StormTrackAnalysis],
    cfg: CycloneConfig,
    start_year: int,
    end_year: int,
) -> dict[str, Any]:
    """Calcula la climatología ciclónica completa alrededor de la coordenada objetivo."""
    n_years = max(1, int(end_year) - int(start_year) + 1)
    radii = cfg.radii_km
    primary_r = cfg.primary_radius_km
    lifespans = [int(L) for L in cfg.analysis.get("structure_lifespans", [25, 50, 100])]

    # 1. Matriz de conteos y tasas Poisson por radio concéntrico
    radii_summary: list[dict[str, Any]] = []
    for r_km in radii:
        r_f = float(r_km)
        storms_r = [st for st in analyzed_tracks if st.cpa_dist_km <= r_f]

        # Intensidad máxima alcanzada dentro de ESE radio específico
        max_winds_r: list[float] = []
        cat_counts = {c: 0 for c in CATEGORY_ORDER}
        for st in storms_r:
            sub_r = st.track_interp[st.track_interp["dist_km"] <= r_f]
            if not sub_r.empty and sub_r["wind_1min_kt"].notna().any():
                w_max = float(sub_r["wind_1min_kt"].max())
            else:
                w_max = st.cpa_wind_1min_kt
            if np.isfinite(w_max):
                max_winds_r.append(w_max)
                if w_max < 34.0:
                    cat_counts["TD"] += 1
                elif w_max < 64.0:
                    cat_counts["TS"] += 1
                elif w_max < 83.0:
                    cat_counts["Cat 1"] += 1
                elif w_max < 96.0:
                    cat_counts["Cat 2"] += 1
                elif w_max < 113.0:
                    cat_counts["Cat 3"] += 1
                elif w_max < 137.0:
                    cat_counts["Cat 4"] += 1
                else:
                    cat_counts["Cat 5"] += 1

        w_arr = np.asarray(max_winds_r, dtype=float)
        groups = {}
        for g_name, thr_kt in THRESHOLD_GROUPS:
            cnt = int(np.sum(w_arr >= thr_kt)) if w_arr.size else 0
            groups[g_name] = _poisson_stats(cnt, n_years, lifespans)

        radii_summary.append(
            {
                "radius_km": int(r_f) if r_f.is_integer() else r_f,
                "total_storms": len(storms_r),
                "category_counts": cat_counts,
                "groups": groups,
            }
        )

    # 2. Subconjunto dentro del radio principal (para estacionalidad, rosas y tendencias)
    primary_storms = [st for st in analyzed_tracks if st.cpa_dist_km <= primary_r]

    # Estacionalidad mensual (1..12) y quincenal (1..24)
    monthly_all = {str(m): 0 for m in range(1, 13)}
    monthly_hurr = {str(m): 0 for m in range(1, 13)}
    monthly_major = {str(m): 0 for m in range(1, 13)}
    biweekly_all = {str(b): 0 for b in range(1, 25)}
    biweekly_hurr = {str(b): 0 for b in range(1, 25)}

    for st in primary_storms:
        m = int(st.cpa_time_utc.month)
        d = int(st.cpa_time_utc.day)
        bw = (m - 1) * 2 + (1 if d <= 15 else 2)
        w = st.max_wind_in_primary_kt
        monthly_all[str(m)] += 1
        biweekly_all[str(bw)] += 1
        if np.isfinite(w) and w >= 64.0:
            monthly_hurr[str(m)] += 1
            biweekly_hurr[str(bw)] += 1
        if np.isfinite(w) and w >= 96.0:
            monthly_major[str(m)] += 1

    # Mes pico de actividad
    peak_month = max(range(1, 13), key=lambda m: monthly_all[str(m)]) if primary_storms else None

    # 3. Serie anual y prueba de tendencia (Kendall tau + Theil-Sen)
    years = np.arange(start_year, end_year + 1, dtype=int)
    annual_all = {int(y): 0 for y in years}
    annual_hurr = {int(y): 0 for y in years}
    for st in primary_storms:
        y = int(st.season)
        if y in annual_all:
            annual_all[y] += 1
            if np.isfinite(st.max_wind_in_primary_kt) and st.max_wind_in_primary_kt >= 64.0:
                annual_hurr[y] += 1

    y_counts = np.array([annual_all[int(y)] for y in years], dtype=float)
    if len(years) >= 5 and np.std(y_counts) > 0:
        tau, p_val = stats.kendalltau(years, y_counts)
        slope_decade = _theil_sen_slope(years.astype(float), y_counts) * 10.0
        if p_val < 0.05:
            trend_label = "increasing" if tau > 0 else "decreasing"
        else:
            trend_label = "no_significant_trend"
    else:
        tau, p_val, slope_decade, trend_label = 0.0, 1.0, 0.0, "insufficient_data"

    # Conteo por década
    decades: dict[str, dict[str, int]] = {}
    for y in years:
        dec_label = f"{(int(y) // 10) * 10}s"
        if dec_label not in decades:
            decades[dec_label] = {"all": 0, "hurricanes": 0, "years_covered": 0}
        decades[dec_label]["all"] += annual_all[int(y)]
        decades[dec_label]["hurricanes"] += annual_hurr[int(y)]
        decades[dec_label]["years_covered"] += 1

    # 4. Rosa de aproximación (16 sectores: desde dónde se acercan los ciclones)
    rose_counts = {sec: {"all": 0, "hurricanes": 0, "major": 0} for sec in SECTORS_16}
    for st in primary_storms:
        sec = st.approach_sector
        if sec not in rose_counts:
            continue
        rose_counts[sec]["all"] += 1
        w = st.max_wind_in_primary_kt
        if np.isfinite(w) and w >= 64.0:
            rose_counts[sec]["hurricanes"] += 1
        if np.isfinite(w) and w >= 96.0:
            rose_counts[sec]["major"] += 1

    n_prim = len(primary_storms)
    approach_rose = [
        {
            "sector": sec,
            "count_all": rose_counts[sec]["all"],
            "pct_all": round(100.0 * rose_counts[sec]["all"] / n_prim, 1) if n_prim else 0.0,
            "count_hurricanes": rose_counts[sec]["hurricanes"],
            "count_major": rose_counts[sec]["major"],
        }
        for sec in SECTORS_16
    ]
    dominant_sector = (
        max(SECTORS_16, key=lambda s: rose_counts[s]["all"]) if n_prim > 0 else None
    )

    # 5. Estadísticas cinemáticas y de cuadrante dentro del radio principal
    vf_vals = np.array([st.cpa_vf_ms for st in primary_storms if np.isfinite(st.cpa_vf_ms)], dtype=float)
    pres_vals = np.array(
        [st.min_pres_in_primary_hpa for st in primary_storms if np.isfinite(st.min_pres_in_primary_hpa)],
        dtype=float,
    )
    n_dangerous = sum(1 for st in primary_storms if st.side == "dangerous")
    n_navigable = sum(1 for st in primary_storms if st.side == "navigable")
    basins_primary = sorted({st.basin for st in primary_storms})

    def _stats_dict(arr: np.ndarray) -> dict[str, float | None]:
        if arr.size == 0:
            return {"mean": None, "median": None, "p10": None, "p90": None, "min": None, "max": None}
        return {
            "mean": round(float(np.mean(arr)), 2),
            "median": round(float(np.median(arr)), 2),
            "p10": round(float(np.percentile(arr, 10)), 2),
            "p90": round(float(np.percentile(arr, 90)), 2),
            "min": round(float(np.min(arr)), 2),
            "max": round(float(np.max(arr)), 2),
        }

    return {
        "period": {"start_year": int(start_year), "end_year": int(end_year), "n_years": n_years},
        "primary_radius_km": primary_r,
        "basins_in_primary_radius": basins_primary,
        "radii_matrix": radii_summary,
        "seasonality": {
            "monthly_all": monthly_all,
            "monthly_hurricanes": monthly_hurr,
            "monthly_major": monthly_major,
            "biweekly_all": biweekly_all,
            "biweekly_hurricanes": biweekly_hurr,
            "peak_month": peak_month,
        },
        "annual_series": {
            "years": [int(y) for y in years],
            "counts_all": [annual_all[int(y)] for y in years],
            "counts_hurricanes": [annual_hurr[int(y)] for y in years],
            "decades": decades,
            "trend": {
                "method": "Mann-Kendall + Theil-Sen",
                "kendall_tau": round(float(tau), 4),
                "p_value": round(float(p_val), 4),
                "slope_per_decade": round(float(slope_decade), 3),
                "label": trend_label,
            },
        },
        "approach_rose": approach_rose,
        "dominant_approach_sector": dominant_sector,
        "kinematics": {
            "forward_speed_ms": _stats_dict(vf_vals),
            "min_pressure_hpa": _stats_dict(pres_vals),
            "dangerous_side_count": n_dangerous,
            "navigable_side_count": n_navigable,
            "dangerous_side_pct": round(100.0 * n_dangerous / n_prim, 1) if n_prim else 0.0,
        },
    }