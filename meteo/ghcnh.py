"""Observaciones horarias de NOAA GHCNh (Global Historical Climatology Network hourly, NCEI) para validar el WRF en cualquier país.

GHCNh reemplazó a ISD (Integrated Surface Database), que NCEI dejó de publicar: la copia de ISD en AWS no se actualiza
desde octubre de 2025. GHCNh reúne los reportes METAR y SYNOP de las mismas fuentes que ISD y más de 100 adicionales,
con control de calidad propio (Dunn et al., 2016), y se actualiza a diario. Se usa:
  - la lista de estaciones ghcnh-station-list.csv (identificador GHCN, coordenadas, WMO e ICAO),
  - el listado del repositorio para saber qué estaciones tienen archivo del año, y
  - un archivo PSV (separado por |) por estación y año: access/by-year/{año}/psv/GHCNh_{id}_{año}.psv (horas en UTC).
Unidades: temperatura y punto de rocío en °C, viento en m/s, dirección en grados (999 = variable o faltante), humedad en %.
Se descartan los valores con código de calidad de la fuente 2, 3, 6 o 7 (sospechoso o erróneo) y los que no pasaron
alguna prueba de GHCNh (códigos con letra). Medición C = calma (velocidad 0, sin dirección); V = dirección variable.
Si en una hora hay varios reportes (especiales FM-16), se toma el más cercano a la hora en punto.
"""
import io, math, re, time, numpy as np, pandas as pd
from pathlib import Path

BASE = "https://www.ncei.noaa.gov/oa/global-historical-climatology-network"
URL_LISTA = BASE + "/hourly/doc/ghcnh-station-list.csv"
URL_DATOS = BASE + "/hourly/access/by-year/{anio}/psv/GHCNh_{id}_{anio}.psv"
URL_INDICE = BASE + "/?list-type=2&prefix=hourly/access/by-year/{anio}/psv/GHCNh_{pref}&max-keys=1000"
MALA_CALIDAD = {"2", "3", "6", "7"}
VARIABLES = ["temperatura", "humedad", "vel_viento", "dir_viento"]
FUENTE = "NOAA GHCNh"


def _km(a, b, c, d):
    p1, p2 = math.radians(a), math.radians(c)
    x = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(d - b) / 2) ** 2
    return 12742 * math.asin(math.sqrt(x))


def _dias(f):
    return (time.time() - Path(f).stat().st_mtime) / 86400


def _lista(get, cache):
    f = Path(cache) / "ghcnh-station-list.csv" if cache else None
    if f and f.exists() and _dias(f) < 30:
        txt = f.read_bytes()
    else:
        txt = get(URL_LISTA)
        if f: f.parent.mkdir(parents=True, exist_ok=True); f.write_bytes(txt)
    h = pd.read_csv(io.BytesIO(txt), dtype=str)
    h["lat"] = pd.to_numeric(h.LATITUDE, errors="coerce"); h["lon"] = pd.to_numeric(h.LONGITUDE, errors="coerce")
    return h.dropna(subset=["lat", "lon"])


def con_archivo(anio, prefijos, get):
    """Identificadores con archivo del año (listado del repositorio, por los dos primeros caracteres del código)."""
    ids = {}
    for pref in sorted(set(prefijos)):
        url, tok = URL_INDICE.format(anio=anio, pref=pref), None
        while True:
            t = get(url + (f"&continuation-token={tok}" if tok else "")).decode("utf-8", "replace")
            for k, s in re.findall(r"<Key>[^<]*GHCNh_(.+?)_\d{4}\.psv</Key>.*?<Size>(\d+)</Size>", t):
                ids[k] = int(s)
            m = re.search(r"<NextContinuationToken>([^<]+)</NextContinuationToken>", t)
            if not m: break
            from urllib.parse import quote
            tok = quote(m.group(1), safe="")
    return ids


def estaciones(lat, lon, anio, radio_km, get, cache=None, maximo=12, min_kb=200):
    """Estaciones GHCNh con archivo del año dentro del radio, de la más cercana a la más lejana.

    min_kb descarta archivos pequeños (unas pocas horas en el año): un año horario completo pesa varios MB."""
    h = _lista(get, cache)
    cerca = h[(h.lat - lat).abs() < radio_km / 100 + 0.5].copy()
    cerca["dist"] = [_km(lat, lon, a, b) for a, b in zip(cerca.lat, cerca.lon)]
    cerca = cerca[cerca.dist <= radio_km].sort_values("dist")
    if cerca.empty: return []
    hay = con_archivo(anio, cerca.GHCN_ID.str[:2], get)
    out, vistos = [], set()
    for r in cerca.itertuples():
        if hay.get(r.GHCN_ID, 0) < min_kb * 1000: continue
        k = (round(r.lat, 2), round(r.lon, 2))
        if k in vistos: continue                       # una misma estación puede figurar con dos códigos
        vistos.add(k)
        txt = lambda v: v if isinstance(v, str) else ""
        out.append(dict(codigo=r.GHCN_ID, cod_original=r.GHCN_ID, nombre=str(r.NAME).strip().title(), lat=r.lat, lon=r.lon,
                        altitud=r.ELEVATION, dist_km=round(r.dist, 1), icao=txt(r.ICAO), wmo=txt(r.WMO_ID),
                        fuente=FUENTE, variables=list(VARIABLES)))
        if len(out) >= maximo: break
    return out


def _valido(d, var):
    """Valor numérico de la variable sin los datos marcados como sospechosos o erróneos."""
    v = pd.to_numeric(d.get(var), errors="coerce") if var in d else pd.Series(np.nan, index=d.index)
    q = d.get(f"{var}_Quality_Code")
    if q is not None:
        q = q.astype(str).str.strip().str.replace(r"\.0$", "", regex=True)
        malo = q.isin(MALA_CALIDAD) | q.str.contains(r"[A-Za-z]", regex=True) & ~q.isin({"nan", "None", "Null", ""})
        v = v.mask(malo)
    return v


def leer(psv_bytes, utc):
    """DataFrame horario en hora estándar local con T (°C), HR (%), VV (m/s) y DV (°)."""
    d = pd.read_csv(io.BytesIO(psv_bytes), sep="|", dtype=str, low_memory=False)
    t = pd.to_datetime(d.DATE, errors="coerce")
    T = _valido(d, "temperature"); Td = _valido(d, "dew_point_temperature")
    HR = _valido(d, "relative_humidity")
    es = lambda x: 6.112 * np.exp(17.62 * x / (243.12 + x))
    HR = HR.fillna((100 * es(Td) / es(T)).clip(upper=100))
    VV = _valido(d, "wind_speed"); DV = _valido(d, "wind_direction")
    med = d.get("wind_speed_Measurement_Code", pd.Series("", index=d.index)).astype(str).str.strip()
    calma = med.eq("C") | VV.eq(0)
    VV = VV.mask(VV > 75); VV = VV.mask(calma, 0.0)
    DV = DV.where((DV > 0) & (DV <= 360) & ~calma & ~med.eq("V"))
    hora = t.dt.round("h")
    f = pd.DataFrame(dict(hora=hora, dist=(t - hora).abs(), T=T, HR=HR, VV=VV, DV=DV)).dropna(subset=["hora"])
    f = f.sort_values(["hora", "dist"])
    out = {c: f.dropna(subset=[c]).groupby("hora")[c].first() for c in ["T", "HR", "VV", "DV"]}
    h = pd.DataFrame(out)
    h.index = h.index + pd.Timedelta(hours=utc)
    return h.sort_index()


def serie(est, anio, utc, get, cache):
    """Las cuatro series horarias (DataFrame) de una estación para el año, con caché en disco."""
    f = Path(cache) / f"GHCNh_{est['cod_original']}_{anio}.psv"
    vieja = f.exists() and anio >= time.localtime().tm_year and _dias(f) > 1     # el año en curso se actualiza a diario
    if not f.exists() or vieja:
        f.parent.mkdir(parents=True, exist_ok=True)
        b = get(URL_DATOS.format(anio=anio, id=est["cod_original"]))
        if not b[:200].lstrip().startswith(b"STATION"):
            raise RuntimeError("NCEI no devolvió un archivo de GHCNh")
        f.write_bytes(b)
    h = leer(f.read_bytes(), utc)
    idx = pd.date_range(f"{anio}-01-01", f"{anio}-12-31 23:00", freq="1h")
    return h.reindex(idx)
