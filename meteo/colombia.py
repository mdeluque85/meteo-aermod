"""Utilidades propias de Colombia: validación de coordenadas y MAGNA-SIRGAS Origen Nacional."""
from pathlib import Path
from functools import lru_cache
from pyproj import Transformer

_T_GEO = Transformer.from_crs(9377, 4326, always_xy=True)
_T_PLANO = Transformer.from_crs(4326, 9377, always_xy=True)


@lru_cache(maxsize=1)
def _pais():
    import geopandas as gpd
    g = gpd.read_file(Path(__file__).parent / "datos" / "colombia.geojson")
    return g.geometry.union_all().buffer(0.25)          # margen para costa e islas cercanas


def en_colombia(lat, lon):
    from shapely.geometry import Point
    return _pais().contains(Point(lon, lat))


def plano_a_geo(este, norte):
    """MAGNA-SIRGAS Origen Nacional (EPSG:9377) -> latitud, longitud."""
    lon, lat = _T_GEO.transform(este, norte)
    return lat, lon


def geo_a_plano(lat, lon):
    return _T_PLANO.transform(lon, lat)
