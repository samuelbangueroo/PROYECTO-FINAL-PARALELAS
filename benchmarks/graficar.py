"""Graficar resultados completos; matplotlib es una dependencia opcional."""

import argparse
import csv
import json
from pathlib import Path
import sys


def generar_tabla(plt, filas, cantidades, configuraciones, carpeta):
    por_configuracion = {
        (int(f["cantidad"]), f["modo"], int(f["workers"])): float(f["http_mediana_ms"])
        for f in filas
    }
    columnas = ["Lecturas"] + [
        "Secuencial" if modo == "secuencial" else f"Paralelo / {workers}"
        for modo, workers in configuraciones
    ]
    datos = []
    for cantidad in cantidades:
        fila = [f"{cantidad:,}".replace(",", ".")]
        for modo, workers in configuraciones:
            valor = por_configuracion.get((cantidad, modo, workers))
            fila.append("N/D" if valor is None else
                        f"{valor:,.2f}".replace(",", "_").replace(".", ",").replace("_", "."))
        datos.append(fila)
    fig, ax = plt.subplots(figsize=(max(9, len(columnas) * 2.75), max(4.8, len(datos) * .45 + 2)))
    ax.axis("off")
    fig.suptitle("Benchmark de Telemetría", fontsize=23, weight="bold", y=.95, color="#172033")
    fig.text(.5, .83, "Tiempo total de la petición · Medianas en milisegundos",
             ha="center", fontsize=13, color="#526077")
    tabla = ax.table(cellText=datos, colLabels=columnas, cellLoc="center", bbox=[0, 0, 1, .96])
    tabla.auto_set_font_size(False)
    tabla.set_fontsize(13)
    for (i, j), celda in tabla.get_celld().items():
        celda.set_edgecolor("#cbd5e1")
        celda.set_linewidth(1)
        celda.set_facecolor("#172033" if i == 0 else ("#edf2f8" if i % 2 else "white"))
        celda.set_text_props(color="white" if i == 0 else "#172033",
                             weight="bold" if i == 0 or j == 0 else "normal")
    fig.subplots_adjust(left=.04, right=.96, top=.74, bottom=.08)
    fig.savefig(carpeta / "tabla-tiempo-total.png", dpi=180, facecolor="white")
    plt.close(fig)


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
    fig, ax = plt.subplots(figsize=(12, 6.5))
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
        ax.plot([posiciones[int(f["cantidad"])] for f in grupo],
                [float(f["http_mediana_ms"]) for f in grupo], marker="o",
                color=colores.get((modo, workers)), linewidth=2, markersize=5,
                label=f"{modo} / {workers}")
    ax.set_title("Tiempo total de la petición", loc="left", fontsize=14, pad=32)
    ax.text(0, 1.04, "Mediana (ms)", transform=ax.transAxes, fontsize=9)
    ax.set_xticks(range(len(cantidades)),
                  [f"{n:,}".replace(",", ".") for n in cantidades])
    ax.set_xlabel("Lecturas por lote", labelpad=12)
    ax.set_ylim(bottom=0)
    ax.grid(axis="y", alpha=0.12)
    ax.spines[["top", "right"]].set_visible(False)
    ax.tick_params(length=0)
    fig.suptitle("Benchmark de Telemetría", fontsize=22, y=0.97)
    fig.legend(*ax.get_legend_handles_labels(), loc="lower center", ncol=3,
               frameon=False, bbox_to_anchor=(0.5, 0.04), columnspacing=6)
    fig.subplots_adjust(left=0.09, right=0.97, top=0.75, bottom=0.21)
    fig.savefig(args.carpeta / "comparacion.png", dpi=160, facecolor="white")
    plt.close(fig)
    generar_tabla(plt, filas, cantidades, configuraciones, args.carpeta)
    print(args.carpeta / "comparacion.png")
    print(args.carpeta / "tabla-tiempo-total.png")
    return 0


if __name__ == "__main__":
    sys.exit(main())
