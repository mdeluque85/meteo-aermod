"""País, zona horaria y sistema de coordenadas del proyecto (Latinoamérica y el Caribe).

- País: límites de Natural Earth (dominio público) recortados a Latinoamérica y el Caribe.
- Hora: AERMET y AERMOD trabajan en hora estándar local (LST), sin horario de verano. Se toma la zona horaria IANA
  del punto (timezonefinder) y su desfase estándar en el año del proyecto.
- Coordenadas planas: MAGNA-SIRGAS Origen Nacional (CTM12, EPSG:9377) en Colombia; UTM WGS84 en los demás países.
"""
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

DATOS = Path(__file__).parent / "datos"
NOMBRES = {"COL": "Colombia", "PER": "Perú", "ECU": "Ecuador", "VEN": "Venezuela", "BRA": "Brasil", "CHL": "Chile",
           "ARG": "Argentina", "BOL": "Bolivia", "PRY": "Paraguay", "URY": "Uruguay", "MEX": "México", "PAN": "Panamá",
           "CRI": "Costa Rica", "GTM": "Guatemala", "HND": "Honduras", "SLV": "El Salvador", "NIC": "Nicaragua",
           "DOM": "República Dominicana", "CUB": "Cuba", "PRI": "Puerto Rico", "GUY": "Guyana", "SUR": "Surinam"}


@lru_cache(maxsize=1)
def _paises():
    import geopandas as gpd
    return gpd.read_file(DATOS / "latam_paises.gpkg")


def pais(lat, lon):
    """Código ISO3 del país (o None si el punto queda fuera de Latinoamérica y el Caribe). Margen de ~25 km en la costa."""
    from shapely.geometry import Point
    g = _paises(); pt = Point(lon, lat)
    hit = g[g.contains(pt)]
    if len(hit): return hit.iso.iloc[0]
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore"); d = g.distance(pt)          # en grados: solo para el margen costero
    return g.iso.loc[d.idxmin()] if d.min() <= 0.25 else None


def nombre_pais(iso):
    if not iso: return ""
    if iso in NOMBRES: return NOMBRES[iso]
    g = _paises(); r = g[g.iso == iso]
    return r.nombre.iloc[0] if len(r) else iso


@lru_cache(maxsize=256)
def zona_horaria(lat, lon):
    from timezonefinder import TimezoneFinder
    return TimezoneFinder().timezone_at(lng=lon, lat=lat) or "Etc/GMT+5"


def utc_estandar(tz, anio=2025):
    """Desfase estándar (sin horario de verano) en horas; si cambió en el año se toma el de julio."""
    z = ZoneInfo(tz); vals = []
    for m in (1, 7):
        t = datetime(anio, m, 15, 12, tzinfo=z)
        vals.append((t.utcoffset() - t.dst()).total_seconds() / 3600)
    v = vals[1]
    return int(v) if float(v).is_integer() else v


def epsg_plano(lat, lon, iso=None):
    if (iso or pais(lat, lon)) == "COL":
        return 9377
    zona = int((lon + 180) // 6) + 1
    return (32600 if lat >= 0 else 32700) + zona


def nombre_crs(epsg):
    if epsg == 9377: return "MAGNA-SIRGAS Origen Nacional (CTM12)"
    return f"WGS 84 / UTM zona {epsg % 100}{'N' if epsg < 32700 else 'S'}"


def geo_a_plano(lat, lon, epsg):
    from pyproj import Transformer
    return Transformer.from_crs(4326, epsg, always_xy=True).transform(lon, lat)


def plano_a_geo(este, norte, epsg):
    from pyproj import Transformer
    lon, lat = Transformer.from_crs(epsg, 4326, always_xy=True).transform(este, norte)
    return lat, lon


def info(lat, lon, anio=2025):
    iso = pais(lat, lon); tz = zona_horaria(lat, lon)
    return dict(pais=iso or "", tz=tz, utc=utc_estandar(tz, anio), epsg=epsg_plano(lat, lon, iso))
