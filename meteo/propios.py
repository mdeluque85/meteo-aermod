"""Validación con datos horarios del usuario (estación del proyecto, datos comprados al servicio nacional, etc.).

Formato: CSV con una fila por hora y estación (separador coma o punto y coma, decimal con punto):
    estacion, lat, lon, fecha, temperatura, humedad, vel_viento, dir_viento
- fecha: AAAA-MM-DD HH:MM. La hora del archivo puede ser UTC o la hora estándar local del proyecto (se elige al cargarlo).
- Basta con las columnas que se tengan (por ejemplo solo viento). Celdas vacías = sin dato.
- También se aceptan los nombres T, HR, VV, DV, ws y wd.
"""
import math, numpy as np, pandas as pd
from pathlib import Path

ALIAS = {"estacion": ["estacion", "estación", "station", "nombre"], "lat": ["lat", "latitud", "latitude"],
         "lon": ["lon", "longitud", "longitude"], "fecha": ["fecha", "fecha_hora", "date", "datetime"],
         "T": ["temperatura", "t", "temp", "t2"], "HR": ["humedad", "hr", "rh"],
         "VV": ["vel_viento", "vv", "ws", "velocidad"], "DV": ["dir_viento", "dv", "wd", "direccion", "dirección"]}
PLANTILLA = ("estacion,lat,lon,fecha,temperatura,humedad,vel_viento,dir_viento\n"
             "Estacion proyecto,7.1583,-73.2882,2025-01-01 00:00,22.4,88,0.8,95\n"
             "Estacion proyecto,7.1583,-73.2882,2025-01-01 01:00,22.1,90,0.6,110\n")


def _km(a, b, c, d):
    p1, p2 = math.radians(a), math.radians(c)
    x = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(d - b) / 2) ** 2
    return 12742 * math.asin(math.sqrt(x))


def leer_tabla(ruta):
    d = pd.read_csv(ruta, sep=None, engine="python", dtype=str)
    m = {}
    for c in d.columns:
        k = next((k for k, al in ALIAS.items() if c.strip().lower() in al), None)
        if k and k not in m.values(): m[c] = k
    d = d.rename(columns=m)
    faltan = [k for k in ("estacion", "lat", "lon", "fecha") if k not in d.columns]
    if faltan:
        raise ValueError(f"Faltan columnas: {', '.join(faltan)}")
    if not any(k in d.columns for k in ("T", "HR", "VV", "DV")):
        raise ValueError("No hay ninguna variable (temperatura, humedad, vel_viento o dir_viento)")
    for k in ("lat", "lon", "T", "HR", "VV", "DV"):
        if k in d.columns: d[k] = pd.to_numeric(d[k].str.replace(",", ".", regex=False), errors="coerce")
    d["fecha"] = pd.to_datetime(d.fecha, errors="coerce")
    return d.dropna(subset=["fecha"])


def estaciones(ruta, lat, lon):
    d = leer_tabla(ruta); out = []
    for n, g in d.groupby("estacion"):
        la, lo = g.lat.dropna().iloc[0], g.lon.dropna().iloc[0]
        vs = [v for k, v in (("T", "temperatura"), ("HR", "humedad"), ("VV", "vel_viento"), ("DV", "dir_viento"))
              if k in g.columns and g[k].notna().any()]
        out.append(dict(codigo=f"P{len(out) + 1:02d}", cod_original=str(n), nombre=str(n), lat=float(la), lon=float(lo),
                        altitud="", dist_km=round(_km(lat, lon, la, lo), 1), fuente="datos del usuario", variables=vs))
    return sorted(out, key=lambda e: e["dist_km"])


def serie(ruta, est, anio, utc, hora_archivo="local"):
    d = leer_tabla(ruta); g = d[d.estacion.astype(str) == est["cod_original"]].copy()
    t = g.fecha + (pd.Timedelta(hours=utc) if hora_archivo == "utc" else pd.Timedelta(0))
    g.index = t.dt.round("h")
    cols = [k for k in ("T", "HR", "VV", "DV") if k in g.columns]
    h = pd.concat([g[[c for c in cols if c != "DV"]].groupby(level=0).mean()] +
                  ([g["DV"].groupby(level=0).first()] if "DV" in cols else []), axis=1)
    for k in ("T", "HR", "VV", "DV"):
        if k not in h.columns: h[k] = np.nan
    return h.reindex(pd.date_range(f"{anio}-01-01", f"{anio}-12-31 23:00", freq="1h"))
