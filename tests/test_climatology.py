"""Pruebas de interpolación de trayectorias, CPA, tasas Poisson y guardarraíles."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from cyclonereport.analysis.climatology import compute_climatology
from cyclonereport.analysis.guardrails import evaluate_guardrails, localize_alerts
from cyclonereport.analysis.recurrence import fit_site_variable_recurrence
from cyclonereport.analysis.track_geometry import (
    StormTrackAnalysis,
    classify_quadrant_and_side,
    interpolate_single_track,
)
from cyclonereport.config import load_config


def test_quadrant_and_side_inversion_between_hemispheres() -> None:
    assert classify_quadrant_and_side(45.0, 20.0) == ("right_front", "dangerous")
    assert classify_quadrant_and_side(-45.0, 20.0) == ("left_front", "navigable")
    assert classify_quadrant_and_side(45.0, -20.0) == ("right_front", "navigable")
    assert classify_quadrant_and_side(-45.0, -20.0) == ("left_front", "dangerous")


def test_track_interpolation_captures_exact_cpa_and_antimeridian() -> None:
    # 1) Dos puntos separados 6 h a ambos lados del sitio (20, -86): sin interpolar dist ~ 104 km
    grp = pd.DataFrame(
        {
            "iso_time": pd.to_datetime(["2020-09-01 00:00:00", "2020-09-01 06:00:00"], utc=True),
            "lat": [20.0, 20.0],
            "lon": [-87.0, -85.0],
            "wind_1min_kt": [90.0, 100.0],
            "pres_hpa": [970.0, 960.0],
            "rmw_km": [30.0, 28.0],
            "poci_hpa": [1013.0, 1013.0],
            "r34_km": [180.0, 190.0],
            "storm_speed_ms": [9.5, 9.5],
            "storm_dir_deg": [90.0, 90.0],
        }
    )
    interp = interpolate_single_track(grp, site_lat=20.0, site_lon=-86.0, step_minutes=15)
    assert len(interp) == 25
    assert float(interp["dist_km"].min()) < 2.0

    # 2) Cruce por el antimeridiano (+179 -> -179) pasando por (15.0, 180.0)
    grp_anti = grp.copy()
    grp_anti["lat"] = [15.0, 15.0]
    grp_anti["lon"] = [179.0, -179.0]
    interp_anti = interpolate_single_track(grp_anti, site_lat=15.0, site_lon=180.0, step_minutes=15)
    assert float(interp_anti["dist_km"].min()) < 5.0
    assert np.all(np.abs(interp_anti["lon"]) >= 178.5)


def test_poisson_climatology_and_recurrence_guardrails() -> None:
    cfg = load_config(
        overrides={
            "project": {"coordinates": {"lat": 21.0, "lon": -86.8}},
            "analysis": {"radii_km": [50, 100, 200], "primary_radius_km": 200},
        }
    )

    # Construir 4 tormentas sintéticas dentro de 200 km en 40 años (activa LOW_TC_ACTIVITY)
    tracks: list[StormTrackAnalysis] = []
    for i, (dist, w_kt, season) in enumerate([(30.0, 110.0, 1985), (80.0, 75.0, 1995), (150.0, 50.0, 2005), (190.0, 40.0, 2015)]):
        t_df = pd.DataFrame({"dist_km": [dist], "wind_1min_kt": [w_kt]})
        tracks.append(
            StormTrackAnalysis(
                sid=f"SIM-{i}",
                season=season,
                basin="NA",
                name=f"STORM{i}",
                track_interp=t_df,
                cpa_time_utc=pd.Timestamp(f"{season}-09-15 12:00:00", tz="UTC"),
                cpa_dist_km=dist,
                cpa_lat=21.0,
                cpa_lon=-86.8,
                cpa_wind_1min_kt=w_kt,
                cpa_pres_hpa=960.0,
                cpa_vf_ms=5.0,
                cpa_heading_deg=300.0,
                cpa_bearing_to_site_deg=30.0,
                cpa_relative_angle_deg=90.0,
                quadrant="right_front",
                side="dangerous",
                approach_from_deg=120.0,
                approach_sector="ESE",
                max_wind_in_primary_kt=w_kt,
                min_pres_in_primary_hpa=960.0,
                category_in_primary="Cat 3" if w_kt >= 96 else "TS",
                min_dist_radii_hit={"50": dist <= 50, "100": dist <= 100, "200": dist <= 200},
            )
        )

    clim = compute_climatology(tracks, cfg, start_year=1980, end_year=2019)
    row200 = next(r for r in clim["radii_matrix"] if r["radius_km"] == 200)
    assert row200["total_storms"] == 4
    lam_ts = row200["groups"]["all_ts_plus"]["rate_per_year"]
    assert lam_ts == pytest.approx(4.0 / 40.0, rel=1e-4)
    expected_p50 = round(100.0 * (1.0 - math.exp(-lam_ts * 50.0)), 1)
    assert row200["groups"]["all_ts_plus"]["lifespan_prob_pct"]["50"] == expected_p50

    # Muestra insuficiente bloquea POT-GPD y dispara alerta crítica
    rec_small = fit_site_variable_recurrence(
        np.array([15.0, 22.0, 30.0, 42.0]),
        n_years=40,
        return_periods=[10, 50, 100],
        min_storms=12,
        n_bootstrap=50,
    )
    assert rec_small["status"] == "insufficient_sample"

    gr = evaluate_guardrails(
        clim,
        {"pct_rmw_estimated": 50.0, "rmw_fallback_method": "willoughby2004"},
        {"wind_u10": rec_small},
        cfg,
    )
    codes = {a["code"] for a in gr["alerts"]}
    assert {"LOW_TC_ACTIVITY", "INSUFFICIENT_EVA_SAMPLE", "HIGH_RMW_ESTIMATION", "PARAMETRIC_MODEL_LIMITATION"} <= codes
    assert gr["n_critical"] >= 1

    # Localización de alertas a inglés y francés
    en_alerts = localize_alerts(gr["alerts"], "en")
    fr_alerts = localize_alerts(gr["alerts"], "fr")
    assert any("Low historical" in a["title"] for a in en_alerts)
    assert any("Faible activité" in a["title"] for a in fr_alerts)


def test_pot_gpd_recurrence_monotonic_on_synthetic_sample() -> None:
    rng = np.random.default_rng(123)
    # 35 picos realistas de U10 en 40 años
    u10_peaks = 12.0 + rng.exponential(scale=10.5, size=35)
    fit = fit_site_variable_recurrence(
        u10_peaks,
        n_years=40,
        return_periods=[10, 25, 50, 100],
        min_storms=12,
        n_bootstrap=100,
        random_seed=42,
    )
    assert fit["status"] == "fitted"
    vals = [fit["return_levels"][str(tr)]["value"] for tr in (10, 25, 50, 100)]
    assert all(v is not None for v in vals)
    assert vals[0] < vals[1] < vals[2] < vals[3]