"""Renderizado Jinja2 (\BLOCK/\VAR) y compilación pdflatex con identidad climareport/extremereport."""

from __future__ import annotations

import logging
import math
import shutil
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from cyclonereport import __version__
from cyclonereport.analysis.guardrails import localize_alerts
from cyclonereport.analysis.pipeline import TCResult, load_tc_results_json

logger = logging.getLogger(__name__)


@dataclass
class LatexBuildResult:
    language: str
    report_code: str
    tex_path: Path
    pdf_path: Path | None
    compiled: bool
    log_path: Path | None = None


_WRAPPER_I18N: dict[str, dict[str, Any]] = {
    "es": {
        "babel_options": "spanish,es-tabla,es-nodecimaldot",
        "title": "Análisis de Amenaza de Ciclones Tropicales",
        "footer_credit": "Datos: NOAA IBTrACS v04r01 | OpenStreetMap",
        "page_label": "Página",
        "study_site_label": "Sitio de estudio",
        "client_label": "Cliente:",
        "subtitle_engine": "Generado automáticamente con CycloneReport",
        "analyzed_period_label": "Periodo analizado:",
        "to_word": "a",
        "folio_label": "Folio:",
        "generated_on_label": "Generado el",
        "sec_attribution": "Atribución de Datos y Descargo de Responsabilidad",
        "ibtracs_attribution_block": (
            "Este informe utiliza registros globales de trayectorias de ciclones tropicales "
            "del archivo NOAA International Best Track Archive for Climate Stewardship (IBTrACS v04r01; "
            "Knapp et al., 2010; Gahtan et al., 2024), distribuido por los National Centers for "
            "Environmental Information (NCEI / NOAA)."
        ),
        "sources_heading": "Fuentes de datos y productos empleados:",
        "osm_note": "cuando se emplea mapa base OSM",
        "licence_label": "Archivo oficial y documentación:",
        "disclaimer_heading": "Descargo de responsabilidad y alcance técnico",
        "disclaimer_scope": (
            "Los resultados presentados constituyen una caracterización climatológica y paramétrica "
            "automatizada en condiciones de mar abierto orientada a estudios de prefactibilidad e ingeniería. "
            "Los campos de viento (Holland), oleaje (Young) y barómetro inverso no sustituyen la modelación "
            "hidrodinámica y de oleaje en aguas someras ni la validación por un ingeniero especialista "
            "antes del diseño estructural definitivo."
        ),
        "sec_references": "Referencias Bibliográficas",
        "sides": {"dangerous": "Peligroso", "navigable": "Navegable", "unknown": "--"},
        "types": {"historical_benchmark": "Histórico", "synthetic_design": "Sintético"},
        "severities": {"critical": "CRÍTICA", "warning": "ADVERTENCIA", "info": "INFO"},
        "months": ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"],
        "trends": {
            "increasing": "Creciente (estadísticamente significativa, p < 0.05)",
            "decreasing": "Decreciente (estadísticamente significativa, p < 0.05)",
            "no_significant_trend": "Sin tendencia estadísticamente significativa (p >= 0.05)",
            "insufficient_data": "Datos insuficientes para prueba de tendencia",
        },
        "years_unit": "años",
    },
    "en": {
        "babel_options": "english",
        "title": "Tropical Cyclone Hazard Assessment",
        "footer_credit": "Data: NOAA IBTrACS v04r01 | OpenStreetMap",
        "page_label": "Page",
        "study_site_label": "Study site",
        "client_label": "Client:",
        "subtitle_engine": "Automatically generated with CycloneReport",
        "analyzed_period_label": "Analyzed period:",
        "to_word": "to",
        "folio_label": "Report ID:",
        "generated_on_label": "Generated on",
        "sec_attribution": "Data Attribution and Disclaimer",
        "ibtracs_attribution_block": (
            "This report uses global tropical cyclone best-track records from the NOAA "
            "International Best Track Archive for Climate Stewardship (IBTrACS v04r01; "
            "Knapp et al., 2010; Gahtan et al., 2024), distributed by the National Centers for "
            "Environmental Information (NCEI / NOAA)."
        ),
        "sources_heading": "Data sources and references:",
        "osm_note": "when the OSM basemap is enabled",
        "licence_label": "Official archive & documentation:",
        "disclaimer_heading": "Disclaimer and technical scope",
        "disclaimer_scope": (
            "The results presented herein represent an automated open-water climatological and parametric "
            "characterization intended for pre-feasibility and engineering support. Parametric wind (Holland), "
            "wave (Young), and inverse-barometer estimates do not replace dedicated shallow-water hydrodynamic "
            "and wave modeling or review by a licensed coastal engineer prior to final structural design."
        ),
        "sec_references": "References",
        "sides": {"dangerous": "Dangerous", "navigable": "Navigable", "unknown": "--"},
        "types": {"historical_benchmark": "Historical", "synthetic_design": "Synthetic"},
        "severities": {"critical": "CRITICAL", "warning": "WARNING", "info": "INFO"},
        "months": ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
        "trends": {
            "increasing": "Increasing (statistically significant, p < 0.05)",
            "decreasing": "Decreasing (statistically significant, p < 0.05)",
            "no_significant_trend": "No statistically significant trend (p >= 0.05)",
            "insufficient_data": "Insufficient data for trend testing",
        },
        "years_unit": "yr",
    },
    "fr": {
        "babel_options": "french",
        "title": "Évaluation de l'Aléa Cyclonique Tropical",
        "footer_credit": "Données : NOAA IBTrACS v04r01 | OpenStreetMap",
        "page_label": "Page",
        "study_site_label": "Site d'étude",
        "client_label": "Client :",
        "subtitle_engine": "Généré automatiquement avec CycloneReport",
        "analyzed_period_label": "Période analysée :",
        "to_word": "à",
        "folio_label": "Référence :",
        "generated_on_label": "Généré le",
        "sec_attribution": "Attribution des Données et Clause de Non-Responsabilité",
        "ibtracs_attribution_block": (
            "Ce rapport exploite les archives mondiales de trajectoires cycloniques NOAA "
            "International Best Track Archive for Climate Stewardship (IBTrACS v04r01 ; "
            "Knapp et al., 2010 ; Gahtan et al., 2024), diffusées par les National Centers for "
            "Environmental Information (NCEI / NOAA)."
        ),
        "sources_heading": "Sources de données et produits utilisés :",
        "osm_note": "lorsque le fond cartographique OSM est activé",
        "licence_label": "Archive officielle et documentation :",
        "disclaimer_heading": "Clause de non-responsabilité et portée technique",
        "disclaimer_scope": (
            "Les résultats présentés constituent une caractérisation climatologique et paramétrique "
            "automatisée au large destinée aux études de préfaisabilité et d'avant-projet. Les champs "
            "paramétriques de vent (Holland), de houle (Young) et de baromètre inverse ne remplacent pas "
            "une modélisation hydrodynamique côtière dédiée ni la validation par un ingénieur spécialiste "
            "avant tout dimensionnement définitif."
        ),
        "sec_references": "Références Bibliographiques",
        "sides": {"dangerous": "Dangereux", "navigable": "Maniable", "unknown": "--"},
        "types": {"historical_benchmark": "Historique", "synthetic_design": "Synthétique"},
        "severities": {"critical": "CRITIQUE", "warning": "AVERTISSEMENT", "info": "INFO"},
        "months": ["Jan", "Fév", "Mar", "Avr", "Mai", "Juin", "Juil", "Aoû", "Sep", "Oct", "Nov", "Déc"],
        "trends": {
            "increasing": "Croissante (statistiquement significative, p < 0,05)",
            "decreasing": "Décroissante (statistiquement significative, p < 0,05)",
            "no_significant_trend": "Aucune tendance statistiquement significative (p >= 0,05)",
            "insufficient_data": "Données insuffisantes pour le test de tendance",
        },
        "years_unit": "ans",
    },
}

_TEX_ESCAPE_MAP = {
    "\\": r"\textbackslash{}",
    "&": r"\&",
    "%": r"\%",
    "$": r"\$",
    "#": r"\#",
    "_": r"\_",
    "{": r"\{",
    "}": r"\}",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
}


def escape_tex(value: Any) -> str:
    """Escapa caracteres especiales de LaTeX en textos dinámicos."""
    if value is None:
        return "--"
    text = str(value)
    return "".join(_TEX_ESCAPE_MAP.get(ch, ch) for ch in text)


def fmt_num(value: Any, decimals: int = 2, fallback: str = "--") -> str:
    if value is None or isinstance(value, bool):
        return fallback
    try:
        f = float(value)
        if not math.isfinite(f):
            return fallback
        return f"{f:.{decimals}f}"
    except (TypeError, ValueError):
        return fallback


def _loc_sector_filter(value: Any, lang: str = "es") -> str:
    if not value:
        return "--"
    txt = str(value)
    return txt.replace("W", "O") if lang in {"es", "fr"} else txt


def _resolve_templates_dir(templates_dir: str | Path | None = None) -> Path:
    if templates_dir is not None:
        return Path(templates_dir).resolve()
    cwd_cand = Path("templates/latex")
    if cwd_cand.exists():
        return cwd_cand.resolve()
    return (Path(__file__).resolve().parents[3] / "templates" / "latex").resolve()


def _resolve_asset_posix(raw_path: str | None) -> str | None:
    if not raw_path:
        return None
    p = Path(raw_path)
    if p.exists():
        return p.resolve().as_posix()
    repo_p = Path(__file__).resolve().parents[3] / raw_path
    if repo_p.exists():
        return repo_p.resolve().as_posix()
    return None


def _resolve_default_logo(tpl_root: Path) -> str | None:
    """Detecta automáticamente templates/latex/assets/cyclonereport_logo.png (o .pdf)."""
    for filename in ("cyclonereport_logo.png", "cyclonereport_logo.pdf"):
        cand = tpl_root / "assets" / filename
        if cand.exists():
            return cand.resolve().as_posix()
    return None


def build_latex_report(
    source: TCResult | dict[str, Any] | str | Path,
    figures_map: dict[str, Path],
    output_dir: str | Path,
    *,
    language: str = "es",
    report_code: str = "TC-DRAFT",
    compile_pdf: bool = True,
    pdflatex_bin: str = "pdflatex",
    branding_override: dict[str, Any] | None = None,
    templates_dir: str | Path | None = None,
) -> LatexBuildResult:
    """Renderiza main.tex.j2 + body_<lang>.tex.j2 y compila PDF vía pdflatex."""
    if isinstance(source, TCResult):
        payload = source.to_dict()
    elif isinstance(source, (str, Path)):
        payload = load_tc_results_json(source)
    else:
        payload = source

    lang = language.lower() if language.lower() in _WRAPPER_I18N else "es"
    t = _WRAPPER_I18N[lang]
    tpl_root = _resolve_templates_dir(templates_dir)

    env = Environment(
        loader=FileSystemLoader(str(tpl_root)),
        block_start_string=r"\BLOCK{",
        block_end_string="}",
        variable_start_string=r"\VAR{",
        variable_end_string="}",
        comment_start_string=r"\#{",
        comment_end_string="}",
        line_statement_prefix="%%",
        line_comment_prefix="%#",
        trim_blocks=True,
        lstrip_blocks=True,
        autoescape=False,
        undefined=StrictUndefined,
    )
    env.filters["tex"] = escape_tex
    env.filters["fnum"] = fmt_num
    env.filters["sector"] = lambda s: _loc_sector_filter(s, lang)

    meta = dict(payload.get("metadata") or {})
    branding = dict(meta.get("branding") or {})
    if branding_override:
        branding.update({k: v for k, v in branding_override.items() if v is not None})

    logo_posix = _resolve_asset_posix(branding.get("logo_path")) or _resolve_default_logo(tpl_root)
    client_logo_posix = _resolve_asset_posix(branding.get("client_logo_path"))

    alerts_loc = localize_alerts((payload.get("guardrails") or {}).get("alerts", []), lang)
    figs_posix = {k: Path(v).resolve().as_posix() for k, v in figures_map.items()}

    clim = payload.get("climatology") or {}
    prim_r = float(meta.get("primary_radius_km", 200.0))
    prim_row = next(
        (r for r in clim.get("radii_matrix", []) if abs(float(r["radius_km"]) - prim_r) < 1e-6),
        None,
    )
    peak_m_idx = (clim.get("seasonality") or {}).get("peak_month")
    peak_month_name = t["months"][int(peak_m_idx) - 1] if peak_m_idx else "--"

    context: dict[str, Any] = {
        "lang": lang,
        "t": t,
        "engine_version": __version__,
        "body_template": f"body_{lang}.tex.j2",
        "report_code": report_code,
        "issue_date_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "meta": meta,
        "branding": branding,
        "logo_path": logo_posix,
        "client_logo_path": client_logo_posix,
        "clim": clim,
        "primary_row": prim_row,
        "peak_month_name": peak_month_name,
        "param": payload.get("parametric") or {},
        "rec": payload.get("recurrence") or {},
        "top_storms": payload.get("top_storms") or [],
        "design_storms": payload.get("design_storms") or [],
        "alerts": alerts_loc,
        "figs": figs_posix,
    }

    template = env.get_template("main.tex.j2")
    rendered_tex = template.render(**context)

    out_root = Path(output_dir)
    latex_dir = out_root / "latex" / lang
    latex_dir.mkdir(parents=True, exist_ok=True)
    safe_id = str(meta.get("project_id", "TC")).replace(" ", "_")
    stem = f"cyclonereport_{safe_id}_{lang}"
    tex_path = latex_dir / f"{stem}.tex"
    tex_path.write_text(rendered_tex, encoding="utf-8")

    pdf_dest = out_root / f"{stem}.pdf"
    log_path = latex_dir / f"{stem}.log"

    if not compile_pdf:
        return LatexBuildResult(
            language=lang,
            report_code=report_code,
            tex_path=tex_path,
            pdf_path=None,
            compiled=False,
            log_path=None,
        )

    cmd = [
        pdflatex_bin,
        "-interaction=nonstopmode",
        "-halt-on-error",
        tex_path.name,
    ]
    compiled_ok = False
    for pass_num in (1, 2):
        proc = subprocess.run(
            cmd,
            cwd=str(latex_dir),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        if proc.returncode != 0:
            logger.error(
                "Error compilando LaTeX (%s, pasada %d). Revisa el log: %s",
                lang,
                pass_num,
                log_path,
            )
            tail = "\n".join(proc.stdout.splitlines()[-25:])
            logger.error("Últimas líneas de pdflatex:\n%s", tail)
            compiled_ok = False
            break
        compiled_ok = True

    built_pdf = latex_dir / f"{stem}.pdf"
    if compiled_ok and built_pdf.exists():
        shutil.copy2(built_pdf, pdf_dest)
        logger.info("PDF (%s) generado: %s", lang, pdf_dest)
        return LatexBuildResult(
            language=lang,
            report_code=report_code,
            tex_path=tex_path,
            pdf_path=pdf_dest,
            compiled=True,
            log_path=log_path if log_path.exists() else None,
        )

    return LatexBuildResult(
        language=lang,
        report_code=report_code,
        tex_path=tex_path,
        pdf_path=None,
        compiled=False,
        log_path=log_path if log_path.exists() else None,
    )