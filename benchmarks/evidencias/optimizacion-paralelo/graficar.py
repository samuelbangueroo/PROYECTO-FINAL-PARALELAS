"""Genera la comparación de procesamiento a partir de las medianas medidas."""
import csv
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter

base = Path(__file__).resolve().parent
with (base / "resumen.csv").open(encoding="utf-8", newline="") as archivo:
    filas = list(csv.DictReader(archivo))
plt.rcParams.update({"font.family": "monospace", "font.size": 11})
fig, ejes = plt.subplots(1, 2, figsize=(14.4, 6.5))
fig.suptitle("Benchmark de Telemetría", fontsize=22, y=.97)
for eje, version, titulo in zip(ejes, ("anterior", "nuevo"),
                               ("Procesamiento antes de optimizar", "Procesamiento optimizado")):
    for modo, workers, color in (("secuencial", 1, "#2862df"),
                                 ("paralelo", 2, "#df5b10"),
                                 ("paralelo", 4, "#09936f")):
        datos = [f for f in filas if f["version"] == version and f["modo"] == modo
                 and int(f["workers"]) == workers]
        eje.plot(range(len(datos)), [float(f["mediana_ms"]) for f in datos],
                 marker="o", color=color, linewidth=2, markersize=5,
                 label=f"{modo} / {workers}")
    eje.set_title(titulo, loc="left", fontsize=14, pad=32)
    eje.text(0, 1.04, "Mediana (ms)", transform=eje.transAxes, fontsize=9)
    eje.set_xticks(range(3), ["5.000", "25.000", "30.000"])
    eje.set_xlabel("Lecturas por lote", labelpad=12)
    eje.set_ylim(bottom=0)
    eje.yaxis.set_major_formatter(FuncFormatter(lambda x, _: f"{x:g}"))
    eje.grid(axis="y", alpha=.12)
    eje.spines[["top", "right"]].set_visible(False)
    eje.tick_params(length=0)
fig.legend(*ejes[0].get_legend_handles_labels(), loc="lower center", ncol=3,
           frameon=False, bbox_to_anchor=(.5, .02), columnspacing=6)
fig.subplots_adjust(left=.07, right=.97, top=.73, bottom=.20, wspace=.25)
fig.savefig(base / "benchmark-telemetria.png", dpi=160, facecolor="white")
