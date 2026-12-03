"""Graficar resultados completos; matplotlib es una dependencia opcional."""

import argparse
import csv
import json
from pathlib import Path
import sys


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--carpeta", required=True, type=Path)
    args = cli.parse_args(argv)
    estado = json.loads((args.carpeta / "estado.json").read_text(encoding="utf-8"))
    if estado["estado"] != "COMPLETADO":
        cli.error("Solo se grafican ejecuciones completas, no pendientes.")
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("Instala la dependencia opcional: python -m pip install matplotlib", file=sys.stderr)
        return 2
    with (args.carpeta / "resumen.csv").open(encoding="utf-8", newline="") as archivo:
        filas = list(csv.DictReader(archivo))
    plt.rcParams.update({"font.family": "monospace", "font.size": 10})
    fig, axes = plt.subplots(1, 2, figsize=(14.4, 6.5))
    cantidades = sorted({int(f["cantidad"]) for f in filas})
    posiciones = {cantidad: i for i, cantidad in enumerate(cantidades)}
    colores = {("secuencial", 1): "#2862df", ("paralelo", 2): "#df5b10",
               ("paralelo", 4): "#09936f"}
    configuraciones = sorted({(f["modo"], int(f["workers"])) for f in filas},
                             key=lambda c: (c[0] != "secuencial", c[1]))
    for modo, workers in configuraciones:
        grupo = sorted(
            (f for f in filas if f["modo"] == modo and int(f["workers"]) == workers),
            key=lambda f: int(f["cantidad"]),
        )
        for ax, campo in zip(axes, ("http_mediana_ms", "procesamiento_mediana_ms")):
            ax.plot([posiciones[int(f["cantidad"])] for f in grupo],
                    [float(f[campo]) for f in grupo], marker="o",
                    color=colores.get((modo, workers)), linewidth=2, markersize=5,
                    label=f"{modo} / {workers}")
    for ax, titulo in zip(axes, ("Tiempo total de la petición", "Etapa de procesamiento")):
        ax.set_title(titulo, loc="left", fontsize=14, pad=32)
        ax.text(0, 1.04, "Mediana (ms)", transform=ax.transAxes, fontsize=9)
        ax.set_xticks(range(len(cantidades)),
                      [f"{n:,}".replace(",", ".") for n in cantidades])
        ax.set_xlabel("Lecturas por lote", labelpad=12)
        ax.set_ylim(bottom=0)
        ax.grid(axis="y", alpha=0.12)
        ax.spines[["top", "right"]].set_visible(False)
        ax.tick_params(length=0)
    fig.suptitle("Benchmark de Telemetría", fontsize=22, y=0.97)
    fig.legend(*axes[0].get_legend_handles_labels(), loc="lower center", ncol=3,
               frameon=False, bbox_to_anchor=(0.5, 0.04), columnspacing=6)
    fig.subplots_adjust(left=0.06, right=0.97, top=0.73, bottom=0.21, wspace=0.25)
    fig.savefig(args.carpeta / "comparacion.png", dpi=160, facecolor="white")
    plt.close(fig)
    print(args.carpeta / "comparacion.png")
    return 0


if __name__ == "__main__":
    sys.exit(main())
