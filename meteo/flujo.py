"""Orquesta las etapas de un proyecto. Cada etapa terminada queda marcada y no se repite al reanudar."""
import json, shutil, time, traceback, zipfile
from pathlib import Path
from .config import ETAPAS, leer_estado, escribir_estado
from . import wrf, superficie, mmif_aermet, validacion, graficas, informe, mapas


def correr_proyecto(p):
    e = leer_estado(p); e["general"] = "corriendo"; e["inicio"] = e.get("inicio") or time.strftime("%Y-%m-%d %H:%M")
    escribir_estado(p, e)
    log = p.carpeta / "registro.txt"
    res = p.carpeta / "resultados"; res.mkdir(exist_ok=True)

    ultimo = {"t": 0.0}
    def avance(clave):
        def f(x, msg=""):
            et = e["etapas"][clave]; x = round(float(x), 3)
            # se escribe solo si cambia el mensaje, avanza 0,5 % o pasan 10 s (las descargas llaman miles de veces)
            if msg == et.get("mensaje", "") and abs(x - et.get("avance", 0)) < 0.005 and time.time() - ultimo["t"] < 10:
                return
            et["avance"] = x
            if msg: et["mensaje"] = msg
            escribir_estado(p, e); ultimo["t"] = time.time()
        return f

    def etapa(clave, fn):
        et = e["etapas"][clave]
        if et["estado"] == "ok":
            return
        et.update(estado="corriendo", mensaje="", inicio=time.strftime("%Y-%m-%d %H:%M")); escribir_estado(p, e)
        with open(log, "a") as fh: fh.write(f"\n===== {clave} {time.strftime('%Y-%m-%d %H:%M')} =====\n")
        try:
            msg = fn(avance(clave))
            et.update(estado="ok", avance=1.0, mensaje=msg or et.get("mensaje", ""), fin=time.strftime("%Y-%m-%d %H:%M"))
        except Exception as ex:
            et.update(estado="error", mensaje=str(ex)); e["general"] = "error"; escribir_estado(p, e)
            with open(log, "a") as fh: fh.write(traceback.format_exc())
            raise
        escribir_estado(p, e)

    geo = lambda: p.carpeta / "wrf" / "wps" / f"geo_em.{wrf.dominio_salida(p)}.nc"     # d03 si está activo
    try:
        etapa("geog", lambda a: wrf.preparar_geog(log, a))
        etapa("dominios", lambda a: wrf.dominios(p, log))
        etapa("era5", lambda a: wrf.descargar_era5(p, log, a))
        etapa("wrf", lambda a: wrf.correr_anio(p, log, a))

        def sup(a):
            lat_ = p.meses_latentes
            if not lat_:
                ll = None
                if abs(p.lat) <= 23.5:     # trópico: meses secos según la lluvia del WRF en el proyecto
                    W0 = validacion.extraer_wrf(wrf.archivos_wrfout(p), {"PROYECTO": (p.lat, p.lon)}, p.utc)
                    ll = W0.set_index("fecha").lluvia_h.groupby(lambda t: t.month).sum().to_dict()
                    if len(ll) < 12: ll = None              # prueba de un mes: no alcanza para definir la época seca
                lat_ = superficie.meses_latentes(p.lat, ll)
            r = superficie.calcular(p.lat, p.lon, geo(), res, p.cobertura or None, p.campo_cobertura or None, meses_secos=lat_,
                                    titulo=p.nombre, epsg=p.epsg)
            return f"{r['fuente']}; albedo {r['albedo']['lluviosa']}, Bowen {r['bowen']['lluviosa']} (lluviosa)"
        etapa("superficie", sup)

        def ma(a):
            m0, m1 = min(p.meses), max(p.meses)
            fin = f"{p.anio + 1} 01 01 00" if m1 == 12 else f"{p.anio} {m1 + 1:02d} 01 00"
            r = mmif_aermet.correr(p, wrf.archivos_wrfout(p), res, log, nombre=_corto(p), inicio=f"{p.anio} {m0:02d} 01 01", final=fin,
                                  dominio="d03 (2 km)" if wrf.n_dominios(p) == 3 else "d02 (6 km)")
            json.dump(r, open(res / "aermet.json", "w"))
            for k in ("sfc", "pfl"): shutil.copy(r[k], res)
            return f"{r['horas']} horas, {r['pct_validas']} % con viento válido"
        etapa("mmif_aermet", ma)

        def val(a):
            vd = res / "validacion"; vd.mkdir(exist_ok=True)
            if p.validar:
                R, est, W = validacion.validar(p, wrf.archivos_wrfout(p), vd, log, a)
                W.to_csv(res / "serie_horaria_WRF.csv", index=False)
                return f"{len(est)} estaciones, {len(R)} comparaciones"
            W = validacion.extraer_wrf(wrf.archivos_wrfout(p), {"PROYECTO": (p.lat, p.lon)}, p.utc)
            W.to_csv(res / "serie_horaria_WRF.csv", index=False)
            return "Sin validación (desactivada)"
        etapa("validacion", val)

        def inf(a):
            import pandas as pd
            fd = res / "graficas"; fd.mkdir(exist_ok=True)
            md = res / "mapas"; md.mkdir(exist_ok=True)
            W = pd.read_csv(res / "serie_horaria_WRF.csv", parse_dates=["fecha"])
            vd = res / "validacion"
            graficas.todas(res / Path(json.load(open(res / "aermet.json"))["sfc"]).name, W, fd, vd if p.validar else None)
            a(0.3, "Gráficas listas; elaborando mapas")
            wps = p.carpeta / "wrf" / "wps"; est = []
            est = validacion.leer_estaciones(vd)
            gs = [wps / f"geo_em.d0{k}.nc" for k in range(1, wrf.n_dominios(p) + 1)]
            tareas = [("mapa_punto_wrf.png", lambda f: mapas.mapa_punto_wrf(p, geo(), f)),
                      ("mapa_dominios_wrf.png", lambda f: mapas.mapa_dominios(p, gs, f)),
                      ("mapa_coberturas.png", lambda f: mapas.mapa_coberturas(p, geo(), f))]
            if est: tareas.append(("mapa_estaciones.png", lambda f: mapas.mapa_estaciones(p, est, f)))
            for k, (n, fn) in enumerate(tareas):
                try:
                    fn(md / n)
                except Exception:
                    with open(log, "a") as fh: fh.write(f"Mapa {n}:\n" + traceback.format_exc())
                a(0.3 + 0.5 * (k + 1) / len(tareas), f"Mapa {n}")
            V = None
            xl = validacion.archivo_excel(vd)
            if xl:
                V = pd.read_excel(xl, "Estadisticos"); V = V if "variable" in V.columns else None
            informe.generar(p, fd, json.load(open(res / "resumen_superficie.json")), json.load(open(res / "aermet.json")), V,
                            res / f"Informe_meteorologico_{p.id}.docx", map_dir=md, estaciones=est)
            return f"{len(list(fd.glob('*.png')))} gráficas, {len(list(md.glob('*.png')))} mapas e informe"
        etapa("informe", inf)

        def paq(a):
            z = p.carpeta / f"{p.id}_meteorologia_AERMOD.zip"
            mm = p.carpeta / "mmif"; vd = res / "validacion"
            C = {"1": "1. Informe", "2": "2. Meteorologia AERMOD", "3": "3. Configuracion de los modelos", "4": "4. Graficas",
                 "5": "5. Validacion meteorologia", "6": "6. Mapas"}
            with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
                def poner(f, carpeta, nombre=None):
                    f = Path(f)
                    if f.is_file(): zf.write(f, f"{C[carpeta]}/{nombre or f.name}")
                poner(res / f"Informe_meteorologico_{p.id}.docx", "1")
                aer = json.load(open(res / "aermet.json"))
                for f in (aer["sfc"], aer["pfl"]): poner(res / Path(f).name, "2")
                for f in ("AERSFC.DAT", "caracteristicas_superficie.csv", "resumen_superficie.json"): poner(res / f, "2")
                poner(res / "serie_horaria_WRF.csv", "2", f"serie_horaria_WRF_{p.anio}.csv")
                for f in ("mmif.log", "aermet.log"): poner(mm / f, "2")
                for f in mm.glob("*"):
                    if f.suffix.upper() in (".RPT", ".MSG", ".ER1", ".ER2", ".ER3", ".OUT"): poner(f, "2")
                poner(mm / "mmif.inp", "3")
                for f in mm.glob("*.IN*"): poner(f, "3")
                poner(p.carpeta / "wrf" / "wps" / "namelist.wps", "3")
                poner(p.carpeta / "wrf" / "run" / "namelist.input", "3")
                for f in sorted((res / "graficas").glob("*.png")):
                    poner(f, "5" if f.name.startswith("validacion_") else "4")
                if vd.exists():
                    for f in sorted(vd.glob("*")):
                        if f.is_file(): poner(f, "5")
                for f in sorted((res / "mapas").glob("*.png")): poner(f, "6")
                zf.writestr("LEEME.txt", _leeme(p, C))
            return f"{z.stat().st_size / 1e6:.0f} MB"
        etapa("paquete", paq)
        e["general"] = "terminado"; e["fin"] = time.strftime("%Y-%m-%d %H:%M"); escribir_estado(p, e)
    except Exception:
        pass


def _corto(p):
    return "".join(ch for ch in p.id.upper() if ch.isalnum())[:8] or "PROY"


def _leeme(p, C):
    from .region import nombre_pais
    return f"""METEOROLOGÍA PARA AERMOD – {p.nombre}
Año {p.anio} · {nombre_pais(p.pais)} · Coordenadas {p.lat:.4f}°; {p.lon:.4f}° · Hora estándar local {p.utc_txt}
Generado con meteo-aermod (SERUANS ENVIRONMENT S.A.S.)

{C['1']}
  Informe meteorológico en Word: configuración de WRF, MMIF y AERMET, parámetros de superficie,
  caracterización meteorológica del año y validación con estaciones (IDEAM en Colombia, NOAA GHCNh en los demás países) y datos propios.

{C['2']}
  *_aermet.SFC / *_aermet.PFL    archivos de superficie y de perfil para AERMOD (SURFFILE / PROFFILE)
  AERSFC.DAT                     albedo, Bowen y rugosidad por mes y sector (formato AERMET)
  caracteristicas_superficie.csv los mismos valores en tabla (mes, sector, temporada)
  resumen_superficie.json        fuente de coberturas y porcentaje cubierto
  serie_horaria_WRF_{p.anio}.csv     series horarias del WRF en el proyecto y en las estaciones (hora estándar local {p.utc_txt})
  mmif.log / aermet.log          registros de ejecución de MMIF y AERMET, con los reportes de AERMET

{C['3']}
  namelist.wps / namelist.input  configuración de WPS y WRF (cada corrida mensual cambia solo las fechas)
  mmif.inp / *.IN1               archivos de control de MMIF y AERMET

{C['4']}
  Precipitación, temperatura, rosas de vientos (anual, mensuales, por periodo del día), velocidad del viento,
  radiación solar, altura de la capa de mezcla y estabilidad atmosférica.

{C['5']}
  Validacion_WRF_*_{p.anio}.xlsx       estadísticos (sesgo, error, RMSE, IOA) y criterios de terreno simple y complejo
  pares_*.csv                      parejas hora a hora observado (o) y simulado (m) por estación y variable
  estaciones_validacion.json       estaciones usadas (y su fuente)
  validacion_*.png                 ciclo diurno, rosas observada y simulada, sesgo mensual

{C['6']}
  Mapas en formato de plancha: punto de extracción WRF, dominios WRF, coberturas para la superficie
  y estaciones de validación.
"""
