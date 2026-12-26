"""Pruebas de lectura IBTrACS, homogeneización de vientos (1-min/10-min) y filtro espacial."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from cyclonereport.config import load_config
from cyclonereport.downloader import detect_basins_for_coordinates
from cyclonereport.loaders import (
    WMO_10MIN_TO_1MIN_RATIO,
    WMO_3MIN_TO_1MIN_RATIO,
    classify_saffir_simpson,
    haversine_km,
    load_ibtracs_for_site,
)

_IBTRACS_HEADER = (
    "SID,SEASON,BASIN,SUBBASIN,NAME,ISO_TIME,NATURE,LAT,LON,"
    "WMO_WIND,WMO_PRES,WMO_AGENCY,DIST2LAND,LANDFALL,STORM_SPEED,STORM_DIR,"
    "USA_WIND,USA_PRES,USA_RMW,USA_ROCI,USA_POCI,USA_SSHS,USA_STATUS"
)
_IBTRACS_UNITS = (
    " ,Year, , , , , ,degrees_north,degrees_east,"
    "kts,mb, ,km,km,kts,degrees,kts,mb,nmile,nmile,mb, , "
)


def _write_sample_ibtracs(path: Path) -> Path:
    rows = [
        _IBTRACS_HEADER,
        _IBTRACS_UNITS,
        # 1) Huracán NA con USA_WIND (verifica que BASIN='NA' no se convierta en NaN)
        "2005289N18282,2005,NA,CS,WILMA,2005-10-21 12:00:00,TS,20.8,-86.9,130,926,nhc,10,0,5,330,130,926,15,200,1012,4,HU",
        "2005289N18282,2005,NA,CS,WILMA,2005-10-21 18:00:00,TS,21.1,-86.8,125,930,nhc,0,0,5,350,125,930,16,200,1012,4,HU",
        # 2) Sistema sin USA_WIND -> respaldo WMO_WIND de 10 min (tokyo -> / 0.88)
        "2019001N21273,2019,WP,WP,WMO_TEST,2019-08-10 00:00:00,TS,21.2,-86.8,88,960,tokyo,50,50,10,290, , , , , , , ",
        "2019001N21273,2019,WP,WP,WMO_TEST,2019-08-10 06:00:00,TS,21.5,-87.2,88,960,tokyo,20,20,10,290, , , , , , , ",
        # 3) Sistema sin USA_WIND con agencia IMD (3 min -> / 0.93)
        "2020001N21273,2020,NI,BB,IMD_TEST,2020-05-15 00:00:00,TS,21.0,-86.7,93,965,newdelhi,30,30,8,310, , , , , , , ",
        # 4) Fase extratropical (ET) que debe excluirse por defecto
        "2021001N21273,2021,NA,NA,EXTRATROP,2021-09-01 00:00:00,ET,21.1,-86.8,60,990,nhc,10,10,12,45,60,990,30,220,1013,0,EX",
        # 5) Ciclón fuera de rango espacial (Atlántico Norte lejano)
        "2022001N45330,2022,NA,NA,FAR_AWAY,2022-09-10 00:00:00,TS,45.0,-30.0,70,980,nhc,900,900,15,60,70,980,25,200,1013,1,HU",
    ]
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    return path


def test_haversine_and_saffir_simpson() -> None:
    # 1 grado de longitud en el Ecuador ≈ 111.195 km
    assert float(haversine_km(0.0, 0.0, 0.0, 1.0)) == pytest.approx(111.195, rel=1e-2)
    assert float(haversine_km(21.16, -86.85, 21.16, -86.85)) == pytest.approx(0.0, abs=1e-9)

    assert classify_saffir_simpson(25.0) == "TD"
    assert classify_saffir_simpson(50.0) == "TS"
    assert classify_saffir_simpson(64.0) == "Cat 1"
    assert classify_saffir_simpson(90.0) == "Cat 2"
    assert classify_saffir_simpson(105.0) == "Cat 3"
    assert classify_saffir_simpson(125.0) == "Cat 4"
    assert classify_saffir_simpson(145.0) == "Cat 5"
    assert classify_saffir_simpson(np.nan) == "UNK"


def test_detect_basins_global() -> None:
    assert "NA" in detect_basins_for_coordinates(25.0, -60.0)
    assert "SI" in detect_basins_for_coordinates(-20.9, 55.5)  # Isla Reunión
    assert "WP" in detect_basins_for_coordinates(20.0, 135.0)  # Pacífico Occidental
    assert "SP" in detect_basins_for_coordinates(-17.5, -149.5)  # Polinesia Francesa


def test_config_validation_and_scope_promotion() -> None:
    cfg_hist = load_config(overrides={"data": {"start_year": 1950}})
    assert cfg_hist.data["dataset_scope"] == "basin"

    with pytest.raises(ValueError, match="Latitud inválida"):
        load_config(overrides={"project": {"coordinates": {"lat": 95.0, "lon": -86.0}}})


def test_load_ibtracs_preserves_na_and_homogenizes_winds(tmp_path: Path) -> None:
    csv_file = _write_sample_ibtracs(tmp_path / "ibtracs_sample.csv")
    cfg = load_config(
        overrides={
            "project": {"site_name": "Cancun", "coordinates": {"lat": 21.1619, "lon": -86.8515}},
            "data": {"start_year": 1980, "include_extratropical": False},
        }
    )
    ds = load_ibtracs_for_site(csv_file, cfg)

    sids = set(ds.tracks["sid"].unique())
    assert "2005289N18282" in sids
    assert "2019001N21273" in sids
    assert "2020001N21273" in sids
    assert "2021001N21273" not in sids  # ET excluido
    assert "2022001N45330" not in sids  # Fuera de buffer espacial

    # Verificar que BASIN='NA' se preservó intacto
    wilma = ds.tracks[ds.tracks["sid"] == "2005289N18282"].iloc[0]
    assert wilma["basin"] == "NA"
    assert wilma["wind_source"] == "USA_1MIN"
    assert wilma["wind_1min_kt"] == pytest.approx(130.0)
    assert wilma["wind_10min_kt"] == pytest.approx(130.0 * WMO_10MIN_TO_1MIN_RATIO)

    # Verificar conversión WMO 10-min (tokyo) -> 1-min
    wmo_row = ds.tracks[ds.tracks["sid"] == "2019001N21273"].iloc[0]
    assert wmo_row["wind_source"] == "WMO:tokyo"
    assert wmo_row["wind_1min_kt"] == pytest.approx(88.0 / WMO_10MIN_TO_1MIN_RATIO, rel=1e-4)

    # Verificar conversión WMO 3-min (newdelhi) -> 1-min
    imd_row = ds.tracks[ds.tracks["sid"] == "2020001N21273"].iloc[0]
    assert imd_row["wind_source"] == "WMO:newdelhi"
    assert imd_row["wind_1min_kt"] == pytest.approx(93.0 / WMO_3MIN_TO_1MIN_RATIO, rel=1e-4)