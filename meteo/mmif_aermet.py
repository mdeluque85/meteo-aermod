"""MMIF 4.1.1 en la celda del proyecto y AERMET 24142 (ruta de datos pronosticados) con la superficie calculada."""
import re, shutil, subprocess
from pathlib import Path
from .config import MMIF_EXE, AERMET_EXE


def _correr(cmd, cwd, propio, log):
    with open(propio, "w") as fh:
        r = subprocess.run(cmd, cwd=cwd, stdout=fh, stderr=subprocess.STDOUT)
    with open(log, "a") as fh: fh.write(Path(propio).read_text(errors="ignore"))
    return r


def correr(p, wrfout, sup_dir, log, nombre="PROY", inicio=None, final=None, dominio="d02 (6 km)"):
    d = p.carpeta / "mmif"; d.mkdir(parents=True, exist_ok=True)
    for f in d.glob(f"{nombre}*"): f.unlink()
    ini = inicio or f"{p.anio} 01 01 01"; fin = final or f"{p.anio + 1} 01 01 00"
    tz = int(p.utc) if float(p.utc).is_integer() else p.utc      # hora estándar local (LST), sin horario de verano
    lineas = [f"; MMIF 4.1.1 - {p.nombre} - WRF {dominio}, ERA5, {p.anio}. Hora estándar local {p.utc_txt}",
              f"start    {ini}", f"stop     {fin}", f"TimeZone {tz}",
              "layers   top 20 40 80 160 320 640 1200 2000 3000 4000",
              "aer_mixht      AERMET", "aer_min_mixht  1.0", "aer_min_obuk   1.0", "aer_min_speed  0.0", "aer_use_NEW    T",
              "FSL_INTERVAL   12", f"POINT  LATLON  {p.lat:.4f} {p.lon:.4f} {tz}", "AER_layers 1 4",
              f"Output aermet BAT      {nombre}_aermet.bat", f"Output aermet useful   {nombre}_aermet.useful.txt",
              f"Output aermet onsite   {nombre}.dat", f"Output aermet upperair {nombre}.fsl",
              f"Output aermet aersfc   {nombre}_mmif.aersfc.dat", f"Output aermod useful   {nombre}_aermod.useful.txt",
              f"Output aermod sfc      {nombre}_mmif.sfc", f"Output aermod pfl      {nombre}_mmif.pfl"]
    lineas += [f'input "{f}"' for f in wrfout]
    (d / "mmif.inp").write_text("\n".join(lineas) + "\n")
    r = _correr([MMIF_EXE, "mmif.inp"], d, d / "mmif.log", log)
    if r.returncode != 0 or not (d / f"{nombre}_aermet.IN1").exists():
        raise RuntimeError("MMIF falló (ver registro)")
    # AERMET con la superficie calculada (AERSURFACE) en lugar de la de WRF
    shutil.copy(Path(sup_dir) / "AERSFC.DAT", d / "AERSFC_PROYECTO.DAT")
    in1 = d / f"{nombre}_aermet.IN1"
    in1.write_text(re.sub(r"(?m)^(\s*AERSURF\s+).*$", r"\1AERSFC_PROYECTO.DAT", in1.read_text()))
    _correr([AERMET_EXE, in1.name], d, d / "aermet.log", log)
    sfc, pfl = d / f"{nombre}_aermet.SFC", d / f"{nombre}_aermet.PFL"
    if not (sfc.exists() and pfl.exists()):
        raise RuntimeError("AERMET no generó los archivos SFC/PFL (ver registro y el archivo .ER1)")
    filas = [l.split() for l in sfc.read_text().splitlines()[1:] if l.strip()]
    sin_viento = sum(float(r[15]) >= 999 for r in filas)
    return dict(sfc=str(sfc), pfl=str(pfl), horas=len(filas), horas_sin_viento=sin_viento,
                pct_validas=round(100 * (1 - sin_viento / max(len(filas), 1)), 2))
