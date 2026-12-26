"""Registro SQLite de folios unificados (TC-YYYYMMDD-XXXXXX-ES/EN/FR) y trazabilidad."""

from __future__ import annotations

import hashlib
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def build_report_code(
    *,
    project_id: str,
    language: str,
    config_hash: str,
    date_utc: datetime | None = None,
) -> str:
    """Genera el folio estandarizado TC-YYYYMMDD-XXXXXX-ES/EN/FR."""
    dt = date_utc or datetime.now(timezone.utc)
    ymd = dt.strftime("%Y%m%d")
    lang = language.strip().upper()
    seed = f"{project_id}|{config_hash}".encode("utf-8")
    short_hash = (
        config_hash[:6].upper()
        if len(config_hash) >= 6
        else hashlib.sha256(seed).hexdigest()[:6].upper()
    )
    return f"TC-{ymd}-{short_hash}-{lang}"


def _ensure_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS cyclone_reports (
            report_code TEXT PRIMARY KEY,
            created_utc TEXT NOT NULL,
            project_id TEXT NOT NULL,
            site_name TEXT NOT NULL,
            lat REAL NOT NULL,
            lon REAL NOT NULL,
            language TEXT NOT NULL,
            config_hash TEXT NOT NULL,
            start_year INTEGER,
            end_year INTEGER,
            primary_radius_km REAL,
            n_storms_primary INTEGER,
            u10_50 REAL,
            u10_100 REAL,
            top_storm_label TEXT,
            n_critical_alerts INTEGER,
            n_warning_alerts INTEGER,
            pdf_path TEXT,
            excel_path TEXT,
            bundle_path TEXT,
            json_path TEXT
        )
        """
    )
    conn.commit()


def _extract_tr_u10(payload: dict[str, Any], target_tr: int) -> float | None:
    for row in (payload.get("recurrence") or {}).get("master_return_table") or []:
        if int(row.get("return_period", -1)) == target_tr:
            val = row.get("wind_10min_ms")
            return float(val) if val is not None else None
    return None


def register_report(
    db_path: str | Path,
    *,
    report_code: str,
    payload: dict[str, Any],
    language: str,
    pdf_path: str | Path | None = None,
    excel_path: str | Path | None = None,
    bundle_path: str | Path | None = None,
    json_path: str | Path | None = None,
) -> str:
    """Inserta o actualiza (idempotente) un folio de cyclonereport en SQLite."""
    db_file = Path(db_path)
    db_file.parent.mkdir(parents=True, exist_ok=True)

    meta = payload.get("metadata") or {}
    coords = meta.get("coordinates") or {}
    clim = payload.get("climatology") or {}
    primary_r = float(meta.get("primary_radius_km", 200.0))
    prim_row = next(
        (r for r in clim.get("radii_matrix", []) if abs(float(r["radius_km"]) - primary_r) < 1e-6),
        None,
    )
    n_prim = int(prim_row["total_storms"]) if prim_row else 0

    top_storms = payload.get("top_storms") or []
    top_label = f"{top_storms[0]['name']} ({top_storms[0]['season']})" if top_storms else None
    gr = payload.get("guardrails") or {}

    with sqlite3.connect(db_file) as conn:
        _ensure_schema(conn)
        conn.execute(
            """
            INSERT INTO cyclone_reports (
                report_code, created_utc, project_id, site_name, lat, lon,
                language, config_hash, start_year, end_year, primary_radius_km,
                n_storms_primary, u10_50, u10_100, top_storm_label,
                n_critical_alerts, n_warning_alerts,
                pdf_path, excel_path, bundle_path, json_path
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(report_code) DO UPDATE SET
                created_utc = excluded.created_utc,
                u10_50 = excluded.u10_50,
                u10_100 = excluded.u10_100,
                top_storm_label = excluded.top_storm_label,
                pdf_path = COALESCE(excluded.pdf_path, cyclone_reports.pdf_path),
                excel_path = COALESCE(excluded.excel_path, cyclone_reports.excel_path),
                bundle_path = COALESCE(excluded.bundle_path, cyclone_reports.bundle_path),
                json_path = COALESCE(excluded.json_path, cyclone_reports.json_path)
            """,
            (
                report_code,
                datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                str(meta.get("project_id", "")),
                str(meta.get("site_name", "")),
                float(coords.get("lat", 0.0)),
                float(coords.get("lon", 0.0)),
                language.lower(),
                str(meta.get("config_hash", "")),
                int(meta.get("start_year", 1980)),
                int(meta.get("end_year", 1980)),
                primary_r,
                n_prim,
                _extract_tr_u10(payload, 50),
                _extract_tr_u10(payload, 100),
                top_label,
                int(gr.get("n_critical", 0)),
                int(gr.get("n_warning", 0)),
                str(Path(pdf_path).resolve()) if pdf_path else None,
                str(Path(excel_path).resolve()) if excel_path else None,
                str(Path(bundle_path).resolve()) if bundle_path else None,
                str(Path(json_path).resolve()) if json_path else None,
            ),
        )
        conn.commit()
    return report_code


def list_reports(db_path: str | Path, limit: int = 25) -> list[dict[str, Any]]:
    """Lista los últimos folios registrados ordenados por fecha descendente."""
    db_file = Path(db_path)
    if not db_file.exists():
        return []
    with sqlite3.connect(db_file) as conn:
        conn.row_factory = sqlite3.Row
        _ensure_schema(conn)
        rows = conn.execute(
            "SELECT * FROM cyclone_reports ORDER BY created_utc DESC LIMIT ?",
            (int(limit),),
        ).fetchall()
    return [dict(r) for r in rows]