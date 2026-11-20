"""Informe meteorológico (Word) y resumen en Excel de cada proyecto."""
import json
from pathlib import Path
import pandas as pd
from docx import Document
from docx.shared import Pt, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH

AZUL = RGBColor(0x1F, 0x4E, 0x79)


def _n(x, d=1):
    return f"{x:,.{d}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def generar(p, fig_dir, sup, aer, val, salida):
    doc = Document()
    st = doc.styles["Normal"]; st.font.name = "Arial"; st.font.size = Pt(10.5)
    for s in doc.sections: s.left_margin = s.right_margin = Cm(2.5)
    cnt = {"Figura": 0, "Tabla": 0}

    def h(t, n=1):
        par = doc.add_heading(t, n)
        for r in par.runs: r.font.color.rgb = AZUL; r.font.name = "Arial"
    def p_(t):
        par = doc.add_paragraph(t); par.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY; return par
    def fuente():
        par = doc.add_paragraph(); par.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = par.add_run("Fuente: SERUANS ENVIRONMENT S.A.S."); r.italic = True; r.font.size = Pt(8.5)
    def fig(f, titulo, ancho=15):
        if not Path(f"{fig_dir}/{f}").exists(): return
        cnt["Figura"] += 1
        c = doc.add_paragraph(); c.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = c.add_run(f"Figura {cnt['Figura']} {titulo}"); r.bold = True; r.font.size = Pt(9.5)
        doc.add_paragraph().add_run().add_picture(f"{fig_dir}/{f}", width=Cm(ancho)); doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
        fuente()
    def tabla(titulo, enc, filas, anchos=None):
        cnt["Tabla"] += 1
        c = doc.add_paragraph(); c.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = c.add_run(f"Tabla {cnt['Tabla']} {titulo}"); r.bold = True; r.font.size = Pt(9.5)
        t = doc.add_table(rows=1, cols=len(enc)); t.style = "Light Grid Accent 1"
        for i, e in enumerate(enc): t.rows[0].cells[i].text = str(e)
        for f in filas:
            row = t.add_row().cells
            for i, v in enumerate(f): row[i].text = str(v)
        for row in t.rows:
            for c in row.cells:
                for pp in c.paragraphs:
                    for rr in pp.runs: rr.font.size = Pt(8.5)
        fuente()

    R = json.load(open(f"{fig_dir}/resumen_meteorologia.json"))
    t = doc.add_paragraph(); t.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = t.add_run("INFORME METEOROLÓGICO PARA AERMOD"); r.bold = True; r.font.size = Pt(16); r.font.color.rgb = AZUL
    t = doc.add_paragraph(); t.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = t.add_run(f"{p.nombre}\nAño {p.anio} – WRF 4.6.1, MMIF 4.1.1 y AERMET 24142"); r.font.size = Pt(12)

    h("1. Datos del proyecto")
    tabla("Datos del proyecto", ["Parámetro", "Valor"], [
        ["Proyecto", p.nombre], ["Coordenadas (WGS84)", f"{p.lat:.4f}° N; {p.lon:.4f}°"], ["Año modelado", p.anio],
        ["Zona horaria", "UTC-5 (Colombia)"], ["Horas del archivo de superficie", f"{aer['horas']} ({_n(aer['pct_validas'], 2)} % con viento válido)"]])

    h("2. Modelo WRF")
    p_("La meteorología se generó con el modelo de mesoescala WRF-ARW 4.6.1 forzado con el reanálisis ERA5 (horario, cada 3 horas en la "
       "frontera), en dos dominios anidados centrados en el proyecto: d01 de 18 km (91 × 91 celdas) y d02 de 6 km (55 × 55 celdas). "
       "El año se simuló en corridas mensuales con 24 horas de arranque que se descartan.")
    tabla("Configuración del modelo WRF", ["Parámetro", "Configuración"], [
        ["Versión", "WRF-ARW 4.6.1 / WPS 4.6.0"], ["Forzante", "ERA5 (ECMWF), 37 niveles de presión y superficie"],
        ["Dominios", "d01 18 km (91 × 91); d02 6 km (55 × 55); relación 3"], ["Niveles verticales", "45, primera capa de unos 30 m"],
        ["Uso del suelo", "CGLC-MODIS-LCZ (61 categorías, 100 m)"], ["Microfísica", "Thompson"], ["Radiación", "RRTMG (onda larga y corta)"],
        ["Capa superficial", "MM5 revisada"], ["Suelo", "Noah"], ["Capa límite", "YSU"], ["Cúmulos", "Grell-Freitas"],
        ["Asimilación", "Nudging de análisis a ERA5 solo en d01, fuera de la capa límite"]])

    h("3. MMIF, superficie y AERMET")
    p_(f"Las salidas horarias del dominio d02 se procesaron con MMIF 4.1.1 en la celda del proyecto para la ruta de datos pronosticados "
       f"de AERMET 24142, que calculó la altura de mezcla. Los parámetros de superficie se calcularon con el método de AERSURFACE usando "
       f"{sup['fuente']}: rugosidad en 12 sectores de 30° en 1 km y albedo y relación de Bowen en 10 × 10 km.")
    tabla("Parámetros de superficie", ["Temporada", "Albedo", "Bowen", "Rugosidad mínima (m)", "Rugosidad máxima (m)"], [
        ["Lluviosa", _n(sup["albedo"]["lluviosa"], 2), _n(sup["bowen"]["lluviosa"], 2), _n(min(sup["z0"]["lluviosa"]), 3), _n(max(sup["z0"]["lluviosa"]), 3)],
        ["Seca", _n(sup["albedo"]["seca"], 2), _n(sup["bowen"]["seca"], 2), _n(min(sup["z0"]["seca"]), 3), _n(max(sup["z0"]["seca"]), 3)]])

    h("4. Caracterización meteorológica del año")
    p_(f"La precipitación simulada del año fue de {_n(R['lluvia_total'])} mm y la temperatura media de {_n(R['t_media'])} °C, con promedios "
       f"mensuales entre {_n(R['t_mes_min'])} y {_n(R['t_mes_max'])} °C. Predominan los vientos del {R['dir1']} ({_n(R['f1'])} % de las horas) "
       f"y del {R['dir2']} ({_n(R['f2'])} %), con velocidad media de {_n(R['ws_media'], 2)} m/s y {_n(R['calma'])} % de calmas. La capa "
       f"límite convectiva alcanza en promedio {_n(R['cbl_max'], 0)} m y el {_n(R['frac_estable'])} % de las horas son estables.")
    for f, tt in [("precipitacion.png", "Precipitación mensual"), ("temperatura.png", "Temperatura diaria"), ("rosa_anual.png", "Rosa de vientos anual"),
                  ("rosas_mensuales.png", "Rosas de vientos mensuales"), ("rosa_horaria.png", "Rosas de vientos por periodo del día"),
                  ("velocidad_viento.png", "Velocidad media del viento por hora y mes"), ("radiacion.png", "Radiación solar por hora y mes"),
                  ("capa_mezcla.png", "Altura de la capa de mezcla por hora"), ("estabilidad.png", "Estabilidad atmosférica por hora y mes")]:
        fig(f, tt)

    h("5. Validación con el IDEAM")
    if val is not None and len(val):
        p_("La meteorología simulada se comparó con las estaciones automáticas del IDEAM dentro del radio definido, con los criterios de "
           "desempeño para terreno simple y para terreno complejo o costero.")
        tabla("Desempeño del WRF frente al IDEAM", ["Estación", "Variable", "N", "Sesgo", "Error abs.", "IOA", "Simple", "Complejo"],
              [[r.nombre, r.variable, r.n, r.sesgo, r.error_abs, "" if pd.isna(r.ioa) else r.ioa, r.terreno_simple, r.terreno_complejo]
               for r in val.itertuples()])
        fig("validacion_ciclo_diurno.png", "Ciclo diurno simulado y observado", 16); fig("validacion_rosas.png", "Rosas de vientos observada y simulada", 16)
    else:
        p_("No se realizó la validación o no se encontraron estaciones del IDEAM con datos suficientes en el radio definido.")

    h("6. Archivos entregados")
    tabla("Archivos para AERMOD", ["Archivo", "Contenido"], [
        [Path(aer["sfc"]).name, "Archivo de superficie de AERMET (SURFFILE de AERMOD)"],
        [Path(aer["pfl"]).name, "Archivo de perfil de AERMET (PROFFILE de AERMOD)"],
        ["AERSFC.DAT", "Parámetros de superficie por mes y sector"],
        ["serie_horaria_WRF.csv", "Series horarias del WRF en el proyecto y en las estaciones"],
        [f"Validacion_WRF_IDEAM_{p.anio}.xlsx", "Estadísticos de validación (si aplica)"]])
    doc.save(salida)
