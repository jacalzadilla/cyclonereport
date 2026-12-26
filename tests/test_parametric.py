"""Pruebas del modelo de Holland (HN y HS), Rmw empírico, barómetro inverso y Young (2017)."""

from __future__ import annotations

import numpy as np
import pytest

from cyclonereport.analysis.parametric import (
    compute_holland_b,
    estimate_central_pressure_hpa,
    estimate_rmw_km,
    holland_site_wind_and_pressure,
    young_parametric_waves,
)


def test_empirical_rmw_and_pressure_bounds() -> None:
    rmw_weak = estimate_rmw_km(np.array([25.0]), np.array([20.0]), method="willoughby2004")[0]
    rmw_strong = estimate_rmw_km(np.array([65.0]), np.array([20.0]), method="willoughby2004")[0]
    assert 12.0 <= rmw_strong < rmw_weak <= 120.0

    rmw_knaff = estimate_rmw_km(np.array([50.0]), np.array([20.0]), method="knaff2007")[0]
    assert 12.0 <= rmw_knaff <= 120.0

    pc_ts = estimate_central_pressure_hpa(np.array([45.0]), np.array([1013.25]))[0]
    pc_cat5 = estimate_central_pressure_hpa(np.array([145.0]), np.array([1013.25]))[0]
    assert 870.0 <= pc_cat5 < pc_ts < 1011.25


def test_holland_b_methods_in_physical_range() -> None:
    for method in ("vickery2000", "holland2008", "fixed"):
        b = compute_holland_b(
            delta_p_hpa=np.array([65.0]),
            rmw_km=np.array([30.0]),
            lat_deg=np.array([21.0]),
            vmax_1min_ms=np.array([55.0]),
            vf_ms=np.array([5.0]),
            method=method,
        )[0]
        assert 0.9 <= b <= 2.5


def test_holland_radial_profile_and_pressure() -> None:
    radii = np.array([5.0, 30.0, 100.0, 250.0])
    n = len(radii)
    v1, _, pres, ib = holland_site_wind_and_pressure(
        dist_km=radii,
        bearing_to_site_deg=np.full(n, 90.0),
        storm_lat_deg=np.full(n, 20.0),
        vmax_1min_ms=np.full(n, 55.0),
        pres_c_hpa=np.full(n, 940.0),
        pres_n_hpa=np.full(n, 1013.25),
        rmw_km=np.full(n, 30.0),
        holland_b=np.full(n, 1.4),
        vf_ms=np.full(n, 6.0),
        heading_deg=np.full(n, 0.0),
    )

    # El máximo de viento ocurre en r = Rmw (30 km) y decae dentro del ojo y lejos
    assert v1[1] > v1[0]
    assert v1[1] > v1[2] > v1[3]
    # La presión crece monótonamente con la distancia radial y el barómetro inverso decrece
    assert np.all(np.diff(pres) > 0.0)
    assert np.all(np.diff(ib) < 0.0)
    assert ib[0] > 0.5


def test_holland_hemisphere_asymmetry_nh_vs_sh() -> None:
    # Hemisferio Norte, avanzando hacia el Norte (heading = 0°):
    # Este (bearing = 90°) es lado derecho (peligroso) -> viento mayor que Oeste (270°)
    v_nh, _, _, _ = holland_site_wind_and_pressure(
        dist_km=np.array([30.0, 30.0]),
        bearing_to_site_deg=np.array([90.0, 270.0]),
        storm_lat_deg=np.array([20.0, 20.0]),
        vmax_1min_ms=np.array([50.0, 50.0]),
        pres_c_hpa=np.array([950.0, 950.0]),
        pres_n_hpa=np.array([1013.25, 1013.25]),
        rmw_km=np.array([30.0, 30.0]),
        holland_b=np.array([1.4, 1.4]),
        vf_ms=np.array([8.0, 8.0]),
        heading_deg=np.array([0.0, 0.0]),
    )
    assert v_nh[0] > v_nh[1] + 4.0

    # Hemisferio Sur, avanzando hacia el Sur (heading = 180°):
    # Este (bearing = 90°) es lado izquierdo (peligroso en HS) -> viento mayor que Oeste (270°)
    v_sh, _, _, _ = holland_site_wind_and_pressure(
        dist_km=np.array([30.0, 30.0]),
        bearing_to_site_deg=np.array([90.0, 270.0]),
        storm_lat_deg=np.array([-20.0, -20.0]),
        vmax_1min_ms=np.array([50.0, 50.0]),
        pres_c_hpa=np.array([950.0, 950.0]),
        pres_n_hpa=np.array([1013.25, 1013.25]),
        rmw_km=np.array([30.0, 30.0]),
        holland_b=np.array([1.4, 1.4]),
        vf_ms=np.array([8.0, 8.0]),
        heading_deg=np.array([180.0, 180.0]),
    )
    assert v_sh[0] > v_sh[1] + 4.0


def test_young_parametric_waves() -> None:
    hs_max, tp_max, hs_site_near = young_parametric_waves(
        vmax_10min_ms=45.0,
        vf_ms=6.0,
        rmw_km=30.0,
        site_wind_10min_ms=42.0,
        dist_km=32.0,
    )
    _, _, hs_site_far = young_parametric_waves(
        vmax_10min_ms=45.0,
        vf_ms=6.0,
        rmw_km=30.0,
        site_wind_10min_ms=15.0,
        dist_km=160.0,
    )
    assert 6.0 <= hs_max <= 22.0
    assert 10.0 <= tp_max <= 20.0
    assert hs_max >= hs_site_near > hs_site_far > 0.0

    assert young_parametric_waves(5.0, 4.0, 30.0, 5.0, 20.0) == (0.0, 0.0, 0.0)