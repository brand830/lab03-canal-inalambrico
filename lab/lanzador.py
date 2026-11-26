"""Lanzador del panel: elige el Python (UHD) y reinicia el panel si el USRP pide otra versión de UHD.

    python -m lab.lanzador [opciones de panel.py]      # lo usa iniciar_panel.bat
    python -m lab.lanzador --uhd 4.8 ...               # forzar el primer intento con un UHD

Sólo biblioteca estándar: funciona con cualquier Python. El panel termina con el código 75 cuando el USRP
elegido necesita otro UHD; el lanzador lo vuelve a abrir con ese Python, en el mismo grupo y puerto
(la página del navegador se reconecta sola).
"""
import json
import os
import subprocess
import sys

from . import uhd_auto


def _sin(args, opcion, con_valor):
    out, i = [], 0
    while i < len(args):
        if args[i] == opcion:
            i += 2 if con_valor else 1
            continue
        out.append(args[i])
        i += 1
    return out


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = sys.argv[1:]
    forzar = args[args.index("--uhd") + 1] if "--uhd" in args[:-1] else None
    args = _sin(args, "--uhd", True)

    print("Buscando las versiones de UHD instaladas en esta PC ...", flush=True)
    lista = uhd_auto.candidatos()
    for py, v in lista:
        print(f"  UHD {v:10s} {py}")
    if lista:
        py, ver = next(((p, v) for p, v in lista if forzar and v.startswith(forzar)), lista[0])
    else:
        py, ver = sys.executable, "ninguno"
        print("  Ningún Python con UHD: sólo estará disponible la simulación.")

    env = dict(os.environ, LAB03_LANZADOR="1", LAB03_UHD_LISTA=json.dumps(lista))
    try:
        uhd_auto.REINICIO.unlink()
    except FileNotFoundError:
        pass
    while True:
        print(f"\nIniciando el panel con UHD {ver}  ({py})\n", flush=True)
        try:
            rc = subprocess.call([py, str(uhd_auto.RAIZ / "panel.py")] + args, env=env, cwd=str(uhd_auto.RAIZ))
        except KeyboardInterrupt:
            return 0
        if rc != uhd_auto.CODIGO_REINICIO:
            return rc
        try:
            d = json.loads(uhd_auto.REINICIO.read_text(encoding="utf-8"))
            uhd_auto.REINICIO.unlink()
        except Exception:
            return rc
        py, ver = d["python"], d.get("uhd", "?")
        print(f"\n>>> {d.get('motivo', '')}\n>>> Reiniciando el panel con UHD {ver} ...", flush=True)
        args = _sin(_sin(args, "--modo", True), "--no-abrir", False) + ["--modo", d["modo"], "--no-abrir"]


if __name__ == "__main__":
    sys.exit(main())
