"""Gráficas de la meteorología del año: precipitación, temperatura, rosas, velocidad, radiación,
capa de mezcla, estabilidad y validación."""
import json, glob
import numpy as np, pandas as pd, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 8, "axes.spines.top": False, "axes.spines.right": False,
                     "axes.grid": True, "grid.color": "#e3e3e3", "grid.linewidth": .6, "axes.edgecolor": "#666"})
MES = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]
DIRS = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]
BINS = [0.5, 1.5, 3.1, 5.1, 8.0, 99]; BL = ["0,5-1,5", "1,5-3,1", "3,1-5,1", "5,1-8,0", "> 8,0"]
BC = ["#c6dbef", "#6baed6", "#2171b5", "#08519c", "#08306b"]
COLS = ["yr", "mo", "dy", "jd", "hr", "H", "us", "ws_", "vptg", "zic", "zim", "L", "z0", "b0", "r", "ws", "wd", "zref", "t", "zt"]


def leer_sfc(f):
    S = pd.read_csv(f, sep=r"\s+", skiprows=1, header=None, usecols=range(20), names=COLS)
    for c in ["zic", "zim", "ws", "wd", "t", "H"]: S.loc[S[c].abs() >= 900, c] = np.nan
    S.loc[S.L <= -99990, "L"] = np.nan; S["Tc"] = S.t - 273.15
    S["fecha"] = pd.to_datetime(dict(year=np.where(S.yr < 100, S.yr + 2000, S.yr), month=S.mo, day=S.dy))
    return S


def _g(fig, d, n):
    fig.savefig(f"{d}/{n}", dpi=200, bbox_inches="tight"); plt.close(fig)


def rosa(ax, ws, wd, titulo=None, rmax=None, chica=False, leyenda=False):
    ok = np.isfinite(ws) & np.isfinite(wd); ws, wd = ws[ok], wd[ok]; n = len(ws)
    sec = ((wd + 11.25) % 360 // 22.5).astype(int); th = np.deg2rad(np.arange(16) * 22.5); base = np.zeros(16)
    for k in range(5):
        m = (ws >= BINS[k]) & (ws < BINS[k + 1])
        f = np.bincount(sec[m], minlength=16) / max(n, 1) * 100
        ax.bar(th, f, width=np.deg2rad(20), bottom=base, color=BC[k], edgecolor="w", lw=.3, label=BL[k] + " m/s"); base += f
    ax.set_theta_zero_location("N"); ax.set_theta_direction(-1)
    if rmax: ax.set_ylim(0, rmax)
    if chica:
        ax.set_yticks(np.arange(10, (rmax or 40) + 1, 10)); ax.set_yticklabels([])
        ax.set_xticks(th[::4]); ax.set_xticklabels(["N", "E", "S", "W"], fontsize=6)
    else:
        ax.set_xticks(th[::2]); ax.set_xticklabels(DIRS[::2], fontsize=6); ax.tick_params(axis="y", labelsize=5)
        ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, p: f"{v:.0f} %"))
    if titulo: ax.set_title(titulo, fontsize=8, fontweight="bold", pad=8)
    if leyenda: ax.legend(loc="center left", bbox_to_anchor=(1.12, .5), fontsize=7, title="Velocidad", title_fontsize=7, frameon=False)
    return (ws < 0.5).mean() * 100 if n else np.nan


def _calor(d, tabla, n, etiqueta, cmap, **kw):
    fig, ax = plt.subplots(figsize=(6.6, 4.4))
    im = ax.imshow(tabla.values, aspect="auto", cmap=cmap, origin="lower", **kw)
    ax.set_xticks(range(len(tabla.columns))); ax.set_xticklabels([MES[int(c) - 1] for c in tabla.columns])
    ax.set_yticks(range(0, len(tabla.index), 2)); ax.set_yticklabels([f"{int(h) % 24:02d}:00" for h in tabla.index[::2]])
    ax.set_ylabel("Hora local"); ax.grid(False); cb = fig.colorbar(im, ax=ax, pad=.02); cb.set_label(etiqueta); _g(fig, d, n)


def todas(sfc, W, d, val_dir=None):
    """sfc: archivo .SFC; W: serie horaria WRF (DataFrame con punto PROYECTO); d: carpeta de salida."""
    S = leer_sfc(sfc); R = {}
    w = W[W.punto == "PROYECTO"].copy(); w["fecha"] = pd.to_datetime(w.fecha); anio = int(S.yr.mode()[0]); anio += 2000 if anio < 100 else 0
    w = w[w.fecha.dt.year == anio]
    # precipitación
    pm = w.groupby(w.fecha.dt.month).lluvia_h.sum().reindex(range(1, 13), fill_value=0)
    fig, ax = plt.subplots(figsize=(6.6, 3.2)); ax.bar(range(1, 13), pm.values, color="#2b8cbe", width=.7)
    for i, v in enumerate(pm.values, 1): ax.text(i, v + max(pm.max() * .01, 1), f"{v:.0f}", ha="center", fontsize=7)
    ax.set_xticks(range(1, 13)); ax.set_xticklabels(MES); ax.set_ylabel("Precipitación (mm/mes)"); ax.grid(axis="x", visible=False)
    _g(fig, d, "precipitacion.png"); R.update(lluvia_total=float(pm.sum()), lluvia_mensual=pm.round(1).tolist())
    # temperatura
    t = S.groupby("fecha").Tc.agg(["mean", "max", "min"]); fig, ax = plt.subplots(figsize=(6.6, 3.2))
    for c, col, lab in [("max", "#d7301f", "Máxima"), ("mean", "#41ab5d", "Promedio"), ("min", "#2171b5", "Mínima")]:
        ax.plot(t.index, t[c], color=col, lw=.6, alpha=.35); ax.plot(t.index, t[c].rolling(15, center=True, min_periods=5).mean(), color=col, lw=1.8, label=lab)
    ax.set_ylabel("Temperatura (°C)"); ax.legend(ncol=3, fontsize=7, loc="lower center", frameon=False)
    ax.set_xticks([pd.Timestamp(anio, m, 15) for m in range(1, 13)]); ax.set_xticklabels(MES); _g(fig, d, "temperatura.png")
    tm = S.groupby("mo").Tc.mean(); R.update(t_media=float(S.Tc.mean()), t_mes_min=float(tm.min()), t_mes_max=float(tm.max()))
    # rosas
    fig = plt.figure(figsize=(6.2, 4.6)); ax = fig.add_subplot(projection="polar")
    calma = rosa(ax, S.ws.values, S.wd.values, leyenda=True)
    fig.text(.02, .02, f"Calmas (< 0,5 m/s): {calma:.1f} %".replace(".", ","), fontsize=7); _g(fig, d, "rosa_anual.png")
    sec = ((S.wd.dropna() + 11.25) % 360 // 22.5).astype(int); fr = np.bincount(sec, minlength=16) / len(sec) * 100; o = np.argsort(fr)[::-1]
    R.update(ws_media=float(S.ws.mean()), calma=float(calma), dir1=DIRS[o[0]], f1=float(fr[o[0]]), dir2=DIRS[o[1]], f2=float(fr[o[1]]),
             horas_validas=int(S.ws.notna().sum()), horas=len(S))
    mx = 0
    for m in range(1, 13):
        x = S[S.mo == m].wd.dropna(); s_ = ((x + 11.25) % 360 // 22.5).astype(int)
        if len(x): mx = max(mx, (np.bincount(s_, minlength=16) / len(x) * 100).max())
    fig, axs = plt.subplots(3, 4, figsize=(7.2, 7.4), subplot_kw=dict(projection="polar"))
    for m, ax in zip(range(1, 13), axs.ravel()): rosa(ax, S[S.mo == m].ws.values, S[S.mo == m].wd.values, titulo=MES[m - 1], rmax=np.ceil(mx / 10) * 10, chica=True)
    h, l = axs[0, 0].get_legend_handles_labels(); fig.legend(h, l, loc="lower center", ncol=5, fontsize=7, frameon=False)
    fig.text(.5, .055, "Círculos concéntricos cada 10 % de frecuencia", ha="center", fontsize=6.5)
    fig.subplots_adjust(left=.03, right=.97, top=.95, bottom=.1, hspace=.38, wspace=.25); _g(fig, d, "rosas_mensuales.png")
    PER = [("00:00 – 06:00", 1, 6), ("06:00 – 12:00", 7, 12), ("12:00 – 18:00", 13, 18), ("18:00 – 24:00", 19, 24)]
    fig, axs = plt.subplots(1, 4, figsize=(7.4, 2.6), subplot_kw=dict(projection="polar"))
    for (tt, a, b), ax in zip(PER, axs): x = S[(S.hr >= a) & (S.hr <= b)]; rosa(ax, x.ws.values, x.wd.values, titulo=tt, rmax=50, chica=True)
    h, l = axs[0].get_legend_handles_labels(); fig.legend(h, l, loc="lower center", ncol=5, fontsize=7, frameon=False)
    fig.text(.5, .13, "Círculos concéntricos cada 10 % de frecuencia", ha="center", fontsize=6.5)
    fig.subplots_adjust(left=.03, right=.97, top=.86, bottom=.22, wspace=.5); _g(fig, d, "rosa_horaria.png")
    # velocidad, radiación, capa de mezcla, estabilidad
    p = S.pivot_table(index="hr", columns="mo", values="ws", aggfunc="mean"); _calor(d, p, "velocidad_viento.png", "Velocidad del viento (m/s)", "YlGnBu")
    R.update(ws_hm_min=float(np.nanmin(p.values)), ws_hm_max=float(np.nanmax(p.values)))
    w["hr"] = w.fecha.dt.hour; w["mo"] = w.fecha.dt.month
    p = w.pivot_table(index="hr", columns="mo", values="SWDOWN", aggfunc="mean"); _calor(d, p, "radiacion.png", "Radiación solar incidente (W/m²)", "YlOrRd")
    R.update(rad_max=float(np.nanmax(p.values)))
    g = S.groupby("hr")[["zic", "zim"]].mean(); fig, ax = plt.subplots(figsize=(6.6, 3.2))
    ax.plot(g.index, g.zic, color="#e6550d", lw=2, marker="o", ms=3, label="Capa límite convectiva (CBL)")
    ax.plot(g.index, g.zim, color="#3182bd", lw=2, marker="o", ms=3, label="Capa límite estable o mecánica (SBL)")
    ax.set_xticks(range(1, 25, 2)); ax.set_xticklabels([f"{h:02d}:00" for h in range(1, 25, 2)], rotation=45); ax.set_ylabel("Altura (m)")
    ax.legend(fontsize=7, frameon=False); _g(fig, d, "capa_mezcla.png")
    R.update(cbl_max=float(g.zic.max()), sbl_max=float(g.zim.max()), sbl_min=float(g.zim.min()))
    S["iL"] = 1 / S.L; p = S.pivot_table(index="hr", columns="mo", values="iL", aggfunc="median"); lim = np.nanpercentile(np.abs(p.values), 95)
    _calor(d, p, "estabilidad.png", "1/L (m⁻¹): negativo inestable, positivo estable", "RdBu", vmin=-lim, vmax=lim)
    R.update(frac_estable=float((S.L > 0).mean() * 100))
    # validación: ciclo diurno y rosas de la estación más cercana con temperatura y viento
    if val_dir:
        from .validacion import leer_estaciones, fuente_txt
        est = leer_estaciones(val_dir); etq = "Observado " + fuente_txt(est).split(" ", 1)[1] if est else "Observado"
        for e in est:
            fT, fV = f"{val_dir}/pares_{e['codigo']}_T.csv", f"{val_dir}/pares_{e['codigo']}_VV.csv"
            if glob.glob(fT) and glob.glob(fV):
                fig, axs = plt.subplots(1, 2, figsize=(12, 4.2))
                for ax, (f, lab) in zip(axs, [(fT, "Temperatura (°C)"), (fV, "Velocidad del viento (m/s)")]):
                    j = pd.read_csv(f, index_col=0, parse_dates=True); gg = j.groupby(j.index.hour).mean()
                    ax.plot(gg.index, gg.o, "k-o", ms=3, label=etq); ax.plot(gg.index, gg.m, "-s", color="#2171b5", ms=3, label="WRF")
                    ax.set_xlabel("Hora local"); ax.set_ylabel(lab); ax.set_xticks(range(0, 24, 3)); ax.legend()
                fig.suptitle(f"{e['nombre']} – ciclo diurno medio {anio}"); plt.tight_layout(); _g(fig, d, "validacion_ciclo_diurno.png")
                fD = f"{val_dir}/pares_{e['codigo']}_DV.csv"
                if glob.glob(fD):
                    j = pd.read_csv(fD, index_col=0, parse_dates=True)
                    fig = plt.figure(figsize=(12, 4.4))
                    rosa(fig.add_subplot(131, projection="polar"), j.wso.values, j.o.values, f"{e['nombre']} – observado")
                    rosa(fig.add_subplot(132, projection="polar"), j.wsm.values, j.m.values, f"{e['nombre']} – WRF")
                    ax = fig.add_subplot(133, projection="polar"); rosa(ax, S.ws.values, S.wd.values, "Proyecto – WRF/AERMET", leyenda=True)
                    plt.tight_layout(); _g(fig, d, "validacion_rosas.png")
                R["estacion_figuras"] = e["nombre"]; break
        # sesgo mensual (WRF - observado) de velocidad del viento y temperatura en todas las estaciones
        if est:
            fig, axs = plt.subplots(1, 2, figsize=(13, 4.2)); hay = False
            for ax, v, lab in [(axs[0], "VV", "Sesgo velocidad del viento (m/s)"), (axs[1], "T", "Sesgo temperatura (°C)")]:
                for k, e in enumerate(est):
                    f = f"{val_dir}/pares_{e['codigo']}_{v}.csv"
                    if not glob.glob(f): continue
                    j = pd.read_csv(f, index_col=0, parse_dates=True); b = (j.m - j.o).groupby(j.index.month).mean()
                    ax.plot(b.index, b.values, "-o", ms=3, lw=2.5 if e["nombre"] == R.get("estacion_figuras") else 1, label=e["nombre"]); hay = True
                ax.axhline(0, color="k", lw=.8); ax.set_xticks(range(1, 13)); ax.set_xticklabels(MES); ax.set_ylabel(lab)
                if ax.get_legend_handles_labels()[0]: ax.legend(fontsize=7, ncol=2)
            plt.tight_layout()
            if hay: _g(fig, d, "validacion_sesgo_mensual.png")
            else: plt.close(fig)
    json.dump(R, open(f"{d}/resumen_meteorologia.json", "w"), indent=1, ensure_ascii=False)
    return R
