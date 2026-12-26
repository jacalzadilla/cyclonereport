"""Empaquetado de data_bundle.zip (CSVs, GeoJSON de trayectorias, Excel y auditoría JSON)."""

from __future__ import annotations

import csv
import io
import json
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cyclonereport.analysis.pipeline import TCResult, load_tc_results_json


@dataclass
class BundleExportResult:
    zip_path: Path
    geojson_path: Path | None
    files_included: list[str]


def build_tracks_geojson(payload: dict[str, Any]) -> dict[str, Any]:
    """Construye una FeatureCollection GeoJSON con el sitio y las trayectorias filtradas."""
    meta = payload.get("metadata") or {}
    coords = meta.get("coordinates") or {}
    features: list[dict[str, Any]] = [
        {
            "type": "Feature",
            "geometry": {
                "type": "Point",
                "coordinates": [float(coords.get("lon", 0.0)), float(coords.get("lat", 0.0))],
            },
            "properties": {
                "feature_type": "study_site",
                "project_id": meta.get("project_id"),
                "site_name": meta.get("site_name"),
                "primary_radius_km": meta.get("primary_radius_km"),
                "period": f"{meta.get('start_year')}-{meta.get('end_year')}",
            },
        }
    ]

    for trk in payload.get("tracks_for_maps") or []:
        pts = trk.get("points") or []
        if len(pts) < 2:
            continue
        # Dividir en subsegmentos si cruza el antimeridiano ±180°
        line_parts: list[list[list[float]]] = [[]]
        for pt in pts:
            lon = float(pt["lon"])
            lat = float(pt["lat"])
            if line_parts[-1] and abs(lon - line_parts[-1][-1][0]) > 180.0:
                line_parts.append([])
            line_parts[-1].append([lon, lat])
        valid_parts = [p for p in line_parts if len(p) >= 2]
        if not valid_parts:
            continue

        geom = (
            {"type": "LineString", "coordinates": valid_parts[0]}
            if len(valid_parts) == 1
            else {"type": "MultiLineString", "coordinates": valid_parts}
        )
        features.append(
            {
                "type": "Feature",
                "geometry": geom,
                "properties": {
                    "feature_type": "cyclone_track",
                    "sid": trk.get("sid"),
                    "season": trk.get("season"),
                    "basin": trk.get("basin"),
                    "name": trk.get("name"),
                    "cpa_dist_km": trk.get("cpa_dist_km"),
                    "cpa_time_utc": trk.get("cpa_time_utc"),
                    "category_in_primary": trk.get("category_in_primary"),
                    "max_wind_in_primary_kt": trk.get("max_wind_in_primary_kt"),
                    "site_wind_10min_ms": trk.get("site_wind_10min_ms"),
                    "site_wind_1min_kt": trk.get("site_wind_1min_kt"),
                },
            }
        )

    return {"type": "FeatureCollection", "features": features}


def _rows_to_csv_bytes(rows: list[dict[str, Any]], fieldnames: list[str] | None = None) -> bytes:
    buf = io.StringIO()
    if not rows and not fieldnames:
        return b""
    cols = fieldnames or list(rows[0].keys())
    writer = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow(row)
    return buf.getvalue().encode("utf-8-sig")


def export_engineering_bundle(
    source: TCResult | dict[str, Any] | str | Path,
    output_dir: str | Path,
    *,
    export_geojson: bool = True,
    extra_files: list[Path] | None = None,
    zip_name: str = "data_bundle.zip",
) -> BundleExportResult:
    """Exporta CSVs de ingeniería, GeoJSON de trayectorias, auditoría y Excel dentro de un ZIP."""
    if isinstance(source, TCResult):
        payload = source.to_dict()
    elif isinstance(source, (str, Path)):
        payload = load_tc_results_json(source)
    else:
        payload = source

    out_root = Path(output_dir)
    out_root.mkdir(parents=True, exist_ok=True)
    zip_path = out_root / zip_name

    clim = payload.get("climatology") or {}
    rec = payload.get("recurrence") or {}

    # 1. Preparar tablas CSV planas
    radii_rows: list[dict[str, Any]] = []
    for r in clim.get("radii_matrix", []):
        cc = r.get("category_counts") or {}
        gr = r.get("groups") or {}
        g_ts = gr.get("all_ts_plus") or {}
        g_c1 = gr.get("hurricane_cat1_plus") or {}
        g_c3 = gr.get("major_cat3_plus") or {}
        radii_rows.append(
            {
                "radius_km": r.get("radius_km"),
                "total_storms": r.get("total_storms"),
                "TD": cc.get("TD", 0),
                "TS": cc.get("TS", 0),
                "Cat_1": cc.get("Cat 1", 0),
                "Cat_2": cc.get("Cat 2", 0),
                "Cat_3": cc.get("Cat 3", 0),
                "Cat_4": cc.get("Cat 4", 0),
                "Cat_5": cc.get("Cat 5", 0),
                "rate_ts_plus_yr": g_ts.get("rate_per_year"),
                "tr_ts_plus_yr": g_ts.get("return_period_years"),
                "rate_cat1_plus_yr": g_c1.get("rate_per_year"),
                "tr_cat1_plus_yr": g_c1.get("return_period_years"),
                "prob_cat1_50yr_pct": (g_c1.get("lifespan_prob_pct") or {}).get("50"),
                "rate_cat3_plus_yr": g_c3.get("rate_per_year"),
                "tr_cat3_plus_yr": g_c3.get("return_period_years"),
                "prob_cat3_50yr_pct": (g_c3.get("lifespan_prob_pct") or {}).get("50"),
            }
        )

    seas = clim.get("seasonality") or {}
    seas_rows = [
        {
            "month": m,
            "all_ts_plus": (seas.get("monthly_all") or {}).get(str(m), 0),
            "hurricanes_cat1_plus": (seas.get("monthly_hurricanes") or {}).get(str(m), 0),
            "major_cat3_plus": (seas.get("monthly_major") or {}).get(str(m), 0),
        }
        for m in range(1, 13)
    ]

    csv_artifacts: dict[str, bytes] = {
        "radii_poisson_matrix.csv": _rows_to_csv_bytes(radii_rows),
        "site_return_levels.csv": _rows_to_csv_bytes(
            rec.get("master_return_table") or [],
            fieldnames=[
                "return_period", "wind_10min_ms", "wind_10min_ci_low", "wind_10min_ci_high",
                "wind_1min_ms", "wind_1min_kt", "delta_p_hpa", "delta_p_ci_low",
                "delta_p_ci_high", "ib_surge_m",
            ],
        ),
        "top_storms_catalog.csv": _rows_to_csv_bytes(payload.get("top_storms") or []),
        "design_storms.csv": _rows_to_csv_bytes(payload.get("design_storms") or []),
        "seasonality_monthly.csv": _rows_to_csv_bytes(seas_rows),
        "approach_rose.csv": _rows_to_csv_bytes(clim.get("approach_rose") or []),
        "all_site_impacts.csv": _rows_to_csv_bytes(
            (payload.get("parametric") or {}).get("all_site_impacts") or []
        ),
    }

    audit_payload = {
        "metadata": payload.get("metadata"),
        "parametric_summary": (payload.get("parametric") or {}).get("summary"),
        "kinematics": clim.get("kinematics"),
        "annual_trend": (clim.get("annual_series") or {}).get("trend"),
        "wind_u10_fit": {
            k: v for k, v in (rec.get("wind_u10") or {}).items() if k != "empirical_points"
        },
        "guardrails": payload.get("guardrails"),
    }

    geojson_path: Path | None = None
    geojson_bytes: bytes | None = None
    if export_geojson:
        gj_obj = build_tracks_geojson(payload)
        geojson_bytes = json.dumps(gj_obj, ensure_ascii=False, indent=2).encode("utf-8")
        geojson_path = out_root / "cyclone_tracks.geojson"
        geojson_path.write_bytes(geojson_bytes)

    included: list[str] = []
    with zipfile.ZipFile(zip_path, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for fname, content in csv_artifacts.items():
            if content:
                zf.writestr(f"csv/{fname}", content)
                included.append(f"csv/{fname}")

        zf.writestr(
            "metadata_audit.json",
            json.dumps(audit_payload, ensure_ascii=False, indent=2).encode("utf-8"),
        )
        included.append("metadata_audit.json")

        if geojson_bytes is not None:
            zf.writestr("gis/cyclone_tracks.geojson", geojson_bytes)
            included.append("gis/cyclone_tracks.geojson")

        if extra_files:
            for extra in extra_files:
                extra_p = Path(extra)
                if extra_p.exists():
                    zf.write(extra_p, arcname=extra_p.name)
                    included.append(extra_p.name)

    return BundleExportResult(
        zip_path=zip_path,
        geojson_path=geojson_path,
        files_included=included,
    )