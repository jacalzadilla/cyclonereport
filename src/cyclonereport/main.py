"""Punto de entrada principal (CLI sin YAML obligatorio y orquestador del pipeline)."""

from __future__ import annotations

import argparse
import logging
import re
import sys
import time
import unicodedata
from pathlib import Path
from typing import Any

from cyclonereport.analysis.pipeline import (
    TCResult,
    load_tc_results_json,
    run_cyclone_pipeline,
)
from cyclonereport.config import VALID_LANGUAGES, load_config, load_runtime_env
from cyclonereport.downloader import resolve_ibtracs_files
from cyclonereport.loaders import load_ibtracs_for_site
from cyclonereport.plotting.generator import generate_all_figures
from cyclonereport.reporting.builder import LatexBuildResult, build_latex_report
from cyclonereport.reporting.excel_exporter import export_excel_workbook
from cyclonereport.reporting.exporter import BundleExportResult, export_engineering_bundle
from cyclonereport.reporting.registry import build_report_code, register_report

logger = logging.getLogger(__name__)


def _setup_logging(verbose: bool = False) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s | %(levelname)-7s | %(message)s",
        datefmt="%H:%M:%S",
        force=True,
    )


def _slugify_id(text: str, max_len: int = 28) -> str:
    norm = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^A-Za-z0-9]+", "-", norm).strip("-").upper()
    return (slug[:max_len].strip("-")) or "SITE"


def _parse_number_list(raw_values: list[str] | None) -> list[int | float] | None:
    """Acepta '--radii 50 100 200' o '--radii 50,100,200'."""
    if not raw_values:
        return None
    parsed: list[int | float] = []
    for item in raw_values:
        for token in item.split(","):
            token = token.strip()
            if token:
                val = float(token)
                parsed.append(int(val) if val.is_integer() else val)
    return parsed or None


def _resolve_target_languages(lang_arg: str | None, default_lang: str) -> list[str]:
    if not lang_arg:
        return [default_lang]
    raw = lang_arg.strip().lower()
    if raw == "all":
        return ["es", "en", "fr"]
    langs = [tok.strip() for tok in raw.split(",") if tok.strip()]
    invalid = [l for l in langs if l not in VALID_LANGUAGES]
    if invalid:
        raise ValueError(f"Idioma(s) no soportado(s): {invalid}. Use es, en, fr o all.")
    return list(dict.fromkeys(langs))


def _build_cli_overrides(args: argparse.Namespace) -> dict[str, Any]:
    """Traduce las banderas de consola a overrides sobre config/default_tc.yaml."""
    overrides: dict[str, Any] = {}

    # 1. Proyecto y coordenadas
    project: dict[str, Any] = {}
    coords: dict[str, float] = {}
    if args.lat is not None:
        coords["lat"] = float(args.lat)
    if args.lon is not None:
        coords["lon"] = float(args.lon)
    if coords:
        project["coordinates"] = coords

    if args.site_name is not None:
        project["site_name"] = args.site_name

    if args.project_id is not None:
        project["id"] = args.project_id
    elif args.config is None and (args.site_name is not None or coords):
        base_tag = (
            _slugify_id(args.site_name)
            if args.site_name
            else f"LAT{abs(coords.get('lat', 0)):.2f}_LON{abs(coords.get('lon', 0)):.2f}"
        )
        project["id"] = f"{base_tag}-TC"

    if args.lang is not None and args.lang.lower() in VALID_LANGUAGES:
        project["language"] = args.lang.lower()

    if project:
        overrides["project"] = project

    # 2. Datos IBTrACS
    data: dict[str, Any] = {}
    if args.scope is not None:
        data["dataset_scope"] = args.scope
    if args.basin is not None:
        data["basin"] = args.basin
    if args.start_year is not None:
        data["start_year"] = int(args.start_year)
    if args.end_year is not None:
        data["end_year"] = int(args.end_year)
    if args.min_wind_kt is not None:
        data["min_wind_kt"] = float(args.min_wind_kt)
    if args.include_et:
        data["include_extratropical"] = True
    if data:
        overrides["data"] = data

    # 3. Análisis y paramétrico
    analysis: dict[str, Any] = {}
    radii = _parse_number_list(args.radii)
    if radii is not None:
        analysis["radii_km"] = radii
    if args.primary_radius is not None:
        analysis["primary_radius_km"] = float(args.primary_radius)
    if args.parametric_radius is not None:
        analysis["parametric_radius_km"] = float(args.parametric_radius)
    rps = _parse_number_list(args.return_periods)
    if rps is not None:
        analysis["return_periods"] = rps
    if args.bootstrap is not None:
        analysis["bootstrap_iterations"] = int(args.bootstrap)
    if args.top_n is not None:
        analysis["top_n_storms"] = int(args.top_n)
    if analysis:
        overrides["analysis"] = analysis

    # 4. Gráficas y mapas
    plotting: dict[str, Any] = {}
    if args.basemap is not None:
        plotting["basemap"] = args.basemap
    if args.osm_zoom is not None:
        raw_z = str(args.osm_zoom).strip().lower()
        plotting["osm_zoom"] = "auto" if raw_z == "auto" else int(raw_z)
    if args.regional_extent is not None:
        plotting["regional_extent_deg"] = float(args.regional_extent)
    if args.local_extent is not None:
        plotting["local_extent_deg"] = float(args.local_extent)
    if plotting:
        overrides["plotting"] = plotting

    # 5. Branding de portada
    branding: dict[str, Any] = {}
    if args.client is not None:
        branding["client_name"] = args.client
    if args.client_ref is not None:
        branding["client_reference"] = args.client_ref
    if args.company is not None:
        branding["company_name"] = args.company
    if args.author is not None:
        branding["author_name"] = args.author
    if args.logo is not None:
        branding["logo_path"] = str(args.logo)
    if args.client_logo is not None:
        branding["client_logo_path"] = str(args.client_logo)
    if branding:
        overrides["branding"] = branding

    # 6. Salidas
    if args.output_dir is not None:
        overrides["output"] = {"directory": str(args.output_dir)}

    return overrides


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cyclonereport",
        description="Análisis global de climatología y amenaza de ciclones tropicales (NOAA IBTrACS v04r01).",
    )
    parser.add_argument("-c", "--config", type=Path, default=None, help="Archivo YAML del proyecto (opcional).")
    parser.add_argument(
        "--default-config",
        type=Path,
        default=Path("config/default_tc.yaml"),
        help="Plantilla YAML por defecto.",
    )
    parser.add_argument(
        "--from-json",
        type=Path,
        default=None,
        help="Recompila figuras/Excel/ZIP/PDF desde un tc_results.json previo sin recalcular.",
    )

    # Sitio y ventana temporal (sin necesidad de crear YAML)
    parser.add_argument("--lat", type=float, default=None, help="Latitud del sitio en grados decimales.")
    parser.add_argument("--lon", type=float, default=None, help="Longitud del sitio en grados decimales.")
    parser.add_argument("--site", "--site-name", dest="site_name", type=str, default=None, help="Nombre del sitio.")
    parser.add_argument("--id", "--project-id", dest="project_id", type=str, default=None, help="ID del proyecto / carpeta.")
    parser.add_argument("--start-year", type=int, default=None, help="Año inicial de análisis (defecto: 1980).")
    parser.add_argument("--end-year", type=int, default=None, help="Año final de análisis (defecto: último disponible).")
    parser.add_argument("--scope", choices=("since1980", "basin", "ALL"), default=None, help="Alcance de descarga IBTrACS.")
    parser.add_argument(
        "--basin",
        choices=("auto", "NA", "EP", "WP", "NI", "SI", "SP", "SA"),
        default=None,
        help="Cuenca IBTrACS cuando --scope basin.",
    )
    parser.add_argument("--min-wind-kt", type=float, default=None, help="Viento mínimo en kt (defecto: 34 = TS).")
    parser.add_argument("--include-et", action="store_true", help="Incluir fases extratropicales (ET).")
    parser.add_argument("--local-csv", type=Path, default=None, help="Ruta a un archivo CSV local de IBTrACS.")
    parser.add_argument("--force-download", action="store_true", help="Forzar re-descarga desde NOAA.")

    # Análisis
    parser.add_argument("--radii", nargs="+", default=None, help="Radios concéntricos en km (ej. 50,100,200,300).")
    parser.add_argument("--primary-radius", type=float, default=None, help="Radio principal de climatología (km).")
    parser.add_argument("--parametric-radius", type=float, default=None, help="Radio máximo paramétrico Holland (km).")
    parser.add_argument("--return-periods", nargs="+", default=None, help="Periodos de retorno (ej. 10,25,50,100,200).")
    parser.add_argument("--bootstrap", type=int, default=None, help="Número de réplicas bootstrap POT-GPD.")
    parser.add_argument("--top-n", type=int, default=None, help="Número de ciclones en el catálogo Top N.")

    # Idioma, mapas y branding
    parser.add_argument("--lang", type=str, default=None, help="Idioma(s): es, en, fr, lista (es,en) o all.")
    parser.add_argument("--format", choices=("pdf", "png"), default="pdf", help="Formato de figuras (defecto: pdf).")
    parser.add_argument("--basemap", choices=("osm", "coastline", "none"), default=None, help="Mapa base local.")
    parser.add_argument("--osm-zoom", type=str, default=None, help="Zoom OSM (entero 5-12 o 'auto').")
    parser.add_argument("--regional-extent", type=float, default=None, help="Semiancho del mapa regional (grados).")
    parser.add_argument("--local-extent", type=float, default=None, help="Semiancho del mapa local OSM (grados).")
    parser.add_argument("--client", type=str, default=None, help="Nombre del cliente para portada.")
    parser.add_argument("--client-ref", type=str, default=None, help="Referencia o contrato del cliente.")
    parser.add_argument("--company", type=str, default=None, help="Nombre de empresa/consultora.")
    parser.add_argument("--author", type=str, default=None, help="Nombre del autor/responsable.")
    parser.add_argument("--logo", type=Path, default=None, help="Ruta a logotipo principal (PDF/PNG).")
    parser.add_argument("--client-logo", type=Path, default=None, help="Ruta opcional a logotipo del cliente.")
    parser.add_argument("--output-dir", type=Path, default=None, help="Directorio raíz de salida.")

    # Flags de control de entregables
    parser.add_argument("--skip-figures", action="store_true", help="Reutiliza figuras existentes (útil con --from-json).")
    parser.add_argument("--no-pdf", action="store_true", help="Genera .tex sin invocar pdflatex.")
    parser.add_argument("--no-excel", action="store_true", help="Omite los libros Excel (.xlsx).")
    parser.add_argument("--no-geojson", action="store_true", help="Omite la capa GeoJSON.")
    parser.add_argument("--no-bundle", action="store_true", help="Omite data_bundle.zip.")
    parser.add_argument("--no-registry", action="store_true", help="Omite registro en SQLite.")
    parser.add_argument("-v", "--verbose", action="store_true", help="Activa logging detallado (DEBUG).")
    return parser


def _collect_existing_figures(figures_root: Path, lang: str, ext: str) -> dict[str, Path]:
    lang_dir = figures_root / lang
    names = (
        "fig01_regional_tracks",
        "fig02_local_tracks_osm",
        "fig03_seasonality_trend",
        "fig04_approach_rose",
        "fig05_radii_category_matrix",
        "fig06_radial_profiles",
        "fig07_site_recurrence",
    )
    suffix = f".{ext.lstrip('.')}"
    return {name: lang_dir / f"{name}{suffix}" for name in names}


def _print_console_summary(
    *,
    payload: dict[str, Any],
    json_path: Path | None,
    bundle_res: BundleExportResult | None,
    excel_by_lang: dict[str, Path],
    builds_by_lang: dict[str, LatexBuildResult],
    registered_codes: dict[str, str],
    registry_db: Path | None,
    elapsed_s: float,
    recompiled_from_json: bool,
) -> None:
    meta = payload.get("metadata") or {}
    clim = payload.get("climatology") or {}
    rec = payload.get("recurrence") or {}
    top = payload.get("top_storms") or []
    alerts = (payload.get("guardrails") or {}).get("alerts") or []

    sep = "=" * 78
    mode_tag = "RECOMPILADO DESDE JSON" if recompiled_from_json else "PIPELINE COMPLETO"
    print(f"\n{sep}")
    print(f"  CYCLONEREPORT ({mode_tag}) — {meta.get('site_name')} [{meta.get('project_id')}]")
    print(sep)
    coords = meta.get("coordinates") or {}
    print(
        f"  Coordenadas : {coords.get('lat', 0):.4f}, {coords.get('lon', 0):.4f} ({meta.get('hemisphere')}) | "
        f"Cuencas <= {meta.get('primary_radius_km', 200):.0f} km: {meta.get('basins_in_primary_radius')}"
    )
    print(
        f"  Periodo     : {meta.get('start_year')}-{meta.get('end_year')} ({meta.get('n_years')} años) | "
        f"Fuente: {meta.get('data_source')}"
    )

    print("\n  Matriz Poisson por radio:")
    for row in clim.get("radii_matrix", []):
        g = row["groups"]
        print(
            f"    R={row['radius_km']:>3} km | Total: {row['total_storms']:>3} | "
            f"Cat1+: {g['hurricane_cat1_plus']['count']:>2} (Tr={g['hurricane_cat1_plus']['return_period_years']}a, P50={g['hurricane_cat1_plus']['lifespan_prob_pct'].get('50')}%) | "
            f"Cat3+: {g['major_cat3_plus']['count']:>2} (Tr={g['major_cat3_plus']['return_period_years']}a)"
        )

    master = rec.get("master_return_table") or []
    if master:
        w_fit = rec.get("wind_u10") or {}
        print(
            f"\n  Recurrencia en sitio (POT-GPD {w_fit.get('estimator_used')}, "
            f"u={w_fit.get('threshold')} m/s, xi={w_fit.get('shape')}):"
        )
        for r in master:
            print(
                f"    Tr={r['return_period']:>3} años | U10={r['wind_10min_ms']:>5.2f} m/s "
                f"[{r['wind_10min_ci_low']} - {r['wind_10min_ci_high']}] | "
                f"V1min={r['wind_1min_kt']:>5.1f} kt | dP={r['delta_p_hpa']} hPa | IB={r['ib_surge_m']} m"
            )
    else:
        print("\n  Recurrencia en sitio: muestra insuficiente para extrapolación POT-GPD.")

    if top:
        print("\n  Top 3 ciclones históricos en el sitio:")
        for st in top[:3]:
            print(
                f"    #{st['rank']} {st['name']} ({st['season']}) | CPA={st['cpa_dist_km']:.1f} km ({st['side']}) | "
                f"U10={st['site_wind_10min_ms']:.1f} m/s | IB={st['site_ib_surge_m']:.2f} m | Hs={st['young_hs_site_est_m']:.1f} m"
            )

    if alerts:
        print("\n  Alertas activas:", ", ".join(f"[{a['severity'].upper()}] {a['code']}" for a in alerts))

    print("\n  Entregables generados:")
    if json_path:
        print(f"    JSON    : {json_path}")
    if bundle_res:
        print(f"    ZIP     : {bundle_res.zip_path} ({len(bundle_res.files_included)} archivos)")
        if bundle_res.geojson_path:
            print(f"    GeoJSON : {bundle_res.geojson_path}")
    for lang, xlsx in excel_by_lang.items():
        print(f"    Excel   : [{lang}] {xlsx}")
    for lang, bres in builds_by_lang.items():
        folio = registered_codes.get(lang, bres.report_code)
        target = bres.pdf_path if bres.compiled and bres.pdf_path else bres.tex_path
        status = "PDF OK" if bres.compiled else "Solo .tex"
        print(f"    Reporte : [{lang}] {folio} | {status} -> {target}")
    if registry_db:
        print(f"    SQLite  : {registry_db}")
    print(f"\n  Tiempo total: {elapsed_s:.1f} s")
    print(f"{sep}\n")


def _emit_deliverables(
    *,
    payload: dict[str, Any],
    run_dir: Path,
    json_path: Path | None,
    target_langs: list[str],
    args: argparse.Namespace,
    pdflatex_bin: str,
    registry_db: Path,
    export_excel_cfg: bool,
    export_geojson_cfg: bool,
    export_bundle_cfg: bool,
    compile_pdf_cfg: bool,
    branding_override: dict[str, Any] | None,
    basemap_override: str | None,
    osm_zoom_override: int | str | None,
) -> tuple[dict[str, Path], BundleExportResult | None, dict[str, LatexBuildResult], dict[str, str]]:
    meta = payload.get("metadata") or {}
    project_id = str(meta.get("project_id", "TC-STUDY"))
    safe_id = project_id.replace(" ", "_")
    config_hash = str(meta.get("config_hash", "000000"))
    figures_root = run_dir / "figures"

    codes_by_lang = {
        lang: build_report_code(project_id=project_id, language=lang, config_hash=config_hash)
        for lang in target_langs
    }

    # 1. Figuras vectoriales por idioma
    figures_by_lang: dict[str, dict[str, Path]] = {}
    for lang in target_langs:
        existing = _collect_existing_figures(figures_root, lang, args.format)
        if args.skip_figures and all(p.exists() for p in existing.values()):
            logger.info("Reutilizando figuras existentes (%s) en %s", lang, figures_root / lang)
            figures_by_lang[lang] = existing
        else:
            figures_by_lang[lang] = generate_all_figures(
                payload,
                figures_root,
                language=lang,
                basemap=basemap_override,
                osm_zoom=osm_zoom_override,
                ext=args.format,
            )

    # 2. Libros Excel localizados (8 pestañas)
    excel_by_lang: dict[str, Path] = {}
    if not args.no_excel and export_excel_cfg:
        for lang in target_langs:
            xlsx_path = run_dir / f"cyclonereport_{safe_id}_{lang}.xlsx"
            export_excel_workbook(
                payload,
                xlsx_path,
                language=lang,
                report_code=codes_by_lang[lang],
            )
            excel_by_lang[lang] = xlsx_path
            logger.info("Libro Excel (%s) generado: %s", lang, xlsx_path)

    # 3. Paquete de ingeniería (CSVs + GeoJSON + Excel -> data_bundle.zip)
    bundle_res: BundleExportResult | None = None
    if not args.no_bundle and export_bundle_cfg:
        bundle_res = export_engineering_bundle(
            payload,
            run_dir,
            export_geojson=(not args.no_geojson and export_geojson_cfg),
            extra_files=list(excel_by_lang.values()),
        )
        logger.info("Paquete de datos empaquetado: %s", bundle_res.zip_path)

    # 4. Reportes LaTeX / PDF por idioma
    builds_by_lang: dict[str, LatexBuildResult] = {}
    do_compile = (not args.no_pdf) and compile_pdf_cfg
    for lang in target_langs:
        builds_by_lang[lang] = build_latex_report(
            payload,
            figures_by_lang[lang],
            run_dir,
            language=lang,
            report_code=codes_by_lang[lang],
            compile_pdf=do_compile,
            pdflatex_bin=pdflatex_bin,
            branding_override=branding_override,
        )

    # 5. Registro en SQLite
    registered_codes: dict[str, str] = {}
    if not args.no_registry:
        for lang in target_langs:
            code = codes_by_lang[lang]
            bres = builds_by_lang[lang]
            register_report(
                registry_db,
                report_code=code,
                payload=payload,
                language=lang,
                pdf_path=bres.pdf_path if bres.compiled else None,
                excel_path=excel_by_lang.get(lang),
                bundle_path=bundle_res.zip_path if bundle_res else None,
                json_path=json_path,
            )
            registered_codes[lang] = code

    return excel_by_lang, bundle_res, builds_by_lang, registered_codes


def run_cli(argv: list[str] | None = None) -> int:
    t0 = time.perf_counter()
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    _setup_logging(args.verbose)

    cli_overrides = _build_cli_overrides(args)
    cli_branding = cli_overrides.get("branding")
    cli_plotting = cli_overrides.get("plotting") or {}

    # Modo rápido: recompilar entregables desde un tc_results.json existente
    if args.from_json is not None:
        json_file = Path(args.from_json).resolve()
        if not json_file.exists():
            logger.error("No existe el archivo JSON: %s", json_file)
            return 1

        payload = load_tc_results_json(json_file)
        env = load_runtime_env()
        default_lang = str((payload.get("metadata") or {}).get("language", "es"))
        target_langs = _resolve_target_languages(args.lang, default_lang)
        run_dir = json_file.parent

        excel_by_lang, bundle_res, builds_by_lang, registered_codes = _emit_deliverables(
            payload=payload,
            run_dir=run_dir,
            json_path=json_file,
            target_langs=target_langs,
            args=args,
            pdflatex_bin=env.pdflatex_bin,
            registry_db=env.registry_db,
            export_excel_cfg=True,
            export_geojson_cfg=True,
            export_bundle_cfg=True,
            compile_pdf_cfg=True,
            branding_override=cli_branding,
            basemap_override=cli_plotting.get("basemap"),
            osm_zoom_override=cli_plotting.get("osm_zoom"),
        )

        _print_console_summary(
            payload=payload,
            json_path=json_file,
            bundle_res=bundle_res,
            excel_by_lang=excel_by_lang,
            builds_by_lang=builds_by_lang,
            registered_codes=registered_codes,
            registry_db=None if args.no_registry else env.registry_db,
            elapsed_s=time.perf_counter() - t0,
            recompiled_from_json=True,
        )
        return 0

    # Modo completo: configuración -> descarga/caché IBTrACS -> motor -> entregables
    cfg = load_config(
        user_config_path=args.config,
        default_config_path=args.default_config,
        overrides=cli_overrides,
    )
    target_langs = _resolve_target_languages(args.lang, cfg.language)

    csv_files = resolve_ibtracs_files(
        cfg,
        local_csv_path=args.local_csv,
        force_download=args.force_download,
    )
    dataset = load_ibtracs_for_site(csv_files, cfg)
    result: TCResult = run_cyclone_pipeline(dataset, cfg)
    payload = result.to_dict()

    out_root = Path(cfg.output.get("directory", "output"))
    run_dir = out_root / cfg.project_id
    run_dir.mkdir(parents=True, exist_ok=True)

    json_path: Path | None = None
    if cfg.output.get("save_intermediate_json", True):
        json_path = result.save_json(run_dir / "tc_results.json")
        logger.info("Resultados intermedios guardados en: %s", json_path)

    excel_by_lang, bundle_res, builds_by_lang, registered_codes = _emit_deliverables(
        payload=payload,
        run_dir=run_dir,
        json_path=json_path,
        target_langs=target_langs,
        args=args,
        pdflatex_bin=cfg.env.pdflatex_bin,
        registry_db=cfg.env.registry_db,
        export_excel_cfg=bool(cfg.output.get("export_excel", True)),
        export_geojson_cfg=bool(cfg.output.get("export_geojson", True)),
        export_bundle_cfg=bool(cfg.output.get("export_data_bundle", True)),
        compile_pdf_cfg=bool(cfg.output.get("compile_pdf", True)),
        branding_override=None,
        basemap_override=None,
        osm_zoom_override=None,
    )

    _print_console_summary(
        payload=payload,
        json_path=json_path,
        bundle_res=bundle_res,
        excel_by_lang=excel_by_lang,
        builds_by_lang=builds_by_lang,
        registered_codes=registered_codes,
        registry_db=None if args.no_registry else cfg.env.registry_db,
        elapsed_s=time.perf_counter() - t0,
        recompiled_from_json=False,
    )
    return 0


def main() -> None:
    sys.exit(run_cli())


if __name__ == "__main__":
    main()