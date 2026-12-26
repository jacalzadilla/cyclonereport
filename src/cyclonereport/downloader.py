"""Descarga HTTPS y caché compartida de archivos CSV NOAA IBTrACS v04r01."""

from __future__ import annotations

import logging
import time
from pathlib import Path

import requests

from cyclonereport.config import CycloneConfig

logger = logging.getLogger(__name__)

IBTRACS_V04R01_BASE_URL = (
    "https://www.ncei.noaa.gov/data/"
    "international-best-track-archive-for-climate-stewardship-ibtracs/"
    "v04r01/access/csv"
)

# Cajas geográficas aproximadas con margen amplio para capturar ciclones fronterizos
_BASIN_BBOXES: dict[str, tuple[float, float, float, float]] = {
    # basin: (lat_min, lat_max, lon_min, lon_max) en [-180, 180]
    "NA": (0.0, 70.0, -105.0, 10.0),
    "EP": (0.0, 55.0, -180.0, -75.0),
    "WP": (0.0, 65.0, 95.0, 180.0),
    "NI": (0.0, 35.0, 35.0, 105.0),
    "SI": (-55.0, 0.0, 20.0, 140.0),
    "SP": (-55.0, 0.0, 130.0, 180.0),
    "SA": (-55.0, 0.0, -75.0, 20.0),
}


def detect_basins_for_coordinates(lat: float, lon: float) -> list[str]:
    """Detecta la(s) cuenca(s) IBTrACS relevante(s) para (lat, lon), incluyendo fronteras."""
    norm_lon = ((lon + 180.0) % 360.0) - 180.0
    matched: list[str] = []

    for basin, (lat_min, lat_max, lon_min, lon_max) in _BASIN_BBOXES.items():
        if lat_min <= lat <= lat_max and lon_min <= norm_lon <= lon_max:
            matched.append(basin)

    # Pacífico Sur al este del meridiano 180° (Polinesia Francesa, etc.: lon en [-180, -110])
    if -55.0 <= lat <= 0.0 and -180.0 <= norm_lon <= -110.0 and "SP" not in matched:
        matched.append("SP")

    # Cerca del Ecuador (|lat| <= 6°), incluir cuencas adyacentes del otro hemisferio
    if abs(lat) <= 6.0 and not matched:
        matched.extend(["WP", "SP"] if norm_lon >= 100.0 or norm_lon <= -120.0 else ["NA", "EP"])

    if not matched:
        # Respaldo seguro: si no coincide con ninguna caja, el archivo ALL cubre todo
        return ["ALL"]

    return matched


def _ibtracs_filename(tag: str) -> str:
    return f"ibtracs.{tag}.list.v04r01.csv"


def _is_cache_fresh(path: Path, max_age_days: int | None) -> bool:
    if not path.exists() or path.stat().st_size == 0:
        return False
    if max_age_days is None or max_age_days <= 0:
        return True
    age_days = (time.time() - path.stat().st_mtime) / 86400.0
    return age_days <= float(max_age_days)


def download_ibtracs_csv(
    tag: str,
    cache_dir: Path,
    *,
    force_download: bool = False,
    max_age_days: int | None = 30,
    timeout_s: int = 60,
) -> Path:
    """Descarga (con escritura atómica .part) y cachea un archivo CSV de IBTrACS v04r01."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    filename = _ibtracs_filename(tag)
    dest_path = cache_dir / filename

    if not force_download and _is_cache_fresh(dest_path, max_age_days):
        logger.info("Usando IBTrACS en caché: %s", dest_path)
        return dest_path

    url = f"{IBTRACS_V04R01_BASE_URL}/{filename}"
    tmp_path = dest_path.with_suffix(".csv.part")
    logger.info("Descargando NOAA IBTrACS v04r01 (%s) desde %s...", tag, url)

    try:
        with requests.get(url, stream=True, timeout=timeout_s) as resp:
            resp.raise_for_status()
            total_bytes = int(resp.headers.get("Content-Length", 0) or 0)
            downloaded = 0
            next_log_mb = 10

            with tmp_path.open("wb") as fh:
                for chunk in resp.iter_content(chunk_size=1024 * 256):
                    if not chunk:
                        continue
                    fh.write(chunk)
                    downloaded += len(chunk)
                    if total_bytes > 0 and downloaded >= next_log_mb * 1024 * 1024:
                        pct = 100.0 * downloaded / total_bytes
                        logger.info(
                            "  Descarga %s: %.1f / %.1f MB (%.0f%%)",
                            filename,
                            downloaded / (1024 * 1024),
                            total_bytes / (1024 * 1024),
                            pct,
                        )
                        next_log_mb += 10

        tmp_path.replace(dest_path)
        size_mb = dest_path.stat().st_size / (1024 * 1024)
        logger.info("IBTrACS guardado en caché: %s (%.1f MB)", dest_path, size_mb)
        return dest_path

    except Exception as exc:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        # Si existía una copia previa en caché, usarla como respaldo offline antes de fallar
        if dest_path.exists() and dest_path.stat().st_size > 0 and not force_download:
            logger.warning(
                "Error al actualizar %s (%s); usando copia previa en caché.",
                filename,
                exc,
            )
            return dest_path
        raise RuntimeError(f"No se pudo descargar IBTrACS '{filename}': {exc}") from exc


def resolve_ibtracs_files(
    cfg: CycloneConfig,
    *,
    local_csv_path: str | Path | None = None,
    force_download: bool = False,
) -> list[Path]:
    """Resuelve los archivos CSV IBTrACS necesarios según dataset_scope y coordenadas."""
    if local_csv_path is not None:
        local = Path(local_csv_path)
        if not local.exists():
            raise FileNotFoundError(f"No existe el archivo IBTrACS local: {local}")
        logger.info("Usando archivo IBTrACS local: %s", local)
        return [local]

    scope = str(cfg.data.get("dataset_scope", "since1980"))
    max_age = cfg.data.get("cache_max_age_days", 30)
    cache_dir = cfg.env.ibtracs_cache_dir

    if scope == "since1980":
        tags = ["since1980"]
    elif scope == "ALL":
        tags = ["ALL"]
    elif scope == "basin":
        basin_opt = str(cfg.data.get("basin", "auto"))
        tags = detect_basins_for_coordinates(cfg.lat, cfg.lon) if basin_opt == "auto" else [basin_opt]
    else:
        raise ValueError(f"dataset_scope no soportado: {scope!r}")

    return [
        download_ibtracs_csv(
            tag=tag,
            cache_dir=cache_dir,
            force_download=force_download,
            max_age_days=max_age,
        )
        for tag in tags
    ]