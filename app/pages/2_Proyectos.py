import sys, os, shutil
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import streamlit as st
from comun import encabezado, ICONO, GENERAL
from meteo.config import ETAPAS, listar_proyectos, escribir_estado

encabezado("Proyectos", "Avance de cada proyecto. La página se actualiza sola cada 30 segundos.")
proy = listar_proyectos()
if not proy:
    st.info("Todavía no hay proyectos. Crea uno en **Nuevo proyecto**.")
for p, e in proy:
    est = GENERAL.get(e["general"], e["general"])
    hechas = sum(v.get("estado") == "ok" for v in e.get("etapas", {}).values())
    with st.expander(f"**{p.nombre}** · {p.anio} · {est} · {hechas}/{len(ETAPAS)} etapas", expanded=e["general"] in ("corriendo", "error")):
        c1, c2 = st.columns([2, 1])
        with c1:
            for k, nom in ETAPAS:
                v = e.get("etapas", {}).get(k, {"estado": "pendiente"})
                txt = f"{ICONO.get(v['estado'], '⬜')} **{nom}**"
                if v.get("mensaje"): txt += f" — {v['mensaje']}"
                st.markdown(txt)
                if v["estado"] == "corriendo":
                    st.progress(min(max(v.get("avance", 0), 0), 1))
        with c2:
            from meteo.region import nombre_pais
            st.caption(f"{nombre_pais(p.pais)} · {p.lat:.4f}, {p.lon:.4f} · {p.utc_txt}")
            st.caption(f"Núcleos: {p.nucleos} · Validación con estaciones: {'sí' if p.validar else 'no'}")
            st.caption(f"Creado: {p.creado}" + (f" · Terminado: {e['fin']}" if e.get("fin") else ""))
            z = p.carpeta / f"{p.id}_meteorologia_AERMOD.zip"
            if z.exists():
                st.download_button("⬇  Descargar resultados", z.read_bytes(), file_name=z.name, type="primary", use_container_width=True)
            if e["general"] == "error":
                if st.button("↻  Reintentar", key=f"r_{p.id}", use_container_width=True):
                    for v in e["etapas"].values():
                        if v["estado"] in ("error", "corriendo"): v["estado"] = "pendiente"
                    e["general"] = "en_cola"; escribir_estado(p, e); st.rerun()
            reg = p.carpeta / "registro.txt"
            if reg.exists():
                with st.popover("Ver registro"):
                    st.code(reg.read_text(errors="ignore")[-6000:])
            if e["general"] != "corriendo":
                if st.button("🗑  Borrar proyecto", key=f"b_{p.id}", use_container_width=True):
                    st.session_state[f"conf_{p.id}"] = True
                if st.session_state.get(f"conf_{p.id}"):
                    st.warning("Se borran todos los archivos del proyecto.")
                    if st.button("Sí, borrar", key=f"s_{p.id}"):
                        shutil.rmtree(p.carpeta); st.rerun()

if any(e["general"] == "corriendo" for _, e in proy):
    import time; time.sleep(30); st.rerun()
