"""Orquesta las etapas de un proyecto. Cada etapa terminada queda marcada y no se repite al reanudar."""
import json, shutil, time, traceback, zipfile
from pathlib import Path
from .config import ETAPAS, leer_estado, escribir_estado
from . import wrf, superficie, mmif_aermet, validacion, graficas, informe


def correr_proyecto(p):
    e = leer_estado(p); e["general"] = "corriendo"; e["inicio"] = e.get("inicio") or time.strftime("%Y-%m-%d %H:%M")
    escribir_estado(p, e)
    log = p.carpeta / "registro.txt"
    res = p.carpeta / "resultados"; res.mkdir(exist_ok=True)

    def avance(clave):
        def f(x, msg=""):
            e["etapas"][clave]["avance"] = round(float(x), 3)
            if msg: e["etapas"][clave]["mensaje"] = msg
            escribir_estado(p, e)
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

    geo = lambda: p.carpeta / "wrf" / "wps" / "geo_em.d02.nc"
    try:
        etapa("geog", lambda a: wrf.preparar_geog(log, a))
        etapa("dominios", lambda a: wrf.dominios(p, log))
        etapa("era5", lambda a: wrf.descargar_era5(p, log, a))
        etapa("wrf", lambda a: wrf.correr_anio(p, log, a))

        def sup(a):
            r = superficie.calcular(p.lat, p.lon, geo(), res, p.cobertura or None, p.campo_cobertura or None, titulo=p.nombre)
            return f"{r['fuente']}; albedo {r['albedo']['lluviosa']}, Bowen {r['bowen']['lluviosa']} (lluviosa)"
        etapa("superficie", sup)

        def ma(a):
            r = mmif_aermet.correr(p, wrf.archivos_wrfout(p), res, log, nombre=_corto(p))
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
            W = validacion.extraer_wrf(wrf.archivos_wrfout(p), {"PROYECTO": (p.lat, p.lon)})
            W.to_csv(res / "serie_horaria_WRF.csv", index=False)
            return "Sin validación (desactivada)"
        etapa("validacion", val)

        def inf(a):
            import pandas as pd
            fd = res / "graficas"; fd.mkdir(exist_ok=True)
            W = pd.read_csv(res / "serie_horaria_WRF.csv", parse_dates=["fecha"])
            vd = res / "validacion"
            graficas.todas(res / Path(json.load(open(res / "aermet.json"))["sfc"]).name, W, fd, vd if p.validar else None)
            V = None
            xl = vd / f"Validacion_WRF_IDEAM_{p.anio}.xlsx"
            if xl.exists():
                V = pd.read_excel(xl, "Estadisticos"); V = V if "variable" in V.columns else None
            informe.generar(p, fd, json.load(open(res / "resumen_superficie.json")), json.load(open(res / "aermet.json")), V,
                            res / f"Informe_meteorologico_{p.id}.docx")
        etapa("informe", inf)

        def paq(a):
            z = p.carpeta / f"{p.id}_meteorologia_AERMOD.zip"
            with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
                for f in res.rglob("*"):
                    if f.is_file(): zf.write(f, f.relative_to(res))
                zf.write(p.carpeta / "mmif" / "mmif.inp", "mmif/mmif.inp")
                for f in (p.carpeta / "mmif").glob("*.IN1"): zf.write(f, f"mmif/{f.name}")
            return f"{z.stat().st_size / 1e6:.0f} MB"
        etapa("paquete", paq)
        e["general"] = "terminado"; e["fin"] = time.strftime("%Y-%m-%d %H:%M"); escribir_estado(p, e)
    except Exception:
        pass


def _corto(p):
    return "".join(ch for ch in p.id.upper() if ch.isalnum())[:8] or "PROY"
