"""Perfil radial Holland (1980/2008) en HN/HS, Rmw empírico (Willoughby 2004), barómetro inverso y oleaje Young (2017)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from cyclonereport.analysis.track_geometry import StormTrackAnalysis
from cyclonereport.config import CycloneConfig
from cyclonereport.loaders import KT_TO_MS, WMO_10MIN_TO_1MIN_RATIO, classify_saffir_simpson

OMEGA_EARTH = 7.2921159e-5   # rad/s
RHO_AIR = 1.15               # kg/m^3
RHO_WATER = 1025.0           # kg/m^3
GRAVITY = 9.80665            # m/s^2
INFLOW_ANGLE_DEG = 20.0      # Ángulo de convergencia en capa límite marina


@dataclass
class StormSiteImpact:
    """Resumen del impacto paramétrico reconstruido en la coordenada del sitio."""

    sid: str
    season: int
    basin: str
    name: str
    peak_site_time_utc: pd.Timestamp
    cpa_time_utc: pd.Timestamp
    cpa_dist_km: float
    dist_at_peak_km: float
    quadrant: str
    side: str
    approach_sector: str
    heading_deg: float
    vf_ms: float
    # Intensidad del ciclón al momento de pico en sitio
    storm_vmax_1min_kt: float
    storm_vmax_1min_ms: float
    storm_pmin_hpa: float
    storm_delta_p_hpa: float
    storm_category: str
    rmw_km: float
    rmw_estimated: bool
    pres_estimated: bool
    holland_b: float
    # Valores reconstruidos EN LA COORDENADA DEL SITIO
    site_wind_1min_ms: float
    site_wind_1min_kt: float
    site_wind_10min_ms: float
    site_wind_10min_kt: float
    site_wind_dir_from_deg: float
    site_category: str
    site_pres_min_hpa: float
    site_delta_p_hpa: float
    site_ib_surge_m: float
    # Oleaje ciclónico paramétrico en aguas profundas (Young 1988 / 2017)
    young_hs_storm_max_m: float
    young_tp_storm_max_s: float
    young_hs_site_est_m: float
    # Duración acumulada en el sitio sobre umbrales de viento (1-min)
    hours_above_34kt: float
    hours_above_50kt: float
    hours_above_64kt: float
    # Serie de impacto para gráficas y auditoría
    time_series: pd.DataFrame


def estimate_rmw_km(
    vmax_1min_ms: np.ndarray,
    lat_deg: np.ndarray,
    method: str = "willoughby2004",
) -> np.ndarray:
    """Estima el radio de vientos máximos Rmw (km) cuando falta USA_RMW en IBTrACS."""
    v = np.clip(np.asarray(vmax_1min_ms, dtype=float), 10.0, 90.0)
    abs_lat = np.clip(np.abs(np.asarray(lat_deg, dtype=float)), 5.0, 45.0)
    if method == "knaff2007":
        # Knaff et al. (2007) en millas náuticas -> km
        rmw_nm = 66.785 - 0.09102 * (v / KT_TO_MS) + 1.0619 * (abs_lat - 25.0)
        rmw = rmw_nm * 1.852
    else:
        # Willoughby & Rahn (2004): Rmw = 46.4 * exp(-0.0155 * Vmax + 0.0169 * |lat|)
        rmw = 46.4 * np.exp(-0.0155 * v + 0.0169 * abs_lat)
    return np.clip(rmw, 12.0, 120.0)


def estimate_central_pressure_hpa(
    vmax_1min_kt: np.ndarray,
    ambient_pres_hpa: np.ndarray,
) -> np.ndarray:
    """Relación empírica viento-presión (Atkinson & Holliday 1977 / Knaff-Zehr) si falta Pc."""
    v_kt = np.clip(np.asarray(vmax_1min_kt, dtype=float), 15.0, 190.0)
    # V_kt = 6.7 * (1010 - Pc)^0.644  =>  delta_P = (V_kt / 6.7)^(1/0.644)
    dp = np.power(v_kt / 6.7, 1.0 / 0.644)
    pc = np.asarray(ambient_pres_hpa, dtype=float) - dp
    return np.clip(pc, 870.0, ambient_pres_hpa - 2.0)


def compute_holland_b(
    delta_p_hpa: np.ndarray,
    rmw_km: np.ndarray,
    lat_deg: np.ndarray,
    vmax_1min_ms: np.ndarray,
    vf_ms: np.ndarray,
    method: str = "vickery2000",
) -> np.ndarray:
    """Calcula el parámetro de forma radial B de Holland (acotado al rango físico [0.9, 2.5])."""
    dp = np.clip(np.asarray(delta_p_hpa, dtype=float), 2.0, 150.0)
    rmw = np.clip(np.asarray(rmw_km, dtype=float), 10.0, 150.0)
    if method == "fixed":
        return np.full(dp.shape, 1.4, dtype=float)
    if method == "holland2008":
        # Aproximación simplificada de Holland (2008) sin término dPc/dt
        abs_lat = np.clip(np.abs(np.asarray(lat_deg, dtype=float)), 5.0, 45.0)
        vf = np.clip(np.asarray(vf_ms, dtype=float), 0.0, 20.0)
        b_s = -4.4e-5 * (dp ** 2) + 0.01 * dp + 0.03 * 0.0 - 0.014 * abs_lat + 0.15 * (vf ** 0.6) + 1.0
        return np.clip(b_s, 0.9, 2.5)
    # Vickery et al. (2000) — estándar en ingeniería de riesgo ciclónico
    b_val = 1.38 + 0.00184 * dp - 0.00309 * rmw
    return np.clip(b_val, 0.9, 2.5)


def holland_site_wind_and_pressure(
    dist_km: np.ndarray,
    bearing_to_site_deg: np.ndarray,
    storm_lat_deg: np.ndarray,
    vmax_1min_ms: np.ndarray,
    pres_c_hpa: np.ndarray,
    pres_n_hpa: np.ndarray,
    rmw_km: np.ndarray,
    holland_b: np.ndarray,
    vf_ms: np.ndarray,
    heading_deg: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Evalúa viento (1-min m/s), dirección de procedencia, presión (hPa) y barómetro inverso (m).

    El perfil radial usa la forma de Holland (1980) normalizada en r=Rmw al viento máximo
    simétrico, más la contribución vectorial de traslación (Jelesnianski / Schwerdt) con
    ángulo de convergencia de 20° (inversión automática de giro entre HN y HS).
    """
    r_m = np.maximum(np.asarray(dist_km, dtype=float) * 1000.0, 500.0)
    rmw_m = np.maximum(np.asarray(rmw_km, dtype=float) * 1000.0, 5000.0)
    b = np.asarray(holland_b, dtype=float)
    dp_pa = np.maximum((np.asarray(pres_n_hpa, dtype=float) - np.asarray(pres_c_hpa, dtype=float)) * 100.0, 200.0)
    f_abs = 2.0 * OMEGA_EARTH * np.abs(np.sin(np.radians(np.asarray(storm_lat_deg, dtype=float))))

    # Presión radial de Holland (1980)
    ratio_b = np.power(rmw_m / r_m, b)
    exp_term = np.exp(-np.clip(ratio_b, 0.0, 80.0))
    site_pres_hpa = pres_c_hpa + (dp_pa / 100.0) * exp_term
    site_dp_hpa = np.maximum(pres_n_hpa - site_pres_hpa, 0.0)
    ib_surge_m = (site_dp_hpa * 100.0) / (RHO_WATER * GRAVITY)

    # Perfil de velocidad gradiente de Holland y su máximo en r = Rmw
    vg_r = np.sqrt(np.maximum((b * dp_pa / RHO_AIR) * ratio_b * exp_term + (0.5 * r_m * f_abs) ** 2, 0.0)) - 0.5 * r_m * f_abs
    vg_r = np.maximum(vg_r, 0.0)

    vg_rmw = np.sqrt(np.maximum((b * dp_pa / RHO_AIR) * np.exp(-1.0) + (0.5 * rmw_m * f_abs) ** 2, 1e-6)) - 0.5 * rmw_m * f_abs
    vg_rmw = np.maximum(vg_rmw, 1e-3)

    shape_factor = np.clip(vg_r / vg_rmw, 0.0, 1.05)

    # Viento simétrico escalado al Vmax observado descontando la fracción de traslación
    vf = np.clip(np.asarray(vf_ms, dtype=float), 0.0, 25.0)
    vmax = np.maximum(np.asarray(vmax_1min_ms, dtype=float), 0.0)
    vmax_sym = np.maximum(vmax - 0.55 * vf, 0.55 * vmax)
    v_sym = vmax_sym * shape_factor

    # Dirección vectorial del viento tangencial (hacia dónde sopla) + convergencia
    is_nh = np.asarray(storm_lat_deg, dtype=float) >= 0.0
    beta = np.asarray(bearing_to_site_deg, dtype=float)
    wind_to_deg = np.where(is_nh, beta - (90.0 + INFLOW_ANGLE_DEG), beta + (90.0 + INFLOW_ANGLE_DEG))
    wind_to_rad = np.radians(wind_to_deg)

    # Peso radial suave para el término de traslación (pico 0.55*Vf en r=Rmw)
    trans_weight = 0.55 * (2.0 * r_m * rmw_m) / (r_m ** 2 + rmw_m ** 2)
    head_rad = np.radians(np.asarray(heading_deg, dtype=float))

    u_east = v_sym * np.sin(wind_to_rad) + trans_weight * vf * np.sin(head_rad)
    v_north = v_sym * np.cos(wind_to_rad) + trans_weight * vf * np.cos(head_rad)

    v_site_1min = np.hypot(u_east, v_north)
    # Dirección meteorológica DESDE la cual sopla el viento en el sitio
    wind_from_deg = (np.degrees(np.arctan2(-u_east, -v_north)) + 360.0) % 360.0

    return v_site_1min, wind_from_deg, site_pres_hpa, ib_surge_m


def young_parametric_waves(
    vmax_10min_ms: float,
    vf_ms: float,
    rmw_km: float,
    site_wind_10min_ms: float,
    dist_km: float,
) -> tuple[float, float, float]:
    """Estimación paramétrica de oleaje ciclónico en aguas profundas (Young 1988 / 2017).

    Devuelve: (hs_storm_max_m, tp_storm_max_s, hs_site_est_m).
    """
    if not np.isfinite(vmax_10min_ms) or vmax_10min_ms < 8.0:
        return 0.0, 0.0, 0.0

    v10 = float(np.clip(vmax_10min_ms, 10.0, 68.0))
    vf = float(np.clip(vf_ms if np.isfinite(vf_ms) else 5.0, 0.0, 15.0))
    rmw_m = float(np.clip((rmw_km if np.isfinite(rmw_km) else 35.0) * 1000.0, 15000.0, 100000.0))

    # Escala espacial R' y factor adimensional psi de Young (1988)
    r_prime = max(22.5e3 * np.log10(rmw_m) - 70.8e3, 12000.0)
    psi = (
        -2.175e-3 * (v10 ** 2)
        + 1.506e-2 * v10 * vf
        - 1.223e-1 * (vf ** 2)
        + 2.190e-1 * v10
        + 6.737e-1 * vf
        + 7.980e-1
    )
    psi = max(psi, 0.25)
    x_eff = psi * r_prime

    x_star = (GRAVITY * x_eff) / (v10 ** 2)
    hs_star = min(0.243, 0.0016 * (x_star ** 0.5))
    tp_star = min(8.13, 0.286 * (x_star ** 0.33))

    hs_max = (v10 ** 2 / GRAVITY) * hs_star
    tp_max = (v10 / GRAVITY) * tp_star

    # Atenuación en la coordenada del sitio combinando viento local y swell radiado
    v_site = max(float(site_wind_10min_ms) if np.isfinite(site_wind_10min_ms) else 0.0, 0.0)
    rmw_safe = max(float(rmw_km) if np.isfinite(rmw_km) else 35.0, 12.0)
    r_excess = max(float(dist_km) - rmw_safe, 0.0)
    wind_ratio = np.clip(v_site / max(v10, 1e-3), 0.0, 1.05)
    swell_decay = 0.42 * np.exp(-r_excess / (3.8 * rmw_safe))
    site_factor = min(1.0, max(wind_ratio ** 1.15, swell_decay))
    hs_site = hs_max * site_factor

    return round(float(hs_max), 2), round(float(tp_max), 1), round(float(hs_site), 2)


def evaluate_parametric_impacts(
    analyzed_tracks: list[StormTrackAnalysis],
    cfg: CycloneConfig,
) -> tuple[list[StormSiteImpact], dict[str, Any]]:
    """Reconstruye el impacto paramétrico en la coordenada del sitio para cada ciclón."""
    param_r = cfg.parametric_radius_km
    ambient_p_default = float(cfg.analysis.get("ambient_pressure_hpa", 1013.25))
    b_method = str(cfg.analysis.get("holland_b_method", "vickery2000"))
    rmw_method = str(cfg.analysis.get("rmw_fallback_method", "willoughby2004"))
    dt_hours = float(cfg.analysis.get("track_interp_minutes", 15)) / 60.0

    impacts: list[StormSiteImpact] = []
    n_rmw_est = 0
    n_pres_est = 0

    for st in analyzed_tracks:
        if st.cpa_dist_km > param_r:
            continue

        df = st.track_interp
        # Evaluar en el tramo donde el ciclón está dentro de param_r + 150 km para capturar duración
        sub = df[df["dist_km"] <= param_r + 150.0].copy()
        if sub.empty or sub["wind_1min_kt"].isna().all():
            continue

        # Rellenar huecos aislados de viento con interpolación/borde dentro del tramo activo
        v_kt = sub["wind_1min_kt"].ffill().bfill().to_numpy(dtype=float)
        v_ms = v_kt * KT_TO_MS
        lat_arr = sub["lat"].to_numpy(dtype=float)
        vf_arr = sub["vf_ms"].fillna(0.0).to_numpy(dtype=float)
        head_arr = sub["heading_deg"].fillna(0.0).to_numpy(dtype=float)
        dist_arr = sub["dist_km"].to_numpy(dtype=float)
        bear_arr = sub["bearing_to_site_deg"].to_numpy(dtype=float)

        # Presión ambiental (POCI observada si existe, si no 1013.25 hPa)
        pn_raw = sub["poci_hpa"].to_numpy(dtype=float)
        pn_arr = np.where(np.isfinite(pn_raw) & (pn_raw >= 995.0), pn_raw, ambient_p_default)

        # Presión central observada o estimada
        pc_raw = sub["pres_hpa"].to_numpy(dtype=float)
        pc_est_mask = ~np.isfinite(pc_raw)
        pc_fallback = estimate_central_pressure_hpa(v_kt, pn_arr)
        pc_arr = np.where(pc_est_mask, pc_fallback, pc_raw)
        pc_arr = np.minimum(pc_arr, pn_arr - 2.0)

        # Rmw observado o estimado
        rmw_raw = sub["rmw_km"].to_numpy(dtype=float)
        rmw_est_mask = ~np.isfinite(rmw_raw)
        rmw_fallback = estimate_rmw_km(v_ms, lat_arr, method=rmw_method)
        rmw_arr = np.where(rmw_est_mask, rmw_fallback, rmw_raw)

        dp_arr = np.maximum(pn_arr - pc_arr, 2.0)
        b_arr = compute_holland_b(dp_arr, rmw_arr, lat_arr, v_ms, vf_arr, method=b_method)

        v_site_1min_ms, wind_from_deg, p_site_hpa, ib_surge_m = holland_site_wind_and_pressure(
            dist_km=dist_arr,
            bearing_to_site_deg=bear_arr,
            storm_lat_deg=lat_arr,
            vmax_1min_ms=v_ms,
            pres_c_hpa=pc_arr,
            pres_n_hpa=pn_arr,
            rmw_km=rmw_arr,
            holland_b=b_arr,
            vf_ms=vf_arr,
            heading_deg=head_arr,
        )
        v_site_1min_kt = v_site_1min_ms / KT_TO_MS
        v_site_10min_ms = v_site_1min_ms * WMO_10MIN_TO_1MIN_RATIO
        v_site_10min_kt = v_site_10min_ms / KT_TO_MS

        ts_df = pd.DataFrame(
            {
                "iso_time": sub["iso_time"].to_numpy(),
                "dist_km": dist_arr,
                "storm_vmax_1min_ms": v_ms,
                "storm_pmin_hpa": pc_arr,
                "rmw_km": rmw_arr,
                "holland_b": b_arr,
                "site_wind_1min_ms": v_site_1min_ms,
                "site_wind_1min_kt": v_site_1min_kt,
                "site_wind_10min_ms": v_site_10min_ms,
                "site_wind_dir_from_deg": wind_from_deg,
                "site_pres_hpa": p_site_hpa,
                "site_ib_surge_m": ib_surge_m,
            }
        )

        i_peak = int(np.argmax(v_site_1min_ms))
        peak_v1_ms = float(v_site_1min_ms[i_peak])
        peak_v1_kt = float(v_site_1min_kt[i_peak])
        peak_v10_ms = float(v_site_10min_ms[i_peak])
        peak_v10_kt = float(v_site_10min_kt[i_peak])
        peak_p_site = float(np.min(p_site_hpa))
        peak_dp_site = float(np.max(pn_arr - p_site_hpa))
        peak_ib = float(np.max(ib_surge_m))

        is_rmw_est = bool(rmw_est_mask[i_peak])
        is_pres_est = bool(pc_est_mask[i_peak])
        if is_rmw_est:
            n_rmw_est += 1
        if is_pres_est:
            n_pres_est += 1

        hs_max, tp_max, hs_site = young_parametric_waves(
            vmax_10min_ms=float(v_ms[i_peak] * WMO_10MIN_TO_1MIN_RATIO),
            vf_ms=float(vf_arr[i_peak]),
            rmw_km=float(rmw_arr[i_peak]),
            site_wind_10min_ms=peak_v10_ms,
            dist_km=float(dist_arr[i_peak]),
        )

        impacts.append(
            StormSiteImpact(
                sid=st.sid,
                season=st.season,
                basin=st.basin,
                name=st.name,
                peak_site_time_utc=pd.Timestamp(sub["iso_time"].iloc[i_peak]),
                cpa_time_utc=st.cpa_time_utc,
                cpa_dist_km=st.cpa_dist_km,
                dist_at_peak_km=round(float(dist_arr[i_peak]), 2),
                quadrant=st.quadrant,
                side=st.side,
                approach_sector=st.approach_sector,
                heading_deg=round(float(head_arr[i_peak]), 1),
                vf_ms=round(float(vf_arr[i_peak]), 2),
                storm_vmax_1min_kt=round(float(v_kt[i_peak]), 1),
                storm_vmax_1min_ms=round(float(v_ms[i_peak]), 2),
                storm_pmin_hpa=round(float(pc_arr[i_peak]), 1),
                storm_delta_p_hpa=round(float(dp_arr[i_peak]), 1),
                storm_category=str(classify_saffir_simpson(float(v_kt[i_peak]))),
                rmw_km=round(float(rmw_arr[i_peak]), 1),
                rmw_estimated=is_rmw_est,
                pres_estimated=is_pres_est,
                holland_b=round(float(b_arr[i_peak]), 2),
                site_wind_1min_ms=round(peak_v1_ms, 2),
                site_wind_1min_kt=round(peak_v1_kt, 1),
                site_wind_10min_ms=round(peak_v10_ms, 2),
                site_wind_10min_kt=round(peak_v10_kt, 1),
                site_wind_dir_from_deg=round(float(wind_from_deg[i_peak]), 1),
                site_category=str(classify_saffir_simpson(peak_v1_kt)),
                site_pres_min_hpa=round(peak_p_site, 1),
                site_delta_p_hpa=round(peak_dp_site, 1),
                site_ib_surge_m=round(peak_ib, 2),
                young_hs_storm_max_m=hs_max,
                young_tp_storm_max_s=tp_max,
                young_hs_site_est_m=hs_site,
                hours_above_34kt=round(float(np.sum(v_site_1min_kt >= 34.0)) * dt_hours, 2),
                hours_above_50kt=round(float(np.sum(v_site_1min_kt >= 50.0)) * dt_hours, 2),
                hours_above_64kt=round(float(np.sum(v_site_1min_kt >= 64.0)) * dt_hours, 2),
                time_series=ts_df,
            )
        )

    impacts.sort(key=lambda x: (-x.site_wind_1min_ms, x.cpa_dist_km))

    n_total = len(impacts)
    summary_meta: dict[str, Any] = {
        "parametric_radius_km": param_r,
        "holland_b_method": b_method,
        "rmw_fallback_method": rmw_method,
        "ambient_pressure_hpa": ambient_p_default,
        "n_storms_evaluated": n_total,
        "n_rmw_estimated": n_rmw_est,
        "pct_rmw_estimated": round(100.0 * n_rmw_est / n_total, 1) if n_total else 0.0,
        "n_pres_estimated": n_pres_est,
        "pct_pres_estimated": round(100.0 * n_pres_est / n_total, 1) if n_total else 0.0,
    }
    return impacts, summary_meta