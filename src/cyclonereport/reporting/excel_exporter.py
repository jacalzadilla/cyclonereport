"""Exportación de libro Excel (.xlsx) localizado con 8 pestañas técnicas."""

from __future__ import annotations

import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from cyclonereport.analysis.guardrails import localize_alerts
from cyclonereport.analysis.pipeline import TCResult, load_tc_results_json

_NAVY = "143D59"
_SLATE = "5A626A"
_LIGHT_BG = "F5F8FB"
_BORDER = "CBD5E1"
_CRIT_BG, _CRIT_FG = "FEF2F2", "B91C1C"
_WARN_BG, _WARN_FG = "FFFBEB", "B45309"
_INFO_BG, _INFO_FG = "EFF6FF", "1D4ED8"

_EXCEL_I18N: dict[str, dict[str, Any]] = {
    "es": {
        "sheets": {
            "summary": "Resumen",
            "radii": "Radios y Poisson",
            "recurrence": "Periodos de Retorno",
            "top_storms": "Top 10 Ciclones",
            "design": "Huracanes Diseño",
            "seasonality": "Estacionalidad",
            "rose": "Rosa Aproximación",
            "audit": "Auditoría",
        },
        "title": "CYCLONEREPORT — Libro Técnico de Amenaza de Ciclones Tropicales",
        "meta_sec": "1. Ficha de Control y Metadatos",
        "alerts_sec": "2. Validación Física y Alertas de Control",
        "no_alerts": "No se activaron alertas en esta ejecución.",
        "attr_sec": "3. Atribución de Datos y Descargo de Responsabilidad",
        "attribution": (
            "Generado a partir de NOAA IBTrACS v04r01 (Knapp et al., 2010; Gahtan et al., 2024). "
            "Los campos paramétricos de viento (Holland) y oleaje (Young) asumen mar abierto; "
            "emplear los escenarios de diseño para forzar modelos hidrodinámicos locales."
        ),
        "kv_headers": ["Parámetro", "Valor"],
        "alert_headers": ["Severidad", "Código", "Título", "Detalle", "Recomendación"],
        "meta_labels": {
            "report_code": "Folio del reporte",
            "project_id": "ID de proyecto",
            "site_name": "Sitio de estudio",
            "client_name": "Cliente",
            "coords": "Coordenadas (lat, lon)",
            "hemisphere": "Hemisferio",
            "basins": "Cuenca(s) en radio principal",
            "data_source": "Fuente de trayectorias",
            "period": "Periodo analizado (era satelital)",
            "n_years": "Duración efectiva (años)",
            "primary_r": "Radio principal de climatología (km)",
            "param_r": "Radio de evaluación paramétrica (km)",
            "config_hash": "Hash de configuración",
            "generated_utc": "Fecha de generación (UTC)",
        },
        "radii_headers": [
            "Radio (km)", "Total", "TS", "Cat 1", "Cat 2", "Cat 3", "Cat 4", "Cat 5",
            "Tasa TS+ (ev/año)", "Tr TS+ (años)", "Tasa Cat 1+ (ev/año)", "Tr Cat 1+ (años)",
            "P(Cat1+, 50a) %", "Tasa Cat 3+ (ev/año)", "Tr Cat 3+ (años)", "P(Cat3+, 50a) %",
        ],
        "rec_headers": [
            "Tr (años)", "U10 10-min (m/s)", "U10 IC 95% Inf. (m/s)", "U10 IC 95% Sup. (m/s)",
            "V 1-min (m/s)", "V 1-min (kt)", "Delta P (hPa)", "Delta P IC Inf. (hPa)",
            "Delta P IC Sup. (hPa)", "Barómetro inverso (m)",
        ],
        "top_headers": [
            "#", "Temporada", "Nombre", "Cuenca", "Fecha pico sitio (UTC)", "CPA (km)", "Lado",
            "Sector aprox.", "Vmax ciclón (kt)", "Pmin (hPa)", "Rmw (km)", "U10 sitio (m/s)",
            "V1min sitio (kt)", "Baróm. inv. (m)", "Hs sitio Young (m)", "h >= 34 kt", "h >= 64 kt",
            "Tr empírico (años)",
        ],
        "design_headers": [
            "ID Escenario", "Tipo", "Referencia", "CPA (km)", "Lado", "Sector aprox.",
            "Rumbo (°)", "Vf (m/s)", "Vmax 1-min (kt)", "U10 sitio (m/s)", "Pmin (hPa)",
            "Delta P (hPa)", "Rmw (km)", "Holland B", "Baróm. inv. (m)", "Hs Young (m)", "Tp Young (s)",
        ],
        "seas_headers": ["Mes", "Total (TS+)", "Huracanes (Cat 1+)", "Huracanes Mayores (Cat 3+)"],
        "rose_headers": ["Sector (desde)", "Total (N)", "Frecuencia (%)", "Huracanes (Cat 1+)", "Mayores (Cat 3+)"],
        "audit_rows": {
            "n_eval": "Ciclones evaluados en campo paramétrico",
            "pct_rmw": "Proporción de Rmw estimado empíricamente (%)",
            "pct_pres": "Proporción de presión central estimada (%)",
            "holland_b": "Método parámetro B de Holland",
            "rmw_m": "Método respaldo Rmw",
            "vf_med": "Velocidad de traslación Vf mediana (m/s)",
            "vf_p90": "Velocidad de traslación Vf P90 (m/s)",
            "dang_pct": "Tránsitos por semicírculo peligroso (%)",
            "mk_tau": "Tendencia anual Kendall tau",
            "mk_p": "p-valor tendencia anual",
            "ts_slope": "Pendiente Theil-Sen (eventos/década)",
            "u10_status": "Estado ajuste POT-GPD U10",
            "u10_est": "Estimador POT-GPD U10",
            "u10_u": "Umbral POT U10 (m/s)",
            "u10_n": "Excedencias POT U10 (N)",
            "u10_xi": "Parámetro de forma xi (U10)",
            "u10_sig": "Parámetro de escala sigma (U10)",
            "u10_ks": "KS p-valor (U10)",
            "boot": "Réplicas bootstrap (exitosas / solicitadas)",
        },
        "months": ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"],
        "sides": {"dangerous": "Peligroso", "navigable": "Navegable", "unknown": "--"},
        "types": {"historical_benchmark": "Histórico", "synthetic_design": "Sintético"},
        "severities": {"critical": "CRÍTICA", "warning": "ADVERTENCIA", "info": "INFO"},
    },
    "en": {
        "sheets": {
            "summary": "Summary",
            "radii": "Radii & Poisson",
            "recurrence": "Return Levels",
            "top_storms": "Top 10 Cyclones",
            "design": "Design Storms",
            "seasonality": "Seasonality",
            "rose": "Approach Rose",
            "audit": "Audit",
        },
        "title": "CYCLONEREPORT — Tropical Cyclone Hazard Engineering Workbook",
        "meta_sec": "1. Document Control and Metadata",
        "alerts_sec": "2. Physical Validation and Engineering Alerts",
        "no_alerts": "No guardrail alerts were triggered in this run.",
        "attr_sec": "3. Data Attribution and Disclaimer",
        "attribution": (
            "Generated from NOAA IBTrACS v04r01 (Knapp et al., 2010; Gahtan et al., 2024). "
            "Parametric wind (Holland) and wave (Young) fields assume open-water conditions; "
            "use the extracted design storms to force dedicated coastal numerical models."
        ),
        "kv_headers": ["Parameter", "Value"],
        "alert_headers": ["Severity", "Code", "Title", "Message", "Recommendation"],
        "meta_labels": {
            "report_code": "Report ID",
            "project_id": "Project ID",
            "site_name": "Study site",
            "client_name": "Client",
            "coords": "Coordinates (lat, lon)",
            "hemisphere": "Hemisphere",
            "basins": "Basin(s) within primary radius",
            "data_source": "Track dataset source",
            "period": "Analyzed period (satellite era)",
            "n_years": "Effective record length (yr)",
            "primary_r": "Primary climatology radius (km)",
            "param_r": "Parametric evaluation radius (km)",
            "config_hash": "Configuration hash",
            "generated_utc": "Generation date (UTC)",
        },
        "radii_headers": [
            "Radius (km)", "Total", "TS", "Cat 1", "Cat 2", "Cat 3", "Cat 4", "Cat 5",
            "Rate TS+ (ev/yr)", "Tr TS+ (yr)", "Rate Cat 1+ (ev/yr)", "Tr Cat 1+ (yr)",
            "P(Cat1+, 50yr) %", "Rate Cat 3+ (ev/yr)", "Tr Cat 3+ (yr)", "P(Cat3+, 50yr) %",
        ],
        "rec_headers": [
            "Tr (yr)", "U10 10-min (m/s)", "U10 95% CI Low (m/s)", "U10 95% CI High (m/s)",
            "V 1-min (m/s)", "V 1-min (kt)", "Delta P (hPa)", "Delta P CI Low (hPa)",
            "Delta P CI High (hPa)", "Inverse barometer (m)",
        ],
        "top_headers": [
            "#", "Season", "Name", "Basin", "Site peak time (UTC)", "CPA (km)", "Side",
            "Approach sector", "Storm Vmax (kt)", "Pmin (hPa)", "Rmw (km)", "Site U10 (m/s)",
            "Site V1min (kt)", "Inv. barom. (m)", "Site Hs Young (m)", "h >= 34 kt", "h >= 64 kt",
            "Empirical Tr (yr)",
        ],
        "design_headers": [
            "Scenario ID", "Type", "Reference", "CPA (km)", "Side", "Approach sector",
            "Heading (°)", "Vf (m/s)", "Vmax 1-min (kt)", "Site U10 (m/s)", "Pmin (hPa)",
            "Delta P (hPa)", "Rmw (km)", "Holland B", "Inv. barom. (m)", "Hs Young (m)", "Tp Young (s)",
        ],
        "seas_headers": ["Month", "All (TS+)", "Hurricanes (Cat 1+)", "Major Hurricanes (Cat 3+)"],
        "rose_headers": ["Approach sector", "Total (N)", "Frequency (%)", "Hurricanes (Cat 1+)", "Major (Cat 3+)"],
        "audit_rows": {
            "n_eval": "Cyclones evaluated parametrically",
            "pct_rmw": "Fraction of empirically estimated Rmw (%)",
            "pct_pres": "Fraction of estimated central pressure (%)",
            "holland_b": "Holland B parameter method",
            "rmw_m": "Rmw fallback method",
            "vf_med": "Median forward speed Vf (m/s)",
            "vf_p90": "P90 forward speed Vf (m/s)",
            "dang_pct": "Passages on dangerous semicircle (%)",
            "mk_tau": "Annual trend Kendall tau",
            "mk_p": "Annual trend p-value",
            "ts_slope": "Theil-Sen slope (events/decade)",
            "u10_status": "POT-GPD U10 fit status",
            "u10_est": "POT-GPD U10 estimator",
            "u10_u": "POT U10 threshold (m/s)",
            "u10_n": "POT U10 exceedances (N)",
            "u10_xi": "Shape parameter xi (U10)",
            "u10_sig": "Scale parameter sigma (U10)",
            "u10_ks": "KS p-value (U10)",
            "boot": "Bootstrap replicas (successful / requested)",
        },
        "months": ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
        "sides": {"dangerous": "Dangerous", "navigable": "Navigable", "unknown": "--"},
        "types": {"historical_benchmark": "Historical", "synthetic_design": "Synthetic"},
        "severities": {"critical": "CRITICAL", "warning": "WARNING", "info": "INFO"},
    },
    "fr": {
        "sheets": {
            "summary": "Synthèse",
            "radii": "Rayons & Poisson",
            "recurrence": "Périodes de Retour",
            "top_storms": "Top 10 Cyclones",
            "design": "Cyclones Projet",
            "seasonality": "Saisonnalité",
            "rose": "Rose d'Approche",
            "audit": "Audit",
        },
        "title": "CYCLONEREPORT — Classeur Technique d'Aléa Cyclonique Tropical",
        "meta_sec": "1. Fiche de Contrôle et Métadonnées",
        "alerts_sec": "2. Validation Physique et Alertes d'Ingénierie",
        "no_alerts": "Aucune alerte n'a été déclenchée lors de cette exécution.",
        "attr_sec": "3. Attribution des Données et Clause de Non-Responsabilité",
        "attribution": (
            "Généré à partir de NOAA IBTrACS v04r01 (Knapp et al., 2010 ; Gahtan et al., 2024). "
            "Les champs paramétriques de vent (Holland) et de houle (Young) supposent des conditions au large ; "
            "utiliser les scénarios de projet pour forcer des modèles hydrodynamiques locaux."
        ),
        "kv_headers": ["Paramètre", "Valeur"],
        "alert_headers": ["Sévérité", "Code", "Titre", "Message", "Recommandation"],
        "meta_labels": {
            "report_code": "Référence du rapport",
            "project_id": "Identifiant projet",
            "site_name": "Site d'étude",
            "client_name": "Client",
            "coords": "Coordonnées (lat, lon)",
            "hemisphere": "Hémisphère",
            "basins": "Bassin(s) dans le rayon principal",
            "data_source": "Source des trajectoires",
            "period": "Période analysée (ère satellitaire)",
            "n_years": "Durée effective (ans)",
            "primary_r": "Rayon principal climatologique (km)",
            "param_r": "Rayon d'évaluation paramétrique (km)",
            "config_hash": "Empreinte de configuration",
            "generated_utc": "Date de génération (UTC)",
        },
        "radii_headers": [
            "Rayon (km)", "Total", "TS", "Cat 1", "Cat 2", "Cat 3", "Cat 4", "Cat 5",
            "Taux TS+ (év/an)", "Tr TS+ (ans)", "Taux Cat 1+ (év/an)", "Tr Cat 1+ (ans)",
            "P(Cat1+, 50a) %", "Taux Cat 3+ (év/an)", "Tr Cat 3+ (ans)", "P(Cat3+, 50a) %",
        ],
        "rec_headers": [
            "Tr (ans)", "U10 10-min (m/s)", "U10 IC 95% Inf. (m/s)", "U10 IC 95% Sup. (m/s)",
            "V 1-min (m/s)", "V 1-min (kt)", "Delta P (hPa)", "Delta P IC Inf. (hPa)",
            "Delta P IC Sup. (hPa)", "Baromètre inverse (m)",
        ],
        "top_headers": [
            "#", "Saison", "Nom", "Bassin", "Pic sur site (UTC)", "CPA (km)", "Côté",
            "Secteur approche", "Vmax cyclone (kt)", "Pmin (hPa)", "Rmw (km)", "U10 site (m/s)",
            "V1min site (kt)", "Barom. inv. (m)", "Hs site Young (m)", "h >= 34 kt", "h >= 64 kt",
            "Tr empirique (ans)",
        ],
        "design_headers": [
            "ID Scénario", "Type", "Référence", "CPA (km)", "Côté", "Secteur approche",
            "Cap (°)", "Vf (m/s)", "Vmax 1-min (kt)", "U10 site (m/s)", "Pmin (hPa)",
            "Delta P (hPa)", "Rmw (km)", "Holland B", "Barom. inv. (m)", "Hs Young (m)", "Tp Young (s)",
        ],
        "seas_headers": ["Mois", "Total (TS+)", "Ouragans (Cat 1+)", "Ouragans Majeurs (Cat 3+)"],
        "rose_headers": ["Secteur (provenance)", "Total (N)", "Fréquence (%)", "Ouragans (Cat 1+)", "Majeurs (Cat 3+)"],
        "audit_rows": {
            "n_eval": "Cyclones évalués paramétriquement",
            "pct_rmw": "Proportion de Rmw estimés empiriquement (%)",
            "pct_pres": "Proportion de pression centrale estimée (%)",
            "holland_b": "Méthode du paramètre B de Holland",
            "rmw_m": "Méthode de secours Rmw",
            "vf_med": "Vitesse de déplacement Vf médiane (m/s)",
            "vf_p90": "Vitesse de déplacement Vf P90 (m/s)",
            "dang_pct": "Passages côté dangereux (%)",
            "mk_tau": "Tendance annuelle Kendall tau",
            "mk_p": "p-valeur tendance annuelle",
            "ts_slope": "Pente Theil-Sen (événements/décennie)",
            "u10_status": "Statut ajustement POT-GPD U10",
            "u10_est": "Estimateur POT-GPD U10",
            "u10_u": "Seuil POT U10 (m/s)",
            "u10_n": "Dépassements POT U10 (N)",
            "u10_xi": "Paramètre de forme xi (U10)",
            "u10_sig": "Paramètre d'échelle sigma (U10)",
            "u10_ks": "KS p-valeur (U10)",
            "boot": "Répliques bootstrap (réussies / demandées)",
        },
        "months": ["Jan", "Fév", "Mar", "Avr", "Mai", "Juin", "Juil", "Aoû", "Sep", "Oct", "Nov", "Déc"],
        "sides": {"dangerous": "Dangereux", "navigable": "Maniable", "unknown": "--"},
        "types": {"historical_benchmark": "Historique", "synthetic_design": "Synthétique"},
        "severities": {"critical": "CRITIQUE", "warning": "AVERTISSEMENT", "info": "INFO"},
    },
}


def _clean_num(val: Any) -> float | int | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        f = float(val)
        if not math.isfinite(f):
            return None
        return int(f) if isinstance(val, int) else f
    except (TypeError, ValueError):
        return None


def _loc_sector(sec: Any, lang: str) -> str:
    if not sec:
        return "--"
    txt = str(sec)
    return txt.replace("W", "O") if lang in {"es", "fr"} else txt


def _style_table(
    ws: Any,
    header_row: int,
    last_row: int,
    n_cols: int,
    num_formats: dict[int, str] | None = None,
) -> None:
    thin = Side(style="thin", color=_BORDER)
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    hdr_fill = PatternFill("solid", fgColor=_NAVY)
    zebra_fill = PatternFill("solid", fgColor=_LIGHT_BG)
    hdr_font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
    body_font = Font(name="Calibri", size=10, color="1E293B")

    for c in range(1, n_cols + 1):
        cell = ws.cell(row=header_row, column=c)
        cell.fill = hdr_fill
        cell.font = hdr_font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = border
    ws.row_dimensions[header_row].height = 24

    for r in range(header_row + 1, last_row + 1):
        is_even = (r - header_row) % 2 == 0
        for c in range(1, n_cols + 1):
            cell = ws.cell(row=r, column=c)
            cell.font = body_font
            cell.border = border
            if is_even:
                cell.fill = zebra_fill
            if num_formats and c in num_formats and isinstance(cell.value, (int, float)):
                cell.number_format = num_formats[c]
                cell.alignment = Alignment(horizontal="right", vertical="center")
            elif isinstance(cell.value, (int, float)):
                cell.alignment = Alignment(horizontal="right", vertical="center")
            else:
                cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)

    ws.freeze_panes = ws.cell(row=header_row + 1, column=1).coordinate


def _autofit(ws: Any, min_w: int = 10, max_w: int = 46) -> None:
    for col in ws.columns:
        col_letter = get_column_letter(col[0].column)
        longest = max(
            (len(str(cell.value or "")) for cell in col if cell.value is not None),
            default=min_w,
        )
        ws.column_dimensions[col_letter].width = max(min_w, min(longest + 3, max_w))


def export_excel_workbook(
    source: TCResult | dict[str, Any] | str | Path,
    output_path: str | Path,
    *,
    language: str = "es",
    report_code: str = "TC-DRAFT",
) -> Path:
    """Genera un libro Excel (.xlsx) localizado con 8 pestañas técnicas."""
    if isinstance(source, TCResult):
        payload = source.to_dict()
    elif isinstance(source, (str, Path)):
        payload = load_tc_results_json(source)
    else:
        payload = source

    lang = language.lower() if language.lower() in _EXCEL_I18N else "es"
    t = _EXCEL_I18N[lang]
    sh = t["sheets"]

    wb = Workbook()
    meta = payload.get("metadata") or {}
    clim = payload.get("climatology") or {}
    rec = payload.get("recurrence") or {}
    param_sum = (payload.get("parametric") or {}).get("summary") or {}
    branding = meta.get("branding") or {}
    coords = meta.get("coordinates") or {}

    # 1. RESUMEN
    ws_sum = wb.active
    ws_sum.title = sh["summary"]
    ws_sum["A1"] = t["title"]
    ws_sum["A1"].font = Font(name="Calibri", size=14, bold=True, color=_NAVY)
    ws_sum.merge_cells("A1:E1")

    ws_sum["A3"] = t["meta_sec"]
    ws_sum["A3"].font = Font(name="Calibri", size=11, bold=True, color=_NAVY)
    ws_sum.cell(row=4, column=1, value=t["kv_headers"][0])
    ws_sum.cell(row=4, column=2, value=t["kv_headers"][1])

    ml = t["meta_labels"]
    basins_txt = ", ".join(meta.get("basins_in_primary_radius") or []) or "--"
    meta_rows = [
        (ml["report_code"], report_code),
        (ml["project_id"], meta.get("project_id")),
        (ml["site_name"], meta.get("site_name")),
        (ml["client_name"], branding.get("client_name") or "--"),
        (ml["coords"], f"{coords.get('lat', 0):.4f}, {coords.get('lon', 0):.4f}"),
        (ml["hemisphere"], meta.get("hemisphere")),
        (ml["basins"], basins_txt),
        (ml["data_source"], meta.get("data_source")),
        (ml["period"], f"{meta.get('start_year')}–{meta.get('end_year')}"),
        (ml["n_years"], _clean_num(meta.get("n_years"))),
        (ml["primary_r"], _clean_num(meta.get("primary_radius_km"))),
        (ml["param_r"], _clean_num(meta.get("parametric_radius_km"))),
        (ml["config_hash"], meta.get("config_hash")),
        (ml["generated_utc"], datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")),
    ]
    r_idx = 5
    for k, v in meta_rows:
        ws_sum.cell(row=r_idx, column=1, value=k)
        ws_sum.cell(row=r_idx, column=2, value=v)
        r_idx += 1
    _style_table(ws_sum, 4, r_idx - 1, 2, num_formats={2: "0"})

    r_idx += 1
    ws_sum.cell(row=r_idx, column=1, value=t["alerts_sec"]).font = Font(name="Calibri", size=11, bold=True, color=_NAVY)
    r_idx += 1
    alerts = localize_alerts((payload.get("guardrails") or {}).get("alerts", []), lang)
    if alerts:
        hdr_row = r_idx
        for ci, h in enumerate(t["alert_headers"], 1):
            ws_sum.cell(row=hdr_row, column=ci, value=h)
        r_idx += 1
        sev_pal = {"critical": (_CRIT_BG, _CRIT_FG), "warning": (_WARN_BG, _WARN_FG), "info": (_INFO_BG, _INFO_FG)}
        for a in alerts:
            sev = str(a.get("severity", "info"))
            vals = [t["severities"].get(sev, sev.upper()), a.get("code"), a.get("title"), a.get("message"), a.get("recommendation")]
            for ci, v in enumerate(vals, 1):
                ws_sum.cell(row=r_idx, column=ci, value=v)
            r_idx += 1
        _style_table(ws_sum, hdr_row, r_idx - 1, 5)
        for row_i, a in enumerate(alerts, start=hdr_row + 1):
            bg, fg = sev_pal.get(str(a.get("severity", "info")), (_INFO_BG, _INFO_FG))
            c1 = ws_sum.cell(row=row_i, column=1)
            c1.fill = PatternFill("solid", fgColor=bg)
            c1.font = Font(name="Calibri", size=10, bold=True, color=fg)
            c1.alignment = Alignment(horizontal="center", vertical="center")
    else:
        ws_sum.cell(row=r_idx, column=1, value=t["no_alerts"]).font = Font(italic=True, color=_SLATE)
        r_idx += 1

    r_idx += 1
    ws_sum.cell(row=r_idx, column=1, value=t["attr_sec"]).font = Font(name="Calibri", size=11, bold=True, color=_NAVY)
    ws_sum.cell(row=r_idx + 1, column=1, value=t["attribution"]).font = Font(size=9, italic=True, color=_SLATE)
    ws_sum.merge_cells(start_row=r_idx + 1, start_column=1, end_row=r_idx + 1, end_column=5)
    ws_sum.cell(row=r_idx + 1, column=1).alignment = Alignment(wrap_text=True)
    ws_sum.row_dimensions[r_idx + 1].height = 36
    ws_sum.freeze_panes = None
    _autofit(ws_sum, max_w=54)

    # 2. RADIOS Y POISSON
    ws_r = wb.create_sheet(sh["radii"])
    ws_r.append(t["radii_headers"])
    for row in clim.get("radii_matrix", []):
        cc = row.get("category_counts") or {}
        gr = row.get("groups") or {}
        g_ts = gr.get("all_ts_plus") or {}
        g_c1 = gr.get("hurricane_cat1_plus") or {}
        g_c3 = gr.get("major_cat3_plus") or {}
        ws_r.append([
            _clean_num(row.get("radius_km")),
            _clean_num(row.get("total_storms")),
            _clean_num(cc.get("TS", 0)),
            _clean_num(cc.get("Cat 1", 0)),
            _clean_num(cc.get("Cat 2", 0)),
            _clean_num(cc.get("Cat 3", 0)),
            _clean_num(cc.get("Cat 4", 0)),
            _clean_num(cc.get("Cat 5", 0)),
            _clean_num(g_ts.get("rate_per_year")),
            _clean_num(g_ts.get("return_period_years")),
            _clean_num(g_c1.get("rate_per_year")),
            _clean_num(g_c1.get("return_period_years")),
            _clean_num((g_c1.get("lifespan_prob_pct") or {}).get("50")),
            _clean_num(g_c3.get("rate_per_year")),
            _clean_num(g_c3.get("return_period_years")),
            _clean_num((g_c3.get("lifespan_prob_pct") or {}).get("50")),
        ])
    _style_table(
        ws_r, 1, ws_r.max_row, len(t["radii_headers"]),
        num_formats={
            1: "0", 2: "0", 3: "0", 4: "0", 5: "0", 6: "0", 7: "0", 8: "0",
            9: "0.000", 10: "0.0", 11: "0.000", 12: "0.0", 13: "0.0",
            14: "0.000", 15: "0.0", 16: "0.0",
        },
    )
    _autofit(ws_r)

    # 3. PERIODOS DE RETORNO EN SITIO
    ws_rec = wb.create_sheet(sh["recurrence"])
    ws_rec.append(t["rec_headers"])
    for row in rec.get("master_return_table") or []:
        ws_rec.append([
            _clean_num(row.get("return_period")),
            _clean_num(row.get("wind_10min_ms")),
            _clean_num(row.get("wind_10min_ci_low")),
            _clean_num(row.get("wind_10min_ci_high")),
            _clean_num(row.get("wind_1min_ms")),
            _clean_num(row.get("wind_1min_kt")),
            _clean_num(row.get("delta_p_hpa")),
            _clean_num(row.get("delta_p_ci_low")),
            _clean_num(row.get("delta_p_ci_high")),
            _clean_num(row.get("ib_surge_m")),
        ])
    _style_table(
        ws_rec, 1, ws_rec.max_row, len(t["rec_headers"]),
        num_formats={1: "0", 2: "0.00", 3: "0.00", 4: "0.00", 5: "0.00", 6: "0.0", 7: "0.0", 8: "0.0", 9: "0.0", 10: "0.00"},
    )
    _autofit(ws_rec)

    # 4. TOP 10 CICLONES
    ws_top = wb.create_sheet(sh["top_storms"])
    ws_top.append(t["top_headers"])
    for st in payload.get("top_storms") or []:
        ws_top.append([
            _clean_num(st.get("rank")),
            _clean_num(st.get("season")),
            st.get("name"),
            st.get("basin"),
            st.get("peak_site_time_utc"),
            _clean_num(st.get("cpa_dist_km")),
            t["sides"].get(str(st.get("side", "unknown")), str(st.get("side"))),
            _loc_sector(st.get("approach_sector"), lang),
            _clean_num(st.get("storm_vmax_1min_kt")),
            _clean_num(st.get("storm_pmin_hpa")),
            _clean_num(st.get("rmw_km")),
            _clean_num(st.get("site_wind_10min_ms")),
            _clean_num(st.get("site_wind_1min_kt")),
            _clean_num(st.get("site_ib_surge_m")),
            _clean_num(st.get("young_hs_site_est_m")),
            _clean_num(st.get("hours_above_34kt")),
            _clean_num(st.get("hours_above_64kt")),
            _clean_num(st.get("empirical_return_period_years")),
        ])
    _style_table(
        ws_top, 1, ws_top.max_row, len(t["top_headers"]),
        num_formats={
            1: "0", 2: "0", 6: "0.0", 9: "0.0", 10: "0.0", 11: "0.0",
            12: "0.00", 13: "0.0", 14: "0.00", 15: "0.00", 16: "0.0", 17: "0.0", 18: "0.0",
        },
    )
    _autofit(ws_top)

    # 5. HURACANES DE DISEÑO
    ws_des = wb.create_sheet(sh["design"])
    ws_des.append(t["design_headers"])
    for sc in payload.get("design_storms") or []:
        ws_des.append([
            sc.get("scenario_id"),
            t["types"].get(str(sc.get("type", "")), str(sc.get("type", ""))),
            sc.get("label"),
            _clean_num(sc.get("cpa_dist_km")),
            t["sides"].get(str(sc.get("side", "unknown")), str(sc.get("side"))),
            _loc_sector(sc.get("approach_sector"), lang),
            _clean_num(sc.get("heading_deg")),
            _clean_num(sc.get("vf_ms")),
            _clean_num(sc.get("vmax_1min_kt")),
            _clean_num(sc.get("site_u10_ms")),
            _clean_num(sc.get("pmin_hpa")),
            _clean_num(sc.get("delta_p_hpa")),
            _clean_num(sc.get("rmw_km")),
            _clean_num(sc.get("holland_b")),
            _clean_num(sc.get("ib_surge_m")),
            _clean_num(sc.get("young_hs_m")),
            _clean_num(sc.get("young_tp_s")),
        ])
    _style_table(
        ws_des, 1, ws_des.max_row, len(t["design_headers"]),
        num_formats={
            4: "0.0", 7: "0.0", 8: "0.00", 9: "0.0", 10: "0.00", 11: "0.0",
            12: "0.0", 13: "0.0", 14: "0.00", 15: "0.00", 16: "0.00", 17: "0.0",
        },
    )
    _autofit(ws_des)

    # 6. ESTACIONALIDAD
    ws_se = wb.create_sheet(sh["seasonality"])
    ws_se.append(t["seas_headers"])
    seas = clim.get("seasonality") or {}
    for m_idx in range(1, 13):
        key = str(m_idx)
        ws_se.append([
            t["months"][m_idx - 1],
            _clean_num((seas.get("monthly_all") or {}).get(key, 0)),
            _clean_num((seas.get("monthly_hurricanes") or {}).get(key, 0)),
            _clean_num((seas.get("monthly_major") or {}).get(key, 0)),
        ])
    _style_table(ws_se, 1, ws_se.max_row, 4, num_formats={2: "0", 3: "0", 4: "0"})
    _autofit(ws_se)

    # 7. ROSA DE APROXIMACIÓN
    ws_ro = wb.create_sheet(sh["rose"])
    ws_ro.append(t["rose_headers"])
    for sec in clim.get("approach_rose") or []:
        ws_ro.append([
            _loc_sector(sec.get("sector"), lang),
            _clean_num(sec.get("count_all")),
            _clean_num(sec.get("pct_all")),
            _clean_num(sec.get("count_hurricanes")),
            _clean_num(sec.get("count_major")),
        ])
    _style_table(ws_ro, 1, ws_ro.max_row, 5, num_formats={2: "0", 3: "0.0", 4: "0", 5: "0"})
    _autofit(ws_ro)

    # 8. AUDITORÍA
    ws_au = wb.create_sheet(sh["audit"])
    ws_au.append(t["kv_headers"])
    kin = clim.get("kinematics") or {}
    vf = kin.get("forward_speed_ms") or {}
    tr = (clim.get("annual_series") or {}).get("trend") or {}
    w_fit = rec.get("wind_u10") or {}
    boot = w_fit.get("bootstrap") or {}
    ar = t["audit_rows"]
    audit_entries = [
        (ar["n_eval"], _clean_num(param_sum.get("n_storms_evaluated"))),
        (ar["pct_rmw"], _clean_num(param_sum.get("pct_rmw_estimated"))),
        (ar["pct_pres"], _clean_num(param_sum.get("pct_pres_estimated"))),
        (ar["holland_b"], param_sum.get("holland_b_method")),
        (ar["rmw_m"], param_sum.get("rmw_fallback_method")),
        (ar["vf_med"], _clean_num(vf.get("median"))),
        (ar["vf_p90"], _clean_num(vf.get("p90"))),
        (ar["dang_pct"], _clean_num(kin.get("dangerous_side_pct"))),
        (ar["mk_tau"], _clean_num(tr.get("kendall_tau"))),
        (ar["mk_p"], _clean_num(tr.get("p_value"))),
        (ar["ts_slope"], _clean_num(tr.get("slope_per_decade"))),
        (ar["u10_status"], w_fit.get("status")),
        (ar["u10_est"], w_fit.get("estimator_used")),
        (ar["u10_u"], _clean_num(w_fit.get("threshold"))),
        (ar["u10_n"], _clean_num(w_fit.get("n_exceedances"))),
        (ar["u10_xi"], _clean_num(w_fit.get("shape"))),
        (ar["u10_sig"], _clean_num(w_fit.get("scale"))),
        (ar["u10_ks"], _clean_num(w_fit.get("ks_pvalue"))),
        (
            ar["boot"],
            f"{boot.get('n_successful')} / {boot.get('n_requested')}" if boot else "--",
        ),
    ]
    for label, val in audit_entries:
        ws_au.append([label, val])
    _style_table(ws_au, 1, ws_au.max_row, 2, num_formats={2: "0.000"})
    _autofit(ws_au)

    dest = Path(output_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    wb.save(dest)
    return dest