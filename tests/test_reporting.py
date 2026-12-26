"""Pruebas de folios TC-, SQLite, exportación Excel/GeoJSON y renderizado LaTeX trilingüe."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
from openpyxl import load_workbook

from cyclonereport.analysis.pipeline import load_tc_results_json, run_cyclone_pipeline
from cyclonereport.config import load_config
from cyclonereport.loaders import IBTrACSDataset, KT_TO_MS, WMO_10MIN_TO_1MIN_RATIO, classify_saffir_simpson
from cyclonereport.reporting.builder import build_latex_report, escape_tex
from cyclonereport.reporting.excel_exporter import export_excel_workbook
from cyclonereport.reporting.exporter import export_engineering_bundle
from cyclonereport.reporting.registry import build_report_code, list_reports, register_report


def _build_synthetic_dataset(n_storms: int = 18) -> IBTrACSDataset:
    rng = np.random.default_rng(7)
    rows: list[dict] = []
    for i in range(n_storms):
        season = 1982 + (i * 2)
        sid = f"{season}001N21273"
        offset_lat = float(rng.uniform(-0.8, 0.8))
        w_peak = float(rng.uniform(45.0, 135.0))
        p_min = float(max(910.0, 1010.0 - (w_peak / 6.7) ** (1.0 / 0.644)))

        for step, lon in enumerate((-85.5, -86.2, -86.85, -87.5)):
            t = pd.Timestamp(f"{season}-09-{10 + (i % 15):02d} {step * 6:02d}:00:00", tz="UTC")
            w_kt = w_peak if step in (1, 2) else max(35.0, w_peak - 15.0)
            rows.append(
                {
                    "sid": sid,
                    "season": season,
                    "basin": "NA",
                    "subbasin": "CS",
                    "name": f"TESTSTORM{i + 1}",
                    "iso_time": t,
                    "nature": "TS",
                    "lat": 21.16 + offset_lat,
                    "lon": lon,
                    "dist_km": 25.0,
                    "wind_1min_kt": w_kt,
                    "wind_1min_ms": w_kt * KT_TO_MS,
                    "wind_10min_kt": w_kt * WMO_10MIN_TO_1MIN_RATIO,
                    "wind_10min_ms": w_kt * KT_TO_MS * WMO_10MIN_TO_1MIN_RATIO,
                    "wind_source": "USA_1MIN",
                    "category": classify_saffir_simpson(w_kt),
                    "pres_hpa": p_min,
                    "rmw_km": 28.0 if i % 2 == 0 else np.nan,
                    "roci_km": 250.0,
                    "poci_hpa": 1013.0,
                    "r34_km": 180.0,
                    "r50_km": 100.0,
                    "r64_km": 55.0,
                    "storm_speed_kt": 12.0,
                    "storm_speed_ms": 6.2,
                    "storm_dir_deg": 270.0,
                    "dist2land_km": 10.0,
                }
            )

    tracks_df = pd.DataFrame(rows)
    meta = {
        "source": "NOAA IBTrACS v04r01 (synthetic test)",
        "source_files": ["synthetic.csv"],
        "dataset_scope": "since1980",
        "start_year": 1980,
        "end_year": 2020,
        "n_years": 41,
        "wind_standardization": "1-min / 10-min test",
    }
    return IBTrACSDataset(tracks=tracks_df, storms_summary=pd.DataFrame(), metadata=meta)


def test_escape_tex_and_report_code_format() -> None:
    assert escape_tex("Site_1 & 100% #A") == r"Site\_1 \& 100\% \#A"
    code = build_report_code(project_id="TEST-01", language="fr", config_hash="ABCDEF123456")
    assert code.startswith("TC-")
    assert code.endswith("-ABCDEF-FR")


def test_full_reporting_pipeline_trilingual_offline(tmp_path: Path) -> None:
    cfg = load_config(
        overrides={
            "project": {
                "id": "TEST-CANCUN",
                "site_name": "Cancún & Zona_Test",
                "coordinates": {"lat": 21.1619, "lon": -86.8515},
            },
            "analysis": {"bootstrap_iterations": 60, "random_seed": 42},
            "branding": {"client_name": "Cliente Prueba S.A."},
        }
    )
    ds = _build_synthetic_dataset(n_storms=18)
    result = run_cyclone_pipeline(ds, cfg)

    # 1. Serialización JSON round-trip
    json_path = result.save_json(tmp_path / "tc_results.json")
    reloaded = load_tc_results_json(json_path)
    assert reloaded["metadata"]["project_id"] == "TEST-CANCUN"
    assert len(reloaded["top_storms"]) == 10

    # 2. Libros Excel (8 pestañas en los 3 idiomas) + renderizado LaTeX sin compilar
    dummy_figs = {
        k: tmp_path / f"{k}.pdf"
        for k in (
            "fig01_regional_tracks",
            "fig02_local_tracks_osm",
            "fig03_seasonality_trend",
            "fig04_approach_rose",
            "fig05_radii_category_matrix",
            "fig06_radial_profiles",
            "fig07_site_recurrence",
        )
    }

    db_path = tmp_path / "registry.sqlite"
    excel_files: list[Path] = []

    for lang in ("es", "en", "fr"):
        code = build_report_code(
            project_id=cfg.project_id,
            language=lang,
            config_hash=cfg.config_hash,
        )
        xlsx = export_excel_workbook(
            reloaded,
            tmp_path / f"cyclonereport_{lang}.xlsx",
            language=lang,
            report_code=code,
        )
        wb = load_workbook(xlsx)
        assert len(wb.sheetnames) == 8
        excel_files.append(xlsx)

        build_res = build_latex_report(
            reloaded,
            dummy_figs,
            tmp_path,
            language=lang,
            report_code=code,
            compile_pdf=False,
        )
        assert build_res.tex_path.exists()
        tex_txt = build_res.tex_path.read_text(encoding="utf-8")
        assert r"\documentclass" in tex_txt
        assert code in tex_txt
        assert r"Cancún \& Zona\_Test" in tex_txt

        # Registro SQLite idempotente (dos inserciones del mismo folio -> 1 fila)
        register_report(db_path, report_code=code, payload=reloaded, language=lang, excel_path=xlsx)
        register_report(db_path, report_code=code, payload=reloaded, language=lang, excel_path=xlsx)

    rows = list_reports(db_path, limit=10)
    assert len(rows) == 3

    # 3. Exportación de paquete ZIP + GeoJSON
    bundle = export_engineering_bundle(
        reloaded,
        tmp_path,
        export_geojson=True,
        extra_files=excel_files,
    )
    assert bundle.zip_path.exists()
    assert bundle.geojson_path is not None and bundle.geojson_path.exists()

    gj = json.loads(bundle.geojson_path.read_text(encoding="utf-8"))
    assert gj["type"] == "FeatureCollection"
    assert gj["features"][0]["properties"]["feature_type"] == "study_site"
    assert len(gj["features"]) >= 2

    with zipfile.ZipFile(bundle.zip_path, "r") as zf:
        names = set(zf.namelist())
        assert "csv/site_return_levels.csv" in names
        assert "csv/design_storms.csv" in names
        assert "gis/cyclone_tracks.geojson" in names
        assert "metadata_audit.json" in names
        assert "cyclonereport_es.xlsx" in names