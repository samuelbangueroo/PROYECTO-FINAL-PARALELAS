"""En Windows, comprobar los workers con procesos spawn reales.

Producción usa forkserver en Linux. Esta adaptación solo afecta a pytest:
Windows no ofrece forkserver y spawn también aísla memoria y serializa entradas.
No sustituye la comprobación del arranque de contenedores Linux.
"""

import multiprocessing
import sys

import pytest


@pytest.fixture(autouse=True)
def procesos_reales_en_windows(monkeypatch):
    if sys.platform == "win32":
        contexto_original = multiprocessing.get_context

        def contexto_de_prueba(metodo=None):
            return contexto_original("spawn" if metodo == "forkserver" else metodo)

        monkeypatch.setattr(multiprocessing, "get_context", contexto_de_prueba)
