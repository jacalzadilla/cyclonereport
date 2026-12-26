"""Periodos de retorno de viento ciclónico y caída de presión en el sitio (POT-GPD + bootstrap)."""

from __future__ import annotations

from typing import Any

import numpy as np
from scipy import stats

from cyclonereport.analysis.parametric import StormSiteImpact
from cyclonereport.config import CycloneConfig
from cyclonereport.loaders import KT_TO_MS, WMO_10MIN_TO_1MIN_RATIO


def _fit_gpd_lmoments(excess: np.ndarray) -> tuple[float, float]:
    """Estimación exacta por L-Moments (PWM) para GPD de 2 parámetros (loc=0)."""
    x = np.sort(np.asarray(excess, dtype=float))
    n = len(x)
    if n < 3:
        raise ValueError("Se requieren al menos 3 excedencias para L-Moments.")
    b0 = float(np.mean(x))
    weights = np.arange(n, dtype=float) / float(n - 1)
    b1 = float(np.mean(weights * x))
    l1 = b0
    l2 = 2.0 * b1 - b0
    if l2 <= 1e-9 or l1 <= 1e-9:
        raise ValueError("Dispersión nula en excedencias.")
    xi = 2.0 - (l1 / l2)
    xi = float(np.clip(xi, -0.45, 0.35))
    sigma = float(l1 * (1.0 - xi))
    if sigma <= 1e-6:
        raise ValueError("Escala no positiva en L-Moments.")
    return xi, sigma


def _fit_gpd_with_fallback(excess: np.ndarray) -> tuple[float, float, str, bool]:
    """Ajusta GPD (loc=0) por MLE con respaldo automático a L-Moments."""
    x = np.asarray(excess, dtype=float)
    x = x[np.isfinite(x) & (x > 0.0)]
    if len(x) < 5:
        raise ValueError("Muestra insuficiente de excedencias positivas.")

    try:
        xi_mle, _, sigma_mle = stats.genpareto.fit(x, floc=0.0)
        if np.isfinite(xi_mle) and np.isfinite(sigma_mle) and sigma_mle > 1e-6 and (-0.45 <= xi_mle <= 0.35):
            return float(xi_mle), float(sigma_mle), "MLE", False
    except Exception:
        pass

    xi_lm, sigma_lm = _fit_gpd_lmoments(x)
    return xi_lm, sigma_lm, "LMOMENTS", True


def _gpd_return_level(u: float, xi: float, sigma: float, lam: float, tr: float) -> float | None:
    """Cuantil POT-GPD para periodo de retorno Tr (años) con tasa anual lambda."""
    m = lam * float(tr)
    if m <= 1.0:
        return None
    if abs(xi) < 1e-6:
        val = u + sigma * np.log(m)
    else:
        val = u + (sigma / xi) * (np.power(m, xi) - 1.0)
    return float(val) if np.isfinite(val) and val > 0.0 else None


def _select_pot_threshold(
    values: np.ndarray,
    n_years: int,
    min_storms: int,
    min_physical_u: float,
    min_tr: float,
) -> tuple[float, np.ndarray]:
    """Selecciona un umbral POT robusto garantizando muestra suficiente y lambda*min_Tr > 1."""
    vals = np.sort(values[np.isfinite(values) & (values > 0.0)])[::-1]
    n_avail = len(vals)
    if n_avail < min_storms:
        raise ValueError(f"Solo {n_avail} eventos disponibles (< {min_storms}).")

    # Tasa mínima para que incluso el Tr más corto (ej. 10 años) tenga lambda*Tr > 1.15
    min_count_for_tr = int(np.ceil(1.15 * n_years / max(min_tr, 1.0)))
    k_min = max(min_storms, min_count_for_tr)
    k_max = min(n_avail - 1, max(k_min, int(round(1.4 * n_years)), 40))

    if k_min >= n_avail:
        k_opt = n_avail - 1
        u = float(vals[k_opt])
        return u, vals[vals > u] - u

    # Evaluar candidatos priorizando u >= min_physical_u y mínimo estadístico KS
    candidates = sorted(set(np.linspace(k_min, k_max, num=min(12, k_max - k_min + 1), dtype=int)))
    best_score = np.inf
    best_u = float(vals[k_min])
    best_exc = vals[vals > best_u] - best_u

    for k in candidates:
        u_cand = float(vals[k])
        exc = vals[vals > u_cand] - u_cand
        if len(exc) < min_storms:
            continue
        try:
            xi, sigma, _, _ = _fit_gpd_with_fallback(exc)
            ks_stat = float(stats.kstest(exc, "genpareto", args=(xi, 0.0, sigma)).statistic)
            # Penalizar suavemente umbrales demasiado bajos por debajo del umbral físico
            phys_penalty = 0.08 if u_cand < min_physical_u else 0.0
            shape_penalty = 0.15 if abs(xi) > 0.30 else 0.0
            score = ks_stat + phys_penalty + shape_penalty
            if score < best_score:
                best_score = score
                best_u = u_cand
                best_exc = exc
        except Exception:
            continue

    return best_u, best_exc


def fit_site_variable_recurrence(
    values: np.ndarray,
    n_years: int,
    return_periods: list[float],
    *,
    min_storms: int = 12,
    min_physical_u: float = 10.0,
    n_bootstrap: int = 1000,
    confidence_level: float = 0.95,
    random_seed: int = 42,
    variable_name: str = "site_wind_10min_ms",
) -> dict[str, Any]:
    """Ajusta POT-GPD con bootstrap paramétrico sobre los picos por tormenta en el sitio."""
    clean = np.asarray(values, dtype=float)
    clean = clean[np.isfinite(clean) & (clean > 0.0)]
    n_total = len(clean)

    if n_total < min_storms:
        return {
            "variable": variable_name,
            "status": "insufficient_sample",
            "n_total_events": n_total,
            "min_storms_required": min_storms,
            "n_years": n_years,
            "return_levels": {},
            "empirical_points": [],
        }

    min_tr = float(min(return_periods))
    try:
        u, excess = _select_pot_threshold(
            clean,
            n_years=n_years,
            min_storms=min_storms,
            min_physical_u=min_physical_u,
            min_tr=min_tr,
        )
        xi, sigma, est_used, fallback = _fit_gpd_with_fallback(excess)
    except Exception as exc:
        return {
            "variable": variable_name,
            "status": "fit_failed",
            "error": str(exc),
            "n_total_events": n_total,
            "n_years": n_years,
            "return_levels": {},
            "empirical_points": [],
        }

    n_exc = len(excess)
    lam = float(n_exc) / float(max(n_years, 1))
    ks_res = stats.kstest(excess, "genpareto", args=(xi, 0.0, sigma))

    # Niveles de retorno puntuales
    point_est: dict[float, float | None] = {
        float(tr): _gpd_return_level(u, xi, sigma, lam, float(tr))
        for tr in return_periods
    }

    # Bootstrap paramétrico (Poisson para N_exc + GPD para excedencias)
    rng = np.random.default_rng(int(random_seed))
    boot_samples: dict[float, list[float]] = {float(tr): [] for tr in return_periods}
    n_success = 0

    for _ in range(int(n_bootstrap)):
        n_b = int(rng.poisson(lam * n_years))
        if n_b < max(5, min_storms // 2):
            continue
        sim_exc = stats.genpareto.rvs(xi, loc=0.0, scale=sigma, size=n_b, random_state=rng)
        sim_exc = sim_exc[np.isfinite(sim_exc) & (sim_exc > 0.0)]
        if len(sim_exc) < 5:
            continue
        try:
            # Usar L-Moments en réplicas si el primario cayó a L-Moments; MLE si no
            if est_used == "LMOMENTS":
                xi_b, sig_b = _fit_gpd_lmoments(sim_exc)
            else:
                xi_b, sig_b, _, _ = _fit_gpd_with_fallback(sim_exc)
            lam_b = float(len(sim_exc)) / float(max(n_years, 1))
            valid_rep = True
            vals_rep: dict[float, float] = {}
            for tr in return_periods:
                rl = _gpd_return_level(u, xi_b, sig_b, lam_b, float(tr))
                if rl is None or rl > 5.0 * float(np.max(clean)):
                    valid_rep = False
                    break
                vals_rep[float(tr)] = rl
            if valid_rep:
                for tr, val in vals_rep.items():
                    boot_samples[tr].append(val)
                n_success += 1
        except Exception:
            continue

    alpha = 1.0 - float(confidence_level)
    q_lo = 100.0 * (alpha / 2.0)
    q_hi = 100.0 * (1.0 - alpha / 2.0)

    return_levels: dict[str, dict[str, float | None]] = {}
    for tr in return_periods:
        tr_f = float(tr)
        tr_key = str(int(tr_f)) if tr_f.is_integer() else f"{tr_f:g}"
        val = point_est[tr_f]
        arr_b = np.asarray(boot_samples[tr_f], dtype=float)
        ci_low = float(np.percentile(arr_b, q_lo)) if arr_b.size >= 20 else None
        ci_high = float(np.percentile(arr_b, q_hi)) if arr_b.size >= 20 else None
        return_levels[tr_key] = {
            "return_period": int(tr_f) if tr_f.is_integer() else tr_f,
            "value": round(val, 2) if val is not None else None,
            "ci_low": round(ci_low, 2) if ci_low is not None else None,
            "ci_high": round(ci_high, 2) if ci_high is not None else None,
        }

    # Puntos empíricos (posiciones de trazado de Weibull sobre las excedencias)
    sorted_peaks = np.sort(u + excess)[::-1]
    emp_points = [
        {
            "rank": int(i + 1),
            "return_period": round(float(n_years + 1.0) / float(i + 1), 2),
            "value": round(float(v), 2),
        }
        for i, v in enumerate(sorted_peaks)
    ]

    return {
        "variable": variable_name,
        "status": "fitted",
        "method": "POT_GPD",
        "estimator_used": est_used,
        "fallback_triggered": fallback,
        "n_years": int(n_years),
        "n_total_events": int(n_total),
        "n_exceedances": int(n_exc),
        "threshold": round(float(u), 2),
        "rate_per_year": round(float(lam), 4),
        "shape": round(float(xi), 4),
        "scale": round(float(sigma), 4),
        "ks_stat": round(float(ks_res.statistic), 4),
        "ks_pvalue": round(float(ks_res.pvalue), 4),
        "bootstrap": {
            "n_requested": int(n_bootstrap),
            "n_successful": int(n_success),
            "confidence_level": float(confidence_level),
            "random_seed": int(random_seed),
        },
        "return_levels": return_levels,
        "empirical_points": emp_points,
    }


def compute_site_recurrence(
    impacts: list[StormSiteImpact],
    cfg: CycloneConfig,
    n_years: int,
) -> dict[str, Any]:
    """Calcula la recurrencia extrema en el sitio para U10 (10-min), V1min y caída de presión."""
    rps = [float(tr) for tr in cfg.analysis.get("return_periods", [10, 25, 50, 100, 200])]
    min_storms = int(cfg.guardrails.get("min_storms_for_eva", 12))
    n_boot = int(cfg.analysis.get("bootstrap_iterations", 1000))
    conf = float(cfg.analysis.get("confidence_level", 0.95))
    seed = int(cfg.analysis.get("random_seed", 42))

    u10_vals = np.array([x.site_wind_10min_ms for x in impacts], dtype=float)
    dp_vals = np.array([x.site_delta_p_hpa for x in impacts], dtype=float)

    wind_u10 = fit_site_variable_recurrence(
        u10_vals,
        n_years=n_years,
        return_periods=rps,
        min_storms=min_storms,
        min_physical_u=12.0,
        n_bootstrap=n_boot,
        confidence_level=conf,
        random_seed=seed,
        variable_name="site_wind_10min_ms",
    )

    delta_p = fit_site_variable_recurrence(
        dp_vals,
        n_years=n_years,
        return_periods=rps,
        min_storms=min_storms,
        min_physical_u=5.0,
        n_bootstrap=n_boot,
        confidence_level=conf,
        random_seed=seed + 1,
        variable_name="site_delta_p_hpa",
    )

    # Tabla maestra combinada de periodos de retorno (U10, V1min, V1min_kt, deltaP, IB surge)
    master_table: list[dict[str, Any]] = []
    if wind_u10.get("status") == "fitted":
        for tr in rps:
            tr_key = str(int(tr)) if tr.is_integer() else f"{tr:g}"
            w_row = wind_u10["return_levels"].get(tr_key, {})
            p_row = delta_p.get("return_levels", {}).get(tr_key, {}) if delta_p.get("status") == "fitted" else {}

            u10 = w_row.get("value")
            u10_lo = w_row.get("ci_low")
            u10_hi = w_row.get("ci_high")
            v1_ms = round(u10 / WMO_10MIN_TO_1MIN_RATIO, 2) if u10 is not None else None
            v1_kt = round(v1_ms / KT_TO_MS, 1) if v1_ms is not None else None

            dp = p_row.get("value")
            dp_lo = p_row.get("ci_low")
            dp_hi = p_row.get("ci_high")
            ib_m = round((dp * 100.0) / (1025.0 * 9.80665), 2) if dp is not None else None

            master_table.append(
                {
                    "return_period": int(tr) if tr.is_integer() else tr,
                    "wind_10min_ms": u10,
                    "wind_10min_ci_low": u10_lo,
                    "wind_10min_ci_high": u10_hi,
                    "wind_1min_ms": v1_ms,
                    "wind_1min_kt": v1_kt,
                    "delta_p_hpa": dp,
                    "delta_p_ci_low": dp_lo,
                    "delta_p_ci_high": dp_hi,
                    "ib_surge_m": ib_m,
                }
            )

    return {
        "wind_u10": wind_u10,
        "delta_p": delta_p,
        "master_return_table": master_table,
    }