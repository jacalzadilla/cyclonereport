"""Catálogo Top N en sitio y parámetros de huracanes de diseño listos para modelación hidrodinámica."""

from __future__ import annotations

from typing import Any

import numpy as np

from cyclonereport.analysis.parametric import (
    StormSiteImpact,
    compute_holland_b,
    estimate_central_pressure_hpa,
    estimate_rmw_km,
    young_parametric_waves,
)
from cyclonereport.analysis.track_geometry import SECTORS_16
from cyclonereport.config import CycloneConfig
from cyclonereport.loaders import KT_TO_MS, WMO_10MIN_TO_1MIN_RATIO, classify_saffir_simpson


def build_top_storms_catalog(
    impacts: list[StormSiteImpact],
    n_years: int,
    top_n: int = 10,
) -> list[dict[str, Any]]:
    """Serializa los Top N ciclones más severos ordenados por viento reconstruido en el sitio."""
    catalog: list[dict[str, Any]] = []
    for rank, imp in enumerate(impacts[: int(top_n)], start=1):
        emp_tr = round(float(n_years + 1.0) / float(rank), 1)
        catalog.append(
            {
                "rank": rank,
                "sid": imp.sid,
                "season": imp.season,
                "basin": imp.basin,
                "name": imp.name,
                "peak_site_time_utc": imp.peak_site_time_utc.strftime("%Y-%m-%d %H:%M"),
                "cpa_time_utc": imp.cpa_time_utc.strftime("%Y-%m-%d %H:%M"),
                "cpa_dist_km": imp.cpa_dist_km,
                "dist_at_peak_km": imp.dist_at_peak_km,
                "quadrant": imp.quadrant,
                "side": imp.side,
                "approach_sector": imp.approach_sector,
                "heading_deg": imp.heading_deg,
                "vf_ms": imp.vf_ms,
                "storm_vmax_1min_kt": imp.storm_vmax_1min_kt,
                "storm_vmax_1min_ms": imp.storm_vmax_1min_ms,
                "storm_pmin_hpa": imp.storm_pmin_hpa,
                "storm_delta_p_hpa": imp.storm_delta_p_hpa,
                "storm_category": imp.storm_category,
                "rmw_km": imp.rmw_km,
                "rmw_estimated": imp.rmw_estimated,
                "pres_estimated": imp.pres_estimated,
                "holland_b": imp.holland_b,
                "site_wind_1min_ms": imp.site_wind_1min_ms,
                "site_wind_1min_kt": imp.site_wind_1min_kt,
                "site_wind_10min_ms": imp.site_wind_10min_ms,
                "site_wind_10min_kt": imp.site_wind_10min_kt,
                "site_wind_dir_from_deg": imp.site_wind_dir_from_deg,
                "site_category": imp.site_category,
                "site_pres_min_hpa": imp.site_pres_min_hpa,
                "site_delta_p_hpa": imp.site_delta_p_hpa,
                "site_ib_surge_m": imp.site_ib_surge_m,
                "young_hs_storm_max_m": imp.young_hs_storm_max_m,
                "young_tp_storm_max_s": imp.young_tp_storm_max_s,
                "young_hs_site_est_m": imp.young_hs_site_est_m,
                "hours_above_34kt": imp.hours_above_34kt,
                "hours_above_50kt": imp.hours_above_50kt,
                "hours_above_64kt": imp.hours_above_64kt,
                "empirical_return_period_years": emp_tr,
            }
        )
    return catalog


def build_design_storm_scenarios(
    impacts: list[StormSiteImpact],
    recurrence: dict[str, Any],
    climatology: dict[str, Any],
    cfg: CycloneConfig,
) -> list[dict[str, Any]]:
    """Genera escenarios de huracán de diseño (históricos clave + sintéticos Tr50/Tr100) para modelación."""
    scenarios: list[dict[str, Any]] = []
    ambient_p = float(cfg.analysis.get("ambient_pressure_hpa", 1013.25))
    b_method = str(cfg.analysis.get("holland_b_method", "vickery2000"))
    rmw_method = str(cfg.analysis.get("rmw_fallback_method", "willoughby2004"))

    # 1. Top 3 eventos históricos más severos en el sitio como casos base de calibración/validación
    for idx, imp in enumerate(impacts[:3], start=1):
        scenarios.append(
            {
                "scenario_id": f"HIST-{idx}",
                "type": "historical_benchmark",
                "label": f"{imp.name} ({imp.season})",
                "target_tr_years": None,
                "cpa_dist_km": imp.cpa_dist_km,
                "side": imp.side,
                "approach_sector": imp.approach_sector,
                "heading_deg": imp.heading_deg,
                "vf_ms": imp.vf_ms,
                "vmax_1min_kt": imp.storm_vmax_1min_kt,
                "site_u10_ms": imp.site_wind_10min_ms,
                "pmin_hpa": imp.storm_pmin_hpa,
                "delta_p_hpa": imp.storm_delta_p_hpa,
                "rmw_km": imp.rmw_km,
                "holland_b": imp.holland_b,
                "ib_surge_m": imp.site_ib_surge_m,
                "young_hs_m": imp.young_hs_site_est_m,
                "young_tp_s": imp.young_tp_storm_max_s,
                "category": imp.storm_category,
            }
        )

    # 2. Escenarios sintéticos de diseño (paso crítico a distancia r = Rmw por lado peligroso)
    master = recurrence.get("master_return_table") or []
    kin = climatology.get("kinematics") or {}
    vf_med = (kin.get("forward_speed_ms") or {}).get("median") or 5.0
    dom_sec = climatology.get("dominant_approach_sector") or "SE"
    sec_idx = SECTORS_16.index(dom_sec) if dom_sec in SECTORS_16 else 6
    approach_from_deg = sec_idx * 22.5
    heading_deg = (approach_from_deg + 180.0) % 360.0

    for target_tr in (50, 100):
        row = next((r for r in master if int(r["return_period"]) == target_tr), None)
        if not row or row.get("wind_10min_ms") is None:
            continue

        u10_target = float(row["wind_10min_ms"])
        v1_ms = u10_target / WMO_10MIN_TO_1MIN_RATIO
        v1_kt = v1_ms / KT_TO_MS
        rmw_est = float(estimate_rmw_km(np.array([v1_ms]), np.array([cfg.lat]), method=rmw_method)[0])
        pmin_est = float(estimate_central_pressure_hpa(np.array([v1_kt]), np.array([ambient_p]))[0])
        dp_est = max(ambient_p - pmin_est, 5.0)
        b_est = float(
            compute_holland_b(
                np.array([dp_est]),
                np.array([rmw_est]),
                np.array([cfg.lat]),
                np.array([v1_ms]),
                np.array([vf_med]),
                method=b_method,
            )[0]
        )
        ib_m = round((dp_est * 100.0) / (1025.0 * 9.80665), 2)
        hs_max, tp_max, hs_site = young_parametric_waves(
            vmax_10min_ms=u10_target,
            vf_ms=float(vf_med),
            rmw_km=rmw_est,
            site_wind_10min_ms=u10_target,
            dist_km=rmw_est,
        )

        scenarios.append(
            {
                "scenario_id": f"SYN-TR{target_tr}",
                "type": "synthetic_design",
                "label": f"Synthetic Tr={target_tr} yr",
                "target_tr_years": target_tr,
                "cpa_dist_km": round(rmw_est, 1),
                "side": "dangerous",
                "approach_sector": dom_sec,
                "heading_deg": round(heading_deg, 1),
                "vf_ms": round(float(vf_med), 2),
                "vmax_1min_kt": round(v1_kt, 1),
                "site_u10_ms": round(u10_target, 2),
                "pmin_hpa": round(pmin_est, 1),
                "delta_p_hpa": round(dp_est, 1),
                "rmw_km": round(rmw_est, 1),
                "holland_b": round(b_est, 2),
                "ib_surge_m": ib_m,
                "young_hs_m": hs_site,
                "young_tp_s": tp_max,
                "category": str(classify_saffir_simpson(v1_kt)),
            }
        )

    return scenarios