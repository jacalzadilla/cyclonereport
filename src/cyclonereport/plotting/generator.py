"""Orquestador de figuras vectoriales trilingües (es, en, fr)."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from cyclonereport.plotting.climatology_plots import (
    plot_approach_rose,
    plot_radii_category_matrix,
    plot_seasonality_and_trend,
)
from cyclonereport.plotting.hazard_plots import (
    plot_radial_profiles,
    plot_site_recurrence_and_cpa,
)
from cyclonereport.plotting.tracks_map import (
    plot_local_tracks_osm,
    plot_regional_tracks,
)

logger = logging.getLogger(__name__)


def generate_all_figures(
    payload: dict[str, Any],
    figures_root: str | Path,
    *,
    language: str = "es",
    basemap: str | None = None,
    osm_zoom: int | str | None = None,
    ext: str = "png",
) -> dict[str, Path]:
    """Genera las 7 figuras vectoriales localizadas en <figures_root>/<lang>/."""
    lang = language.lower() if language.lower() in {"es", "en", "fr"} else "es"
    out_dir = Path(figures_root) / lang
    out_dir.mkdir(parents=True, exist_ok=True)
    suffix = f".{ext.lstrip('.')}"

    logger.info("Generando 7 figuras vectoriales (%s) en %s...", lang, out_dir)
    paths: dict[str, Path] = {
        "fig01_regional_tracks": plot_regional_tracks(
            payload, out_dir / f"fig01_regional_tracks{suffix}", language=lang
        ),
        "fig02_local_tracks_osm": plot_local_tracks_osm(
            payload,
            out_dir / f"fig02_local_tracks_osm{suffix}",
            language=lang,
            basemap=basemap,
            osm_zoom=osm_zoom,
        ),
        "fig03_seasonality_trend": plot_seasonality_and_trend(
            payload, out_dir / f"fig03_seasonality_trend{suffix}", language=lang
        ),
        "fig04_approach_rose": plot_approach_rose(
            payload, out_dir / f"fig04_approach_rose{suffix}", language=lang
        ),
        "fig05_radii_category_matrix": plot_radii_category_matrix(
            payload, out_dir / f"fig05_radii_category_matrix{suffix}", language=lang
        ),
        "fig06_radial_profiles": plot_radial_profiles(
            payload, out_dir / f"fig06_radial_profiles{suffix}", language=lang
        ),
        "fig07_site_recurrence": plot_site_recurrence_and_cpa(
            payload, out_dir / f"fig07_site_recurrence{suffix}", language=lang
        ),
    }
    return paths