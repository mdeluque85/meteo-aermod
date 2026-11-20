"""Estilo y utilidades compartidas de la interfaz."""
import streamlit as st

CSS = """
<style>
  .block-container {padding-top: 2rem; max-width: 1100px;}
  h1, h2, h3 {color: #1F4E79;}
  .tarjeta {border: 1px solid #d9e2ec; border-radius: 10px; padding: 14px 18px; margin-bottom: 12px; background: #fbfcfe;}
  .ok {color: #2e7d32; font-weight: 600;} .mal {color: #c62828; font-weight: 600;} .pend {color: #8a8a8a;}
</style>
"""

ICONO = {"ok": "✅", "corriendo": "⏳", "error": "❌", "pendiente": "⬜"}
GENERAL = {"en_cola": "En cola", "corriendo": "Corriendo", "terminado": "Terminado", "error": "Con error", "pausado": "Pausado"}


def encabezado(titulo, sub=""):
    st.set_page_config(page_title=f"meteo-aermod · {titulo}", page_icon="🌬️", layout="wide")
    st.markdown(CSS, unsafe_allow_html=True)
    st.title(titulo)
    if sub:
        st.caption(sub)
