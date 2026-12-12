import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import streamlit as st
from comun import encabezado
from meteo.config import CDSAPI_RC, DATOS

encabezado("Configuración")

st.subheader("Clave de Copernicus (ERA5)")
st.markdown("""
1. Crea una cuenta en [cds.climate.copernicus.eu](https://cds.climate.copernicus.eu) y acepta la licencia de ERA5
   (en la página del conjunto *ERA5 hourly data on pressure levels* → *Download* → *Terms of use*).
2. En tu perfil copia el **API Token** y pégalo aquí. Se guarda solo en este equipo, en la carpeta `config`.
""")
if CDSAPI_RC.exists():
    st.success("Hay una clave guardada.")
clave = st.text_input("API Token de Copernicus", type="password")
if st.button("Guardar clave", disabled=not clave.strip()):
    CDSAPI_RC.parent.mkdir(parents=True, exist_ok=True)
    CDSAPI_RC.write_text(f"url: https://cds.climate.copernicus.eu/api\nkey: {clave.strip()}\n")
    os.chmod(CDSAPI_RC, 0o600)
    st.success("Clave guardada.")

st.subheader("Cuenta de la Dirección Meteorológica de Chile (opcional)")
st.markdown("""
Solo para proyectos en Chile: con ella la validación usa las estaciones automáticas de la DMC (datos cada 15 minutos)
en lugar de las de aeropuertos de NOAA GHCNh.
1. Regístrate gratis en el [Portal de Servicios Climáticos](https://climatologia.meteochile.gob.cl/application/usuario/loginUsuario)
   y confirma el correo.
2. Copia la clave personal (token) de los servicios web que te envían al confirmar la cuenta.
3. Escribe aquí el correo de la cuenta y la clave. Se guardan solo en este equipo, en la carpeta `config`.
""")
from meteo import dmc
if dmc.credenciales(CDSAPI_RC.parent):
    st.success("Hay una cuenta de la DMC guardada.")
c1, c2 = st.columns(2)
dmc_u = c1.text_input("Correo de la cuenta DMC")
dmc_t = c2.text_input("Clave (token) DMC", type="password")
if st.button("Guardar cuenta DMC", disabled=not (dmc_u.strip() and dmc_t.strip())):
    dmc.guardar_credenciales(CDSAPI_RC.parent, dmc_u, dmc_t)
    st.success("Cuenta guardada.")

st.subheader("Espacio en disco")
try:
    import shutil
    total, usado, libre = shutil.disk_usage(DATOS if DATOS.exists() else ".")
    st.write(f"Libre: **{libre / 1e9:,.0f} GB** de {total / 1e9:,.0f} GB")
    st.caption("Un proyecto usa unos 25 GB de ERA5 (se comparte entre proyectos cercanos del mismo año) y unos 15 GB de salidas de WRF.")
except Exception:
    pass
