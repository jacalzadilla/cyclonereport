"""Alertas automáticas: baja actividad, datos pre-satelitales, Rmw estimado y horizonte de extrapolación."""

from __future__ import annotations

from typing import Any

from cyclonereport.config import CycloneConfig

_ALERT_TEMPLATES: dict[str, dict[str, dict[str, str]]] = {
    "LOW_TC_ACTIVITY": {
        "es": {
            "title": "Baja actividad ciclónica histórica",
            "message": "Se registraron únicamente {n_primary} ciclones tropicales dentro de {r_km:.0f} km en {n_years} años.",
            "recommendation": "Interpretar las tasas Poisson con cautela y complementar con simulaciones estocásticas de cuenca si la obra es crítica.",
        },
        "en": {
            "title": "Low historical tropical cyclone activity",
            "message": "Only {n_primary} tropical cyclones passed within {r_km:.0f} km over {n_years} years.",
            "recommendation": "Interpret Poisson rates cautiously and consider synthetic basin-wide Monte Carlo tracks for critical structures.",
        },
        "fr": {
            "title": "Faible activité cyclonique historique",
            "message": "Seulement {n_primary} cyclones tropicaux ont transité dans un rayon de {r_km:.0f} km sur {n_years} ans.",
            "recommendation": "Interpréter les taux de Poisson avec prudence et recourir à des trajectoires synthétiques pour les ouvrages critiques.",
        },
    },
    "INSUFFICIENT_EVA_SAMPLE": {
        "es": {
            "title": "Muestra insuficiente para ajuste POT-GPD en sitio",
            "message": "Se evaluaron {n_events} eventos válidos en el sitio (mínimo configurado: {min_req}). Se bloqueó la extrapolación de periodos de retorno.",
            "recommendation": "Utilizar las tasas de paso por radio (Poisson) y los eventos históricos de referencia para diseño preliminar.",
        },
        "en": {
            "title": "Insufficient sample for site POT-GPD extrapolation",
            "message": "Only {n_events} valid site events were available (minimum required: {min_req}). Return-level extrapolation was suppressed.",
            "recommendation": "Rely on radial Poisson encounter rates and historical benchmark storms for preliminary design.",
        },
        "fr": {
            "title": "Échantillon insuffisant pour l'ajustement POT-GPD sur site",
            "message": "Seulement {n_events} événements valides sur site (minimum requis : {min_req}). L'extrapolation des périodes de retour a été bloquée.",
            "recommendation": "Utiliser les taux de passage radiaux (Poisson) et les tempêtes historiques de référence pour l'avant-projet.",
        },
    },
    "PRE_SATELLITE_ERA": {
        "es": {
            "title": "Inclusión de registros previos a la era satelital (< 1980)",
            "message": "La ventana inicia en {start_year}. Antes de 1980 existe subregistro de tormentas oceánicas e incertidumbre mayor en intensidad.",
            "recommendation": "Para tasas de recurrencia homogéneas se recomienda fijar start_year >= 1980 y usar el registro antiguo solo como referencia histórica.",
        },
        "en": {
            "title": "Pre-satellite era records included (< 1980)",
            "message": "The selected window starts in {start_year}. Prior to 1980, open-ocean undercounting and intensity uncertainty are significant.",
            "recommendation": "Use start_year >= 1980 for homogeneous recurrence rates and treat earlier tracks as historical context.",
        },
        "fr": {
            "title": "Inclusion de données pré-satellitaires (< 1980)",
            "message": "La période débute en {start_year}. Avant 1980, le sous-enregistrement en haute mer et l'incertitude d'intensité sont notables.",
            "recommendation": "Privilégier start_year >= 1980 pour des taux homogènes et réserver les archives antérieures au contexte historique.",
        },
    },
    "HIGH_RMW_ESTIMATION": {
        "es": {
            "title": "Alta proporción de radios de viento máximo (Rmw) estimados",
            "message": "El {pct_rmw:.1f} % de los eventos evaluados carecía de USA_RMW en IBTrACS y se estimó mediante {rmw_method}.",
            "recommendation": "Considerar sensibilidad en Rmw (±25 %) al construir huracanes sintéticos para modelación hidrodinámica.",
        },
        "en": {
            "title": "High fraction of empirically estimated Rmw",
            "message": "{pct_rmw:.1f}% of evaluated storms lacked USA_RMW in IBTrACS and were estimated via {rmw_method}.",
            "recommendation": "Perform Rmw sensitivity tests (±25%) when forcing hydrodynamic or wave models with synthetic tracks.",
        },
        "fr": {
            "title": "Proportion élevée de rayons de vents maximaux (Rmw) estimés",
            "message": "{pct_rmw:.1f} % des cyclones évalués ne disposaient pas de USA_RMW dans IBTrACS et ont été estimés via {rmw_method}.",
            "recommendation": "Effectuer une analyse de sensibilité sur Rmw (±25 %) lors du forçage des modèles hydrodynamiques.",
        },
    },
    "EXTRAPOLATION_HORIZON": {
        "es": {
            "title": "Horizonte de extrapolación elevado",
            "message": "El periodo de retorno máximo ({max_tr:.0f} años) excede {factor:.1f}x la longitud de la serie ({n_years} años).",
            "recommendation": "Acompañar los valores de Tr > {limit_tr:.0f} años con su banda de confianza al 95 % y validación física local.",
        },
        "en": {
            "title": "Extended extrapolation horizon",
            "message": "The maximum return period ({max_tr:.0f} yr) exceeds {factor:.1f}x the record length ({n_years} yr).",
            "recommendation": "Always pair return levels beyond {limit_tr:.0f} yr with their 95% confidence bounds and physical checks.",
        },
        "fr": {
            "title": "Horizon d'extrapolation élevé",
            "message": "La période de retour maximale ({max_tr:.0f} ans) dépasse {factor:.1f}x la durée de l'archive ({n_years} ans).",
            "recommendation": "Associer systématiquement les niveaux au-delà de {limit_tr:.0f} ans à leur intervalle de confiance à 95 %.",
        },
    },
    "PARAMETRIC_MODEL_LIMITATION": {
        "es": {
            "title": "Simplificación paramétrica de campo de viento y oleaje",
            "message": "Los vientos U10, oleaje (Young) y barómetro inverso asumen mar abierto y no resuelven batimetría somera, fricción terrestre ni apilamiento por viento (wind setup).",
            "recommendation": "Emplear los huracanes de diseño extraídos como condición de contorno en modelos numéricos costeros (Delft3D, SHYFEM, SWASH/SFINCS).",
        },
        "en": {
            "title": "Parametric wind and wave simplification",
            "message": "Reconstructed U10 winds, Young waves, and inverse-barometer surge assume open-water conditions without shallow-water transformation, land friction, or wind setup.",
            "recommendation": "Use the extracted design storm parameters to force dedicated coastal numerical models (Delft3D, SHYFEM, SWASH/SFINCS).",
        },
        "fr": {
            "title": "Simplification paramétrique du vent et de la houle",
            "message": "Les vents U10, la houle (Young) et le baromètre inverse supposent des conditions au large, sans transformation bathymétrique, frottement terrestre ni wind setup.",
            "recommendation": "Utiliser les paramètres des cyclones de projet pour forcer des modèles côtiers dédiés (Delft3D, SHYFEM, SWASH/SFINCS).",
        },
    },
}


def _make_alert(severity: str, code: str, params: dict[str, Any], lang: str = "es") -> dict[str, Any]:
    lang_key = lang if lang in {"es", "en", "fr"} else "es"
    tpl = _ALERT_TEMPLATES[code][lang_key]
    return {
        "severity": severity,
        "code": code,
        "params": params,
        "title": tpl["title"].format(**params),
        "message": tpl["message"].format(**params),
        "recommendation": tpl["recommendation"].format(**params),
    }


def localize_alerts(alerts: list[dict[str, Any]], language: str) -> list[dict[str, Any]]:
    """Traduce una lista de alertas almacenadas en tc_results.json al idioma solicitado."""
    lang = language.lower() if language.lower() in {"es", "en", "fr"} else "es"
    out: list[dict[str, Any]] = []
    for a in alerts:
        code = a.get("code", "")
        params = a.get("params") or {}
        if code in _ALERT_TEMPLATES:
            out.append(_make_alert(str(a.get("severity", "info")), code, params, lang=lang))
        else:
            out.append(dict(a))
    return out


def evaluate_guardrails(
    climatology: dict[str, Any],
    parametric_meta: dict[str, Any],
    recurrence: dict[str, Any],
    cfg: CycloneConfig,
) -> dict[str, Any]:
    """Evalúa guardarraíles físicos y estadísticos y devuelve la lista de alertas."""
    alerts: list[dict[str, Any]] = []
    period = climatology["period"]
    n_years = int(period["n_years"])
    start_year = int(period["start_year"])
    primary_r = float(climatology["primary_radius_km"])

    # Conteo dentro del radio principal
    primary_row = next(
        (r for r in climatology["radii_matrix"] if abs(float(r["radius_km"]) - primary_r) < 1e-6),
        None,
    )
    n_primary = int(primary_row["total_storms"]) if primary_row else 0

    if n_primary < 10:
        alerts.append(
            _make_alert(
                "warning",
                "LOW_TC_ACTIVITY",
                {"n_primary": n_primary, "r_km": primary_r, "n_years": n_years},
                lang=cfg.language,
            )
        )

    wind_rec = recurrence.get("wind_u10") or {}
    if wind_rec.get("status") != "fitted":
        alerts.append(
            _make_alert(
                "critical",
                "INSUFFICIENT_EVA_SAMPLE",
                {
                    "n_events": int(wind_rec.get("n_total_events", 0)),
                    "min_req": int(cfg.guardrails.get("min_storms_for_eva", 12)),
                },
                lang=cfg.language,
            )
        )

    pre_sat = int(cfg.guardrails.get("pre_satellite_year", 1980))
    if start_year < pre_sat:
        alerts.append(
            _make_alert(
                "warning",
                "PRE_SATELLITE_ERA",
                {"start_year": start_year},
                lang=cfg.language,
            )
        )

    pct_rmw = float(parametric_meta.get("pct_rmw_estimated", 0.0))
    if pct_rmw >= 30.0:
        alerts.append(
            _make_alert(
                "info",
                "HIGH_RMW_ESTIMATION",
                {
                    "pct_rmw": pct_rmw,
                    "rmw_method": str(parametric_meta.get("rmw_fallback_method", "willoughby2004")),
                },
                lang=cfg.language,
            )
        )

    max_tr = float(max(cfg.analysis.get("return_periods", [100])))
    max_factor = float(cfg.guardrails.get("max_extrapolation_factor", 3.5))
    if wind_rec.get("status") == "fitted" and max_tr > max_factor * n_years:
        alerts.append(
            _make_alert(
                "warning",
                "EXTRAPOLATION_HORIZON",
                {
                    "max_tr": max_tr,
                    "factor": max_factor,
                    "n_years": n_years,
                    "limit_tr": round(max_factor * n_years, 0),
                },
                lang=cfg.language,
            )
        )

    # Aviso ingenieril estándar sobre alcance de modelos paramétricos en aguas abiertas
    alerts.append(_make_alert("info", "PARAMETRIC_MODEL_LIMITATION", {}, lang=cfg.language))

    return {
        "n_critical": sum(1 for a in alerts if a["severity"] == "critical"),
        "n_warning": sum(1 for a in alerts if a["severity"] == "warning"),
        "n_info": sum(1 for a in alerts if a["severity"] == "info"),
        "alerts": alerts,
    }