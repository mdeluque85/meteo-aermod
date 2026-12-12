import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import streamlit as st
from comun import encabezado, GENERAL
from meteo.config import CDSAPI_RC, DATOS, listar_proyectos

encabezado("Meteorología para AERMOD", "Seruans · WRF 4.6.1 → MMIF 4.1.1 → AERMET 24142 · Latinoamérica y el Caribe")

st.markdown("""
Esta herramienta genera el **año meteorológico** que necesita AERMOD para cualquier proyecto en Latinoamérica y el Caribe:
descarga ERA5, corre WRF a 6 km centrado en el proyecto, calcula los parámetros de superficie con el método de
AERSURFACE, procesa con MMIF y AERMET y valida el modelo con estaciones cercanas (IDEAM en Colombia, INMET en Brasil, DMC en Chile, SMN en Argentina, NOAA GHCNh en los
demás países) y, si los tienes, con tus propios datos horarios. El país, la zona horaria y las coordenadas planas se detectan solos.

**Lo que entrega:** los archivos `.SFC` y `.PFL` para AERMOD, las gráficas (rosas, temperatura, lluvia, capa de mezcla,
estabilidad), la validación y un informe en Word, todo en un solo `.zip`.
""")

c1, c2, c3 = st.columns(3)
clave = CDSAPI_RC.exists()
geog = (DATOS / "WPS_GEOG" / ".listo").exists()
c1.markdown(f"<div class='tarjeta'><b>Clave de Copernicus</b><br>{'<span class=ok>Guardada</span>' if clave else '<span class=mal>Falta: ve a Configuración</span>'}</div>", unsafe_allow_html=True)
c2.markdown(f"<div class='tarjeta'><b>Datos geográficos de WRF</b><br>{'<span class=ok>Descargados</span>' if geog else '<span class=pend>Se descargan solos con el primer proyecto (2,6 GB)</span>'}</div>", unsafe_allow_html=True)
proy = listar_proyectos()
c3.markdown(f"<div class='tarjeta'><b>Proyectos</b><br>{len(proy)} en total · {sum(e['general'] == 'corriendo' for _, e in proy)} corriendo</div>", unsafe_allow_html=True)

st.subheader("Cómo se usa")
st.markdown("""
1. **Configuración**: pega una sola vez tu clave de Copernicus (ERA5).
2. **Nuevo proyecto**: nombre, coordenadas, año y, si la tienes, la capa de coberturas CORINE Land Cover del proyecto. Clic en **Correr**.
3. **Proyectos**: mira el avance. Un año completo tarda de uno a varios días según los núcleos del equipo.
   Puedes cerrar el navegador o apagar el equipo: al volver a iniciar, sigue donde iba.
4. Cuando termine, descarga el `.zip` con los resultados.
""")
if proy:
    st.subheader("Últimos proyectos")
    for p, e in proy[:5]:
        st.write(f"**{p.nombre}** · {p.anio} · {GENERAL.get(e['general'], e['general'])}")
