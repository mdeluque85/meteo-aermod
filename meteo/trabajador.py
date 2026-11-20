"""Trabajador: toma los proyectos en cola (uno a la vez) y los corre. Si se apagó el equipo, retoma donde iba."""
import time, traceback
from .config import listar_proyectos, leer_estado, escribir_estado
from .flujo import correr_proyecto


def ciclo():
    print("meteo-aermod: trabajador listo", flush=True)
    while True:
        try:
            pend = [(p, e) for p, e in listar_proyectos() if e["general"] in ("en_cola", "corriendo")]
            if pend:
                # primero los que quedaron a medias, luego los más antiguos en cola
                pend.sort(key=lambda pe: (pe[1]["general"] != "corriendo", pe[0].creado))
                p, e = pend[0]
                for k in e["etapas"].values():
                    if k["estado"] == "corriendo": k["estado"] = "pendiente"
                escribir_estado(p, e)
                print(f"Corriendo {p.id}", flush=True)
                correr_proyecto(p)
            else:
                time.sleep(10)
        except Exception:
            traceback.print_exc(); time.sleep(30)


if __name__ == "__main__":
    ciclo()
