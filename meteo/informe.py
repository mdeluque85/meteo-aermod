"""Informe meteorológico (Word) con la misma estructura de la sección de meteorología del anexo del modelo de Santo Tomás:
WRF, MMIF y AERMET, parámetros de superficie, caracterización del año y validación con estaciones (IDEAM en Colombia, NOAA GHCNh en los demás países, y datos propios), con mapas y gráficas."""
import json
from pathlib import Path
import pandas as pd
from docx import Document
from docx.shared import Pt, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

AZUL = RGBColor(0x1F, 0x4E, 0x79)
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
DIRN = {"N": "norte", "NNE": "nor-noreste", "NE": "noreste", "ENE": "este-noreste", "E": "este", "ESE": "este-sureste", "SE": "sureste",
        "SSE": "sur-sureste", "S": "sur", "SSW": "sur-suroeste", "SW": "suroeste", "WSW": "oeste-suroeste", "W": "oeste",
        "WNW": "oeste-noroeste", "NW": "noroeste", "NNW": "nor-noroeste"}
CONS = "SERUANS ENVIRONMENT S.A.S."


def _n(x, d=1):
    return f"{x:,.{d}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _rango(meses):
    """Texto de un conjunto de meses consecutivos (admite el cruce de diciembre a enero)."""
    m = sorted(meses)
    if not m: return ""
    if 12 in m and 1 in m:
        ini = min(x for x in m if x > 6); fin = max(x for x in m if x < 7)
    else:
        ini, fin = m[0], m[-1]
    return MESES[ini - 1] if ini == fin else f"{MESES[ini - 1]} a {MESES[fin - 1]}"


def _sombra(celda, color):
    tc = celda._tc.get_or_add_tcPr(); s = OxmlElement("w:shd")
    s.set(qn("w:val"), "clear"); s.set(qn("w:color"), "auto"); s.set(qn("w:fill"), color); tc.append(s)


def _liviana(ruta, maxw=2400):
    """Copia en JPEG de la figura para que el Word no pese decenas de MB."""
    import io
    from PIL import Image
    im = Image.open(ruta).convert("RGB")
    if im.width > maxw: im = im.resize((maxw, round(im.height * maxw / im.width)), Image.LANCZOS)
    b = io.BytesIO(); im.save(b, "JPEG", quality=85); b.seek(0); return b


def _topo_txt(p):
    from .wrf import topo_por_dominio
    t = topo_por_dominio(p)
    if not any(t): return "No"
    doms = [f"d0{k + 1}" for k, v in enumerate(t) if v]
    return "Jiménez y Dudhia (topo_wind = 1) en " + (", ".join(doms[:-1]) + " y " + doms[-1] if len(doms) > 1 else doms[0])


def generar(p, fig_dir, sup, aer, val, salida, map_dir=None, estaciones=None):
    doc = Document()
    st = doc.styles["Normal"]; st.font.name = "Arial"; st.font.size = Pt(10.5)
    for s in doc.sections: s.left_margin = s.right_margin = Cm(2.5)
    cnt = {"Figura": 0, "Tabla": 0}
    map_dir = Path(map_dir) if map_dir else None
    from .region import nombre_pais, nombre_crs
    from .wrf import proyeccion
    est_ = estaciones or []
    from .validacion import fuente_txt
    ftxt = fuente_txt(est_) if est_ else ("del IDEAM" if p.pais == "COL" else "de NOAA GHCNh")
    fuente_ideam = f"{CONS}, con datos horarios {ftxt}."
    lat_txt = f"{_n(abs(p.lat), 4)}° {'N' if p.lat >= 0 else 'S'}; {_n(abs(p.lon), 4)}° {'W' if p.lon < 0 else 'E'}"
    lat3 = f"{_n(abs(p.lat), 3)}° {'N' if p.lat >= 0 else 'S'}; {_n(abs(p.lon), 3)}° {'W' if p.lon < 0 else 'E'}"

    def h(t, n=1):
        par = doc.add_heading(t, n)
        for r in par.runs: r.font.color.rgb = AZUL; r.font.name = "Arial"
    def p_(t):
        par = doc.add_paragraph(t); par.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY; return par
    def sig(tipo): return f"{tipo} {cnt[tipo] + 1}"
    def fuente(t=CONS):
        par = doc.add_paragraph(); par.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = par.add_run(f"Fuente: {t}"); r.italic = True; r.font.size = Pt(9)
    def leyenda(tipo, titulo):
        cnt[tipo] += 1
        c = doc.add_paragraph(); c.alignment = WD_ALIGN_PARAGRAPH.CENTER; c.paragraph_format.keep_with_next = True
        r = c.add_run(f"{tipo} {cnt[tipo]} {titulo}"); r.bold = True; r.font.size = Pt(9.5)
    def fig(ruta, titulo, ancho=15, f=CONS):
        ruta = Path(ruta)
        if not ruta.exists(): return False
        leyenda("Figura", titulo)
        par = doc.add_paragraph(); par.alignment = WD_ALIGN_PARAGRAPH.CENTER; par.paragraph_format.keep_with_next = True
        par.add_run().add_picture(_liviana(ruta), width=Cm(ancho)); fuente(f); return True
    def g(nombre, titulo, ancho=15, f=CONS): return fig(Path(fig_dir) / nombre, titulo, ancho, f)
    def m(nombre, titulo): return fig(map_dir / nombre, titulo, 16) if map_dir else False
    def tabla(titulo, enc, filas, anchos=None, f=CONS, size=8.5):
        leyenda("Tabla", titulo)
        t = doc.add_table(rows=1, cols=len(enc)); t.style = "Table Grid"
        for i, e in enumerate(enc):
            c = t.rows[0].cells[i]; c.text = ""; r = c.paragraphs[0].add_run(str(e)); r.bold = True; r.font.size = Pt(size)
            r.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF); c.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER; _sombra(c, "1F4E79")
        for fila in filas:
            row = t.add_row().cells
            for i, v in enumerate(fila):
                row[i].text = ""; r = row[i].paragraphs[0].add_run("" if v is None or (isinstance(v, float) and pd.isna(v)) else str(v))
                r.font.size = Pt(size); row[i].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.LEFT if i == 0 else WD_ALIGN_PARAGRAPH.CENTER
        if anchos:
            for row in t.rows:
                for c, w in zip(row.cells, anchos): c.width = Cm(w)
        fuente(f)

    R = json.load(open(f"{fig_dir}/resumen_meteorologia.json"))
    secos = sup.get("meses_secos", [12, 1, 2, 3]); lluv = [k for k in range(1, 13) if k not in secos]
    if abs(p.lat) > 23.5:
        temporadas = (f"vegetación activa ({_rango(lluv)}) y vegetación latente en el invierno ({_rango(secos)}), "
                      "con los valores de AERSURFACE de pleno verano y de invierno sin nieve, respectivamente")
    elif secos:
        temporadas = (f"lluviosa ({_rango(lluv)}), con vegetación en pleno desarrollo, y seca ({_rango(secos)}, meses con menos de 60 mm "
                      "de lluvia según el WRF), con vegetación latente")
    else:
        temporadas = "una sola temporada con vegetación en pleno desarrollo, porque ningún mes tiene menos de 60 mm de lluvia según el WRF"
        lluv = list(range(1, 13))

    t = doc.add_paragraph(); t.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = t.add_run("INFORME METEOROLÓGICO PARA EL MODELO DE DISPERSIÓN AERMOD"); r.bold = True; r.font.size = Pt(15); r.font.color.rgb = AZUL
    t = doc.add_paragraph(); t.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = t.add_run(f"{p.nombre}\nAño {p.anio}"); r.font.size = Pt(12)

    # ------------------------------------------------------------------ 1
    h("1. Datos del proyecto")
    p_(f"El presente informe documenta la generación de la meteorología horaria del año {p.anio} para el modelo de dispersión AERMOD en "
       f"el proyecto {p.nombre}, a partir del modelo de mesoescala WRF, del procesador MMIF y del preprocesador meteorológico AERMET.")
    tabla("Datos del proyecto", ["PARÁMETRO", "VALOR"], [
        ["Proyecto", p.nombre], ["País", nombre_pais(p.pais) or "—"], ["Coordenadas geográficas (WGS 84)", lat_txt],
        ["Coordenadas planas", nombre_crs(p.epsg)], ["Año modelado", p.anio],
        ["Zona horaria", f"{p.utc_txt}, hora estándar local sin horario de verano ({p.tz})"],
        ["Horas del archivo de superficie", f"{_n(aer['horas'], 0)} ({_n(aer['pct_validas'], 1)} % con viento válido)"]], [6, 9.6])

    # ------------------------------------------------------------------ 2
    h("2. Modelo de mesoescala WRF")
    p_("Debido a que, por lo general, en las áreas de los proyectos no existen estaciones meteorológicas con registro horario de todas las "
       f"variables requeridas por AERMET, la meteorología se generó con el modelo de mesoescala WRF (Weather Research and Forecasting) para "
       f"{'el año ' + str(p.anio) + ' completo' if p.anio_completo else 'los meses ' + ', '.join(MESES[m - 1] for m in sorted(p.meses)) + ' de ' + str(p.anio)}, forzado con el reanálisis ERA5. La configuración se presenta en la {sig('Tabla')}.")
    tabla("Configuración del modelo WRF", ["PARÁMETRO", "CONFIGURACIÓN"], [
        ["Versión", "WRF-ARW 4.6.1 / WPS 4.6.0"],
        ["Condiciones iniciales y de frontera", "Reanálisis ERA5 (ECMWF), niveles de presión y superficie, cada 3 horas"],
        ["Periodo", f"1 de enero a 31 de diciembre de {p.anio}, en 12 corridas mensuales con 24 horas de ajuste que se descartan" if p.anio_completo
                    else f"{', '.join(MESES[m - 1] for m in sorted(p.meses))} de {p.anio} (prueba de configuración), con 24 horas de ajuste que se descartan"],
        ["Dominios", f"Dos dominios anidados centrados en el proyecto ({lat3}): d01 de 18 km "
                     "(91 × 91 puntos) y d02 de 6 km (55 × 55 puntos), relación de anidamiento 3" if not p.d03 else
                     f"Tres dominios anidados centrados en el proyecto ({lat3}): d01 de 18 km (91 × 91 puntos), d02 de 6 km "
                     f"(55 × 55 puntos) y d03 de 2 km ({p.d03_celdas} × {p.d03_celdas} puntos), relación de anidamiento 3 y paso de "
                     "tiempo con razón 3 entre dominios; terreno GMTED2010 de 30\" y uso del suelo CGLC de 100 m en d03"],
        ["Proyección", "Mercator" if proyeccion(p.lat) == "mercator" else "Lambert conforme"], ["Niveles verticales", "45 niveles"],
        ["Uso del suelo", "CGLC-MODIS-LCZ (61 categorías)"], ["Microfísica", "Thompson (opción 8)"],
        ["Radiación de onda larga y corta", "RRTMG (opción 4)"], ["Capa superficial", "MM5 revisada (opción 1)"],
        ["Modelo de suelo", "Noah (opción 2)"], ["Capa límite planetaria", "MYNN 2.5 (opción 5)" if p.pbl == "mynn" else "Yonsei University, YSU (opción 1)"],
        ["Corrección del viento por relieve", _topo_txt(p)],
        ["Cúmulos", "Grell-Freitas (opción 3) en ambos dominios" if not p.d03 else
                    "Grell-Freitas (opción 3) en d01 y d02; sin parametrización en d03 (convección resuelta a 2 km)"],
        ["Asimilación", "Nudging de análisis a ERA5 solo en d01 y fuera de la capa límite"]], [5.0, 10.6])
    if m("mapa_dominios_wrf.png", "Dominios de modelación del modelo WRF"): pass
    m("mapa_punto_wrf.png", "Ubicación del punto de extracción del modelo WRF")

    # ------------------------------------------------------------------ 3
    h("3. Procesamiento con MMIF y AERMET")
    p_(f"Las salidas horarias del dominio {'d03 (2 km)' if p.d03 else 'd02 (6 km)'} se procesaron con MMIF (Mesoscale Model Interface) versión 4.1.1 en la celda del proyecto "
       f"({lat_txt}), en hora estándar local {p.utc_txt}, para generar los archivos de entrada de AERMET 24142 en la vía "
       f"de datos pronosticados (datos de superficie y perfiles verticales). La altura de mezcla se calculó con AERMET. El archivo de "
       f"superficie resultante tiene {_n(aer['horas'], 0)} horas, de las cuales {_n(aer['horas_sin_viento'], 0)} están sin dato de viento "
       f"({_n(aer['pct_validas'], 1)} % de horas válidas).")

    # ------------------------------------------------------------------ 4
    h("4. Parámetros de superficie")
    if "CORINE" in sup["fuente"]:
        txt = (f"a partir del mapa de coberturas de la tierra del proyecto (metodología CORINE Land Cover), "
               f"homologado a las categorías de uso del suelo de AERSURFACE y completado con el uso del suelo del modelo WRF donde la capa no "
               f"cubre (la capa cubre el {_n(100 * sup['cobertura_1km'], 0)} % del radio de 1 km y el {_n(100 * sup['cobertura_10km'], 0)} % "
               f"del área de 10 × 10 km)")
    else:
        txt = "a partir del uso del suelo CGLC-MODIS-LCZ del modelo WRF, homologado a las categorías de uso del suelo de AERSURFACE"
    p_(f"La rugosidad superficial, el albedo y la relación de Bowen se calcularon con el método de AERSURFACE de la US EPA {txt}: rugosidad "
       f"por sectores de 30° en un radio de 1 km con ponderación por el inverso de la distancia; albedo y relación de Bowen en un dominio de "
       f"10 km × 10 km. Se definieron dos temporadas: {temporadas}. Los valores se presentan en la {sig('Tabla')}.")
    zl, zs = sup["z0"]["lluviosa"], sup["z0"]["seca"]
    tabla("Parámetros de superficie por sector y temporada",
          ["SECTOR", "ALBEDO SECA", "BOWEN SECA", "RUGOSIDAD SECA (m)", "ALBEDO LLUVIOSA", "BOWEN LLUVIOSA", "RUGOSIDAD LLUVIOSA (m)"],
          [[f"{30 * k}° – {30 * (k + 1)}°", _n(sup["albedo"]["seca"], 2), _n(sup["bowen"]["seca"], 2), _n(zs[k], 3),
            _n(sup["albedo"]["lluviosa"], 2), _n(sup["bowen"]["lluviosa"], 2), _n(zl[k], 3)] for k in range(12)],
          [2.4, 2.1, 2.1, 2.3, 2.1, 2.1, 2.3], size=8)
    if sup.get("codigos_sin_equivalencia"):
        p_("Los siguientes códigos de cobertura no tienen equivalencia en AERSURFACE y se reemplazaron por el uso del suelo del modelo WRF: "
           + ", ".join(sup["codigos_sin_equivalencia"]) + ".")
    m("mapa_coberturas.png", "Coberturas de la tierra empleadas en los parámetros de superficie")

    # ------------------------------------------------------------------ 5
    h("5. Caracterización meteorológica del año modelado")
    lm = R["lluvia_mensual"]; o = sorted(range(12), key=lambda k: -lm[k])
    p_(f"La precipitación anual simulada fue de {_n(R['lluvia_total'])} mm. Los meses más lluviosos fueron {MESES[o[0]]} "
       f"({_n(lm[o[0]])} mm) y {MESES[o[1]]} ({_n(lm[o[1]])} mm), y el más seco {MESES[o[-1]]} ({_n(lm[o[-1]])} mm). La temperatura media "
       f"fue de {_n(R['t_media'])} °C, con promedios mensuales entre {_n(R['t_mes_min'])} y {_n(R['t_mes_max'])} °C "
       f"({sig('Figura')} y Figura {cnt['Figura'] + 2}).")
    g("precipitacion.png", f"Precipitación mensual (WRF, {p.anio})", 14)
    g("temperatura.png", f"Temperatura promedio, máxima y mínima diaria ({p.anio})", 14)
    p_(f"Predominan los vientos del {DIRN.get(R['dir1'], R['dir1'])} ({_n(R['f1'])} % de las horas) y del "
       f"{DIRN.get(R['dir2'], R['dir2'])} ({_n(R['f2'])} %), con velocidad media de {_n(R['ws_media'], 2)} m/s y {_n(R['calma'])} % de "
       f"calmas. Las velocidades medias por hora y mes varían entre {_n(R['ws_hm_min'])} y {_n(R['ws_hm_max'])} m/s "
       f"({sig('Figura')} a Figura {cnt['Figura'] + 4}).")
    g("rosa_anual.png", f"Rosa de vientos anual ({p.anio})", 12)
    g("rosas_mensuales.png", f"Rosas de vientos mensuales ({p.anio})", 15)
    g("rosa_horaria.png", f"Rosas de vientos por periodo del día ({p.anio})", 15.5)
    g("velocidad_viento.png", "Velocidad media del viento por hora y mes (m/s)", 14)
    p_(f"La radiación solar alcanza en promedio {_n(R['rad_max'], 0)} W/m² al mediodía. La capa límite convectiva llega en promedio hasta "
       f"{_n(R['cbl_max'], 0)} m y la capa estable o mecánica hasta {_n(R['sbl_max'], 0)} m. El {_n(R['frac_estable'])} % de las horas "
       f"presenta condiciones estables, principalmente en la noche ({sig('Figura')} a Figura {cnt['Figura'] + 3}).")
    g("radiacion.png", "Radiación solar incidente por hora y mes (W/m²)", 14)
    g("capa_mezcla.png", "Altura de la capa de mezcla (CBL y SBL) por hora", 14)
    g("estabilidad.png", "Estabilidad atmosférica (inverso de la longitud de Monin-Obukhov) por hora y mes", 14)

    # ------------------------------------------------------------------ 6
    h("6. Validación de la meteorología")
    if val is not None and len(val):
        n_est = len(set(val.nombre))
        p_(f"La meteorología simulada se comparó con las series horarias de {p.anio} de {n_est} estaciones {ftxt} ubicadas a "
           f"menos de {_n(p.radio_km, 0)} km del proyecto, con los estadísticos sesgo, error absoluto medio, raíz del error cuadrático medio "
           f"(RMSE) e índice de concordancia (IOA), y con los criterios de desempeño de modelos meteorológicos para terreno simple y para "
           f"terreno complejo o costero.")
        m("mapa_estaciones.png", f"Estaciones {ftxt} empleadas en la validación")
        p_(f"Los resultados se presentan en la {sig('Tabla')}.")
        fil = []
        for v in val.itertuples():
            if str(v.variable).startswith("Humedad"): continue
            fil.append([v.nombre, v.variable, v.n, _n(v.sesgo, 2) if not pd.isna(v.sesgo) else "", _n(v.error_abs, 2),
                        "" if pd.isna(v.ioa) else _n(v.ioa, 2), v.terreno_simple, v.terreno_complejo])
        tabla(f"Desempeño del modelo WRF frente a las estaciones {ftxt} ({p.anio})",
              ["ESTACIÓN", "VARIABLE", "N", "SESGO", "ERROR ABS.", "IOA", "TERRENO SIMPLE", "TERRENO COMPLEJO"],
              fil, [3.0, 3.2, 1.1, 1.3, 1.4, 1.1, 1.7, 1.7], f=fuente_ideam, size=7)
        vv = val[val.variable.str.startswith("Velocidad")]
        tt = val[val.variable.str.startswith("Temperatura")]
        frases = []
        if len(tt): frases.append(f"la temperatura presenta un índice de concordancia entre {_n(tt.ioa.min(), 2)} y {_n(tt.ioa.max(), 2)}")
        if len(vv):
            frases.append(f"la velocidad del viento tiene un sesgo entre {_n(vv.sesgo.min(), 2)} y {_n(vv.sesgo.max(), 2)} m/s y cumple los "
                          f"criterios de terreno complejo en {int((vv.terreno_complejo == 'Cumple').sum())} de {len(vv)} estaciones")
        if frases:
            p_("En síntesis, " + "; ".join(frases) + ". Un sesgo positivo de la velocidad del viento favorece la dispersión, por lo que los "
               "resultados del modelo deben leerse con esa limitación.")
        e1 = R.get("estacion_figuras", "la estación más cercana")
        g("validacion_ciclo_diurno.png", f"Ciclo diurno simulado y observado en {e1}", 16, fuente_ideam)
        g("validacion_rosas.png", f"Rosas de vientos observada y simulada en {e1} y rosa del proyecto", 16, fuente_ideam)
        g("validacion_sesgo_mensual.png", "Sesgo mensual de la velocidad del viento y de la temperatura (WRF – observado)", 16, fuente_ideam)
    else:
        p_("No se realizó la validación o no se encontraron estaciones con datos horarios suficientes en el radio definido.")

    # ------------------------------------------------------------------ 7
    h("7. Archivos entregados")
    tabla("Archivos entregados", ["CARPETA", "CONTENIDO"], [
        ["1. Informe", "Este informe"],
        ["2. Meteorologia AERMOD", f"{Path(aer['sfc']).name} y {Path(aer['pfl']).name} (SURFFILE y PROFFILE de AERMOD), AERSFC.DAT, "
                                   f"características de superficie, serie horaria del WRF y registros de MMIF y AERMET"],
        ["3. Configuracion de los modelos", "namelist.wps, namelist.input, mmif.inp y archivo de control de AERMET"],
        ["4. Graficas", "Gráficas de la caracterización meteorológica"],
        ["5. Validacion meteorologia", "Estadísticos de validación, parejas horarias observado-simulado y gráficas de validación"],
        ["6. Mapas", "Mapas del punto WRF, de los dominios, de las coberturas y de las estaciones"]], [5.0, 10.6])
    doc.save(salida)
