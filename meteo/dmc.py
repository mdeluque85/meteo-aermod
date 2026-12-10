"""Observaciones de la Dirección Meteorológica de Chile (DMC): red de estaciones automáticas (EMA) de la DGAC.

Servicios web del Portal de Servicios Climáticos (producto RE8011), https://climatologia.meteochile.gob.cl:
  - getEstacionesRedEma: catálogo de estaciones (código nacional, nombre, latitud, longitud, altura).
  - getDatosRecientesEma/{codigoNacional}/{año}/{mes}: datos cada 15 minutos del mes, en UTC (campo "momento").
Los datos requieren una cuenta gratuita del portal: correo (usuario) y clave personal (token), que cada usuario
guarda en Configuración. Los valores llegan como texto con unidades ("8.0 °C", "12.1 kt", "85 %"); la fuerza del
viento viene en nudos y se pasa a m/s. Se usan el promedio de 10 minutos del viento y la temperatura a 1,5 m.
"""
import json, math, re, numpy as np, pandas as pd
from pathlib import Path

BASE = "https://climatologia.meteochile.gob.cl/application/servicios"
KT = 0.514444
VARIABLES = ["temperatura", "humedad", "vel_viento", "dir_viento"]


def credenciales(carpeta):
    f = Path(carpeta) / "dmc.json"
    if f.exists():
        try:
            d = json.loads(f.read_text())
            if d.get("usuario") and d.get("token"): return d
        except Exception:
            pass
    return None


def guardar_credenciales(carpeta, usuario, token):
    f = Path(carpeta) / "dmc.json"; f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"usuario": usuario.strip(), "token": token.strip()}))
    try: f.chmod(0o600)
    except Exception: pass


def _pedir(get, url, cred):
    """Llama al servicio sin dejar el token en los mensajes de error ni en el registro."""
    from urllib.parse import urlencode
    q = urlencode({"usuario": cred["usuario"], "token": cred["token"]}) if cred else ""
    try:
        return json.loads(get(f"{url}?{q}" if q else url))
    except Exception as ex:
        raise RuntimeError(f"DMC no respondió ({url.rsplit('/servicios/', 1)[-1]}): " + str(ex).split("?")[0])


def _texto(v):
    """Corrige nombres con doble codificación del servicio ("SÃ¡nchez" -> "Sánchez")."""
    v = str(v).strip()
    try:
        return v.encode("latin-1").decode("utf-8") if "Ã" in v or "Â" in v else v
    except UnicodeError:
        return v


def _km(a, b, c, d):
    p1, p2 = math.radians(a), math.radians(c)
    x = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(d - b) / 2) ** 2
    return 12742 * math.asin(math.sqrt(x))


def estaciones(lat, lon, radio_km, get, cred, maximo=12):
    j = _pedir(get, f"{BASE}/getEstacionesRedEma", cred)
    out = []
    for e in j.get("datosEstacion", []):
        try: la, lo = float(e["latitud"]), float(e["longitud"])
        except (KeyError, TypeError, ValueError): continue
        d = _km(lat, lon, la, lo)
        if d <= radio_km:
            cod = str(e.get("codigoNacional"))
            out.append(dict(codigo=cod, cod_original=cod, nombre=_texto(e.get("nombreEstacion", cod)), lat=la, lon=lo,
                            altitud=e.get("altura", ""), dist_km=round(d, 1), fuente="DMC", variables=list(VARIABLES)))
    return sorted(out, key=lambda e: e["dist_km"])[:maximo]


def _val(v):
    if v is None: return np.nan
    m = re.search(r"-?\d+(?:[.,]\d+)?", str(v))
    return float(m.group(0).replace(",", ".")) if m else np.nan


def leer(registros, utc):
    """Registros de 'datos' (cada 15 min, UTC) -> DataFrame horario en hora estándar local."""
    if not registros:
        return pd.DataFrame(columns=["T", "HR", "VV", "DV"])
    d = pd.DataFrame(registros)
    t = pd.to_datetime(d["momento"], errors="coerce") + pd.Timedelta(hours=utc)
    pick = lambda *ks: next((d[k] for k in ks if k in d.columns), pd.Series(np.nan, index=d.index))
    f = pd.DataFrame({"T": pick("temperatura").map(_val).values, "HR": pick("humedadRelativa").map(_val).values,
                      "VV": (pick("fuerzaDelVientoPromedio10Minutos", "fuerzaDelVientoPromedio2Minutos", "fuerzaDelViento").map(_val) * KT).values,
                      "DV": pick("direccionDelVientoPromedio10Minutos", "direccionDelVientoPromedio2Minutos", "direccionDelViento").map(_val).values},
                     index=t)
    f = f[f.index.notna()]
    f.loc[(f.HR < 1) | (f.HR > 100), "HR"] = np.nan
    f.loc[(f.DV < 0) | (f.DV > 360) | (f.VV < 0.1), "DV"] = np.nan
    h = f.index.floor("h")
    en_punto = f[f.index == h]                    # dirección: el valor a la hora en punto
    return pd.concat([f[["T", "HR", "VV"]].groupby(h).mean(), en_punto["DV"].groupby(en_punto.index).first()], axis=1)


def serie(est, anio, utc, get, cred, cache):
    """Doce consultas mensuales (en caché) y serie horaria del año."""
    partes = []
    for m in range(1, 13):
        f = Path(cache) / f"dmc_{est['cod_original']}_{anio}_{m:02d}.json"
        if f.exists():
            reg = json.loads(f.read_text())
        else:
            j = _pedir(get, f"{BASE}/getDatosRecientesEma/{est['cod_original']}/{anio}/{m}", cred)
            reg = (j.get("datosEstaciones") or {}).get("datos") or []
            f.parent.mkdir(parents=True, exist_ok=True); f.write_text(json.dumps(reg))
        partes.append(leer(reg, utc))
    h = pd.concat(partes)
    h = h[~h.index.duplicated()]
    return h.reindex(pd.date_range(f"{anio}-01-01", f"{anio}-12-31 23:00", freq="1h"))
