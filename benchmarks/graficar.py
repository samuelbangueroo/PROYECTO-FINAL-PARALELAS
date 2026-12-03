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
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.5))
    for modo, workers in sorted({(f["modo"], int(f["workers"])) for f in filas}):
        grupo = sorted(
            (f for f in filas if f["modo"] == modo and int(f["workers"]) == workers),
            key=lambda f: int(f["cantidad"]),
        )
        for ax, campo in zip(axes, ("http_mediana_ms", "procesamiento_mediana_ms")):
            ax.plot([int(f["cantidad"]) for f in grupo],
                    [float(f[campo]) for f in grupo], marker="o",
                    label=f"{modo}, {workers} worker(s)")
    for ax, titulo in zip(axes, ("Tiempo total de la petición", "Tiempo de procesamiento (sin E/S)")):
        ax.set(title=titulo, xlabel="Lecturas por lote", ylabel="Mediana (ms)")
        ax.grid(alpha=0.25)
        ax.legend()
    fig.suptitle("Telemetría: comparación secuencial y paralela")
    fig.tight_layout()
    fig.savefig(args.carpeta / "comparacion.png", dpi=180)
    plt.close(fig)
    print(args.carpeta / "comparacion.png")
    return 0


if __name__ == "__main__":
    sys.exit(main())
