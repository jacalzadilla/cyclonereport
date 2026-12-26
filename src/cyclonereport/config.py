"""Carga y validación de YAML, overrides CLI, hash de configuración y variables .env."""

from __future__ import annotations

import copy
import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

VALID_LANGUAGES = {"es", "en", "fr"}
VALID_SCOPES = {"since1980", "basin", "ALL"}
VALID_BASINS = {"auto", "NA", "EP", "WP", "NI", "SI", "SP", "SA"}
VALID_WIND_AVERAGING = {"10min", "1min"}
VALID_HOLLAND_B = {"vickery2000", "holland2008", "fixed"}
VALID_RMW_FALLBACK = {"willoughby2004", "knaff2007"}
VALID_BASEMAPS = {"osm", "coastline", "none"}

DEFAULT_PLOTTING_CONFIG: dict[str, Any] = {
    "basemap": "osm",
    "osm_zoom": "auto",
    "regional_extent_deg": 6.0,
    "local_extent_deg": 2.5,
    "coast_resolution": "auto",
}

DEFAULT_BRANDING_CONFIG: dict[str, Any] = {
    "company_name": "CycloneReport",
    "company_tagline": "Ingeniería Costera y Amenaza de Ciclones Tropicales",
    "company_contact": None,
    "author_name": None,
    "client_name": None,
    "client_reference": None,
    "logo_path": None,
    "logo_width_cm": 3.6,
    "client_logo_path": None,
    "client_logo_width_cm": 3.0,
}


@dataclass(frozen=True)
class RuntimeEnv:
    """Rutas y binarios locales resueltos desde .env o variables de entorno."""

    cache_dir: Path
    ibtracs_cache_dir: Path
    registry_db: Path
    pdflatex_bin: str


@dataclass
class CycloneConfig:
    """Configuración validada e inmutable a nivel de hash para una corrida."""

    project: dict[str, Any]
    data: dict[str, Any]
    analysis: dict[str, Any]
    guardrails: dict[str, Any]
    plotting: dict[str, Any]
    branding: dict[str, Any]
    output: dict[str, Any]
    env: RuntimeEnv
    config_hash: str

    @property
    def project_id(self) -> str:
        return str(self.project["id"])

    @property
    def site_name(self) -> str:
        return str(self.project["site_name"])

    @property
    def lat(self) -> float:
        return float(self.project["coordinates"]["lat"])

    @property
    def lon(self) -> float:
        return float(self.project["coordinates"]["lon"])

    @property
    def language(self) -> str:
        return str(self.project["language"]).lower()

    @property
    def radii_km(self) -> list[float]:
        return [float(r) for r in self.analysis["radii_km"]]

    @property
    def primary_radius_km(self) -> float:
        return float(self.analysis["primary_radius_km"])

    @property
    def parametric_radius_km(self) -> float:
        return float(self.analysis["parametric_radius_km"])

    @property
    def max_search_radius_km(self) -> float:
        return max(max(self.radii_km), self.parametric_radius_km)

    def to_raw_dict(self) -> dict[str, Any]:
        return {
            "project": self.project,
            "data": self.data,
            "analysis": self.analysis,
            "guardrails": self.guardrails,
            "plotting": self.plotting,
            "branding": self.branding,
            "output": self.output,
        }


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """Fusiona diccionarios recursivamente sin mutar los originales."""
    merged = copy.deepcopy(base)
    for key, val in override.items():
        if isinstance(val, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], val)
        else:
            merged[key] = copy.deepcopy(val)
    return merged


def compute_config_hash(raw: dict[str, Any]) -> str:
    """Calcula un hash SHA-256 determinista (12 hex) de la configuración efectiva."""
    serialized = json.dumps(raw, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()[:12].upper()


def load_runtime_env(env_path: str | Path | None = None) -> RuntimeEnv:
    """Carga variables de entorno (.env) y asegura los directorios de caché."""
    if env_path is not None:
        load_dotenv(dotenv_path=Path(env_path), override=False)
    else:
        load_dotenv(override=False)

    cache_raw = os.getenv("SHARED_CACHE_DIR", "data/cache").strip() or "data/cache"
    cache_dir = Path(cache_raw).expanduser().resolve()
    ibtracs_cache_dir = cache_dir / "ibtracs"
    ibtracs_cache_dir.mkdir(parents=True, exist_ok=True)

    reg_raw = (
        os.getenv("CYCLONEREPORT_REGISTRY_DB", "output/cyclonereport_registry.sqlite").strip()
        or "output/cyclonereport_registry.sqlite"
    )
    registry_db = Path(reg_raw).expanduser()
    pdflatex_bin = os.getenv("PDFLATEX_BIN", "pdflatex").strip() or "pdflatex"

    return RuntimeEnv(
        cache_dir=cache_dir,
        ibtracs_cache_dir=ibtracs_cache_dir,
        registry_db=registry_db,
        pdflatex_bin=pdflatex_bin,
    )


def validate_config(raw: dict[str, Any]) -> None:
    """Valida rangos físicos y opciones permitidas antes de iniciar descargas."""
    proj = raw.get("project") or {}
    coords = proj.get("coordinates") or {}
    lat = coords.get("lat")
    lon = coords.get("lon")
    if lat is None or not (-90.0 <= float(lat) <= 90.0):
        raise ValueError(f"Latitud inválida: {lat!r} (debe estar entre -90 y 90).")
    if lon is None or not (-180.0 <= float(lon) <= 180.0):
        raise ValueError(f"Longitud inválida: {lon!r} (debe estar entre -180 y 180).")

    lang = str(proj.get("language", "es")).lower()
    if lang not in VALID_LANGUAGES:
        raise ValueError(f"Idioma no soportado: {lang!r}. Opciones: {sorted(VALID_LANGUAGES)}")

    data = raw.get("data") or {}
    scope = str(data.get("dataset_scope", "since1980"))
    if scope not in VALID_SCOPES:
        raise ValueError(f"dataset_scope inválido: {scope!r}. Opciones: {sorted(VALID_SCOPES)}")

    basin = str(data.get("basin", "auto"))
    if basin not in VALID_BASINS:
        raise ValueError(f"Cuenca inválida: {basin!r}. Opciones: {sorted(VALID_BASINS)}")

    start_year = int(data.get("start_year", 1980))
    end_year = data.get("end_year")
    if start_year < 1842:
        raise ValueError(f"start_year fuera de rango IBTrACS: {start_year}")
    if end_year is not None and int(end_year) < start_year:
        raise ValueError(f"end_year ({end_year}) no puede ser menor que start_year ({start_year}).")

    analysis = raw.get("analysis") or {}
    radii = analysis.get("radii_km") or []
    if not radii or any(float(r) <= 0 for r in radii):
        raise ValueError(f"analysis.radii_km debe contener radios positivos: {radii!r}")

    if float(analysis.get("primary_radius_km", 0)) <= 0:
        raise ValueError("analysis.primary_radius_km debe ser positivo.")
    if float(analysis.get("parametric_radius_km", 0)) <= 0:
        raise ValueError("analysis.parametric_radius_km debe ser positivo.")

    wind_avg = str(analysis.get("wind_averaging_output", "10min")).lower()
    if wind_avg not in VALID_WIND_AVERAGING:
        raise ValueError(f"wind_averaging_output inválido: {wind_avg!r}")

    hb = str(analysis.get("holland_b_method", "vickery2000")).lower()
    if hb not in VALID_HOLLAND_B:
        raise ValueError(f"holland_b_method inválido: {hb!r}")

    rmw_m = str(analysis.get("rmw_fallback_method", "willoughby2004")).lower()
    if rmw_m not in VALID_RMW_FALLBACK:
        raise ValueError(f"rmw_fallback_method inválido: {rmw_m!r}")

    rps = analysis.get("return_periods") or []
    if not rps or any(float(tr) <= 1.0 for tr in rps):
        raise ValueError(f"analysis.return_periods debe contener valores > 1 año: {rps!r}")

    basemap = str((raw.get("plotting") or {}).get("basemap", "osm")).lower()
    if basemap not in VALID_BASEMAPS:
        raise ValueError(f"plotting.basemap inválido: {basemap!r}")


def _resolve_default_yaml(default_config_path: str | Path) -> Path:
    """Localiza config/default_tc.yaml relativo al CWD o a la raíz del repositorio."""
    candidate = Path(default_config_path)
    if candidate.exists():
        return candidate
    repo_candidate = Path(__file__).resolve().parents[2] / default_config_path
    if repo_candidate.exists():
        return repo_candidate
    raise FileNotFoundError(
        f"No se encontró la configuración base '{default_config_path}' ni en '{repo_candidate}'."
    )


def load_config(
    user_config_path: str | Path | None = None,
    default_config_path: str | Path = "config/default_tc.yaml",
    env_path: str | Path | None = None,
    overrides: dict[str, Any] | None = None,
) -> CycloneConfig:
    """Carga default_tc.yaml, aplica YAML de usuario y overrides CLI, valida y genera hash."""
    default_file = _resolve_default_yaml(default_config_path)
    with default_file.open("r", encoding="utf-8") as fh:
        raw: dict[str, Any] = yaml.safe_load(fh) or {}

    if user_config_path is not None:
        with Path(user_config_path).open("r", encoding="utf-8") as fh:
            user_raw = yaml.safe_load(fh) or {}
        raw = _deep_merge(raw, user_raw)

    if overrides:
        raw = _deep_merge(raw, overrides)

    # Normalizar secciones y orden de listas numéricas
    raw["project"]["language"] = str(raw["project"].get("language", "es")).lower()
    raw["plotting"] = _deep_merge(DEFAULT_PLOTTING_CONFIG, raw.get("plotting") or {})
    raw["plotting"]["basemap"] = str(raw["plotting"]["basemap"]).lower()
    raw["branding"] = _deep_merge(DEFAULT_BRANDING_CONFIG, raw.get("branding") or {})

    radii = sorted({float(r) for r in raw["analysis"]["radii_km"]})
    raw["analysis"]["radii_km"] = [int(r) if r.is_integer() else r for r in radii]
    rps = sorted({float(tr) for tr in raw["analysis"]["return_periods"]})
    raw["analysis"]["return_periods"] = [int(tr) if tr.is_integer() else tr for tr in rps]

    # Si start_year < 1980 y el usuario dejó since1980 por defecto, promover automáticamente a basin
    if int(raw["data"].get("start_year", 1980)) < 1980 and raw["data"].get("dataset_scope") == "since1980":
        raw["data"]["dataset_scope"] = "basin"

    validate_config(raw)

    return CycloneConfig(
        project=raw["project"],
        data=raw["data"],
        analysis=raw["analysis"],
        guardrails=raw["guardrails"],
        plotting=raw["plotting"],
        branding=raw["branding"],
        output=raw["output"],
        env=load_runtime_env(env_path),
        config_hash=compute_config_hash(raw),
    )