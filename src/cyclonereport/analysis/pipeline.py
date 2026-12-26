"""Orquestador del análisis ciclónico completo -> TCResult y serialización tc_results.json."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

from cyclonereport.analysis.climatology import compute_climatology
from cyclonereport.analysis.design_storms import (
    build_design_storm_scenarios,
    build_top_storms_catalog,
)
from cyclonereport.analysis.guardrails import evaluate_guardrails
from cyclonereport.analysis.parametric import (
    StormSiteImpact,
    evaluate_parametric_impacts,
    holland_site_wind_and_pressure,
)
from cyclonereport.analysis.recurrence import compute_site_recurrence
from cyclonereport.analysis.track_geometry import StormTrackAnalysis, analyze_all_tracks
from cyclonereport.config import CycloneConfig
from cyclonereport.loaders import IBTrACSDataset, WMO_10MIN_TO_1MIN_RATIO

logger = logging.getLogger(__name__)


@dataclass
class TCResult:
    """Resultado integral del pipeline de análisis de ciclones tropicales."""

    payload: dict[str, Any]
    analyzed_tracks: list[StormTrackAnalysis]
    impacts: list[StormSiteImpact]

    def to_dict(self) -> dict[str, Any]:
        return self.payload

    def save_json(self, output_path: str | Path) -> Path:
        dest = Path(output_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open("w", encoding="utf-8") as fh:
            json.dump(self.payload, fh, ensure_ascii=False, indent=2)
        return dest


def load_tc_results_json(json_path: str | Path) -> dict[str, Any]:
    """Carga un archivo tc_results.json previo para recompilación sin recalcular."""
    with Path(json_path).open("r", encoding="utf-8") as fh:
        return json.load(fh)


def _serialize_tracks_for_maps(
    analyzed_tracks: list[StormTrackAnalysis],
    impacts_by_sid: dict[str, StormSiteImpact],
    max_plot_radius_km: float,
) -> list[dict[str, Any]]:
    """Serializa trayectorias decimadas (cada 3 h) para mapas y exportación GeoJSON."""
    serialized: list[dict[str, Any]] = []
    for st in analyzed_tracks:
        if st.cpa_dist_km > max_plot_radius_km:
            continue
        df = st.track_interp
        # Decimar a ~1 punto cada 3 horas (12 pasos de 15 min) manteniendo inicio, fin y CPA
        step = max(1, int(round(180.0 / max(1.0, (df["iso_time"].iloc[1] - df["iso_time"].iloc[0]).total_seconds() / 60.0)))) if len(df) > 1 else 1
        idx_keep = set(range(0, len(df), step))
        idx_keep.add(len(df) - 1)
        idx_keep.add(int(df["dist_km"].idxmin()))
        sub = df.iloc[sorted(idx_keep)]

        imp = impacts_by_sid.get(st.sid)
        serialized.append(
            {
                "sid": st.sid,
                "season": st.season,
                "basin": st.basin,
                "name": st.name,
                "cpa_dist_km": st.cpa_dist_km,
                "cpa_time_utc": st.cpa_time_utc.strftime("%Y-%m-%d %H:%M"),
                "category_in_primary": st.category_in_primary,
                "max_wind_in_primary_kt": (
                    st.max_wind_in_primary_kt if np.isfinite(st.max_wind_in_primary_kt) else None
                ),
                "site_wind_10min_ms": imp.site_wind_10min_ms if imp else None,
                "site_wind_1min_kt": imp.site_wind_1min_kt if imp else None,
                "points": [
                    {
                        "t": ts.strftime("%Y-%m-%d %H:%M"),
                        "lat": round(float(la), 3),
                        "lon": round(float(lo), 3),
                        "w_kt": round(float(wk), 1) if np.isfinite(wk) else None,
                    }
                    for ts, la, lo, wk in zip(
                        sub["iso_time"], sub["lat"], sub["lon"], sub["wind_1min_kt"]
                    )
                ],
            }
        )
    return serialized


def _build_top_radial_profiles(
    impacts: list[StormSiteImpact],
    site_lat: float,
    ambient_p: float,
    top_k: int = 3,
) -> list[dict[str, Any]]:
    """Precalcula el perfil radial U10(r) en lado peligroso y navegable para el Top K."""
    radii_grid = np.linspace(5.0, 250.0, 100)
    profiles: list[dict[str, Any]] = []

    for imp in impacts[:top_k]:
        n = len(radii_grid)
        lat_arr = np.full(n, site_lat, dtype=float)
        vmax_arr = np.full(n, imp.storm_vmax_1min_ms, dtype=float)
        pc_arr = np.full(n, imp.storm_pmin_hpa, dtype=float)
        pn_arr = np.full(n, max(ambient_p, imp.storm_pmin_hpa + imp.storm_delta_p_hpa), dtype=float)
        rmw_arr = np.full(n, imp.rmw_km, dtype=float)
        b_arr = np.full(n, imp.holland_b, dtype=float)
        vf_arr = np.full(n, imp.vf_ms, dtype=float)
        head_arr = np.full(n, imp.heading_deg, dtype=float)

        # Azimut del lado peligroso (heading + 90° en HN, heading - 90° en HS)
        dang_shift = 90.0 if site_lat >= 0.0 else -90.0
        bear_dang = np.full(n, (imp.heading_deg + dang_shift) % 360.0, dtype=float)
        bear_navi = np.full(n, (imp.heading_deg - dang_shift) % 360.0, dtype=float)

        v1_dang, _, p_rad, _ = holland_site_wind_and_pressure(
            radii_grid, bear_dang, lat_arr, vmax_arr, pc_arr, pn_arr, rmw_arr, b_arr, vf_arr, head_arr
        )
        v1_navi, _, _, _ = holland_site_wind_and_pressure(
            radii_grid, bear_navi, lat_arr, vmax_arr, pc_arr, pn_arr, rmw_arr, b_arr, vf_arr, head_arr
        )

        profiles.append(
            {
                "sid": imp.sid,
                "label": f"{imp.name} ({imp.season})",
                "cpa_dist_km": imp.cpa_dist_km,
                "dist_at_peak_km": imp.dist_at_peak_km,
                "rmw_km": imp.rmw_km,
                "side": imp.side,
                "site_u10_ms": imp.site_wind_10min_ms,
                "r_km": [round(float(r), 1) for r in radii_grid],
                "u10_dangerous_ms": [round(float(v * WMO_10MIN_TO_1MIN_RATIO), 2) for v in v1_dang],
                "u10_navigable_ms": [round(float(v * WMO_10MIN_TO_1MIN_RATIO), 2) for v in v1_navi],
                "pres_hpa": [round(float(p), 1) for p in p_rad],
            }
        )
    return profiles


def run_cyclone_pipeline(
    dataset: IBTrACSDataset,
    cfg: CycloneConfig,
) -> TCResult:
    """Ejecuta el pipeline completo de análisis de ciclones tropicales y construye el JSON."""
    start_year = int(dataset.metadata.get("start_year", cfg.data.get("start_year", 1980)))
    raw_end_year = int(dataset.metadata.get("end_year", start_year))

    # En Hemisferio Norte, evitar inflar n_years si IBTrACS ya abrió el año siguiente para HS
    current_year = datetime.now(timezone.utc).year
    if cfg.data.get("end_year") is None and cfg.lat >= 0.0 and raw_end_year > current_year:
        end_year = current_year
    else:
        end_year = raw_end_year
    n_years = max(1, end_year - start_year + 1)

    logger.info("Interpolando trayectorias (paso=%d min)...", cfg.analysis.get("track_interp_minutes", 15))
    analyzed_tracks = analyze_all_tracks(dataset, cfg)

    logger.info("Evaluando campos paramétricos Holland/Young para %d tormentas...", len(analyzed_tracks))
    impacts, parametric_meta = evaluate_parametric_impacts(analyzed_tracks, cfg)

    logger.info("Calculando climatología, tasas Poisson y estacionalidad (%d-%d, %d años)...", start_year, end_year, n_years)
    climatology = compute_climatology(analyzed_tracks, cfg, start_year, end_year)

    logger.info("Ejecutando ajuste POT-GPD y bootstrap (%d réplicas)...", cfg.analysis.get("bootstrap_iterations", 1000))
    recurrence = compute_site_recurrence(impacts, cfg, n_years)

    top_n = int(cfg.analysis.get("top_n_storms", 10))
    top_storms = build_top_storms_catalog(impacts, n_years=n_years, top_n=top_n)
    design_storms = build_design_storm_scenarios(impacts, recurrence, climatology, cfg)
    guardrails = evaluate_guardrails(climatology, parametric_meta, recurrence, cfg)

    impacts_by_sid = {imp.sid: imp for imp in impacts}
    tracks_for_maps = _serialize_tracks_for_maps(
        analyzed_tracks,
        impacts_by_sid,
        max_plot_radius_km=max(cfg.radii_km),
    )
    radial_profiles = _build_top_radial_profiles(
        impacts,
        site_lat=cfg.lat,
        ambient_p=float(cfg.analysis.get("ambient_pressure_hpa", 1013.25)),
        top_k=3,
    )

    payload: dict[str, Any] = {
        "metadata": {
            "project_id": cfg.project_id,
            "site_name": cfg.site_name,
            "coordinates": {"lat": cfg.lat, "lon": cfg.lon},
            "hemisphere": "NH" if cfg.lat >= 0.0 else "SH",
            "language": cfg.language,
            "config_hash": cfg.config_hash,
            "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "data_source": dataset.metadata.get("source", "NOAA IBTrACS v04r01"),
            "source_files": dataset.metadata.get("source_files", []),
            "dataset_scope": dataset.metadata.get("dataset_scope"),
            "start_year": start_year,
            "end_year": end_year,
            "n_years": n_years,
            "basins_in_primary_radius": climatology["basins_in_primary_radius"],
            "radii_km": cfg.radii_km,
            "primary_radius_km": cfg.primary_radius_km,
            "parametric_radius_km": cfg.parametric_radius_km,
            "wind_standardization": dataset.metadata.get("wind_standardization"),
            "plotting": cfg.plotting,
            "branding": cfg.branding,
        },
        "climatology": climatology,
        "parametric": {
            "summary": parametric_meta,
            "top_radial_profiles": radial_profiles,
            "all_site_impacts": [
                {
                    "sid": x.sid,
                    "season": x.season,
                    "name": x.name,
                    "basin": x.basin,
                    "cpa_dist_km": x.cpa_dist_km,
                    "side": x.side,
                    "site_wind_10min_ms": x.site_wind_10min_ms,
                    "site_wind_1min_kt": x.site_wind_1min_kt,
                    "site_delta_p_hpa": x.site_delta_p_hpa,
                    "site_ib_surge_m": x.site_ib_surge_m,
                    "young_hs_site_est_m": x.young_hs_site_est_m,
                }
                for x in impacts
            ],
        },
        "recurrence": recurrence,
        "top_storms": top_storms,
        "design_storms": design_storms,
        "guardrails": guardrails,
        "tracks_for_maps": tracks_for_maps,
    }

    return TCResult(payload=payload, analyzed_tracks=analyzed_tracks, impacts=impacts)