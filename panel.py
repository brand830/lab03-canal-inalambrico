"""Panel web del laboratorio: Transmisión, Recepción y sus versiones simuladas desde el navegador.

    python panel.py                  # abre http://localhost:8000 en el navegador
    python panel.py --red            # también accesible desde otras PCs / el celular (misma red)
    python panel.py --modo rx_sim    # arranca directamente en un modo (tx, rx, lazo, tx_sim, rx_sim)
    python panel.py --puerto 8080 --no-abrir

En la PC del TX usar --red para que el panel RX pueda controlarlo a distancia.
Con el Python de radioconda se usan los USRP; con cualquier otro Python, sólo la simulación.
Los scripts (rx.py, tx.py, reporte.py, ...) siguen funcionando igual.
"""
import argparse
import threading
import webbrowser

from lab.config import consola_utf8
from lab.panel.nucleo import ALIAS_MODO, MODOS, Panel, ips_locales
from lab.panel.servidor import servir


def main():
    consola_utf8()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--puerto", type=int, default=8000)
    ap.add_argument("--red", action="store_true", help="escuchar en todas las interfaces (otras PCs / celular)")
    ap.add_argument("--modo", choices=list(MODOS) + list(ALIAS_MODO), default=None)
    ap.add_argument("--no-abrir", action="store_true", help="no abrir el navegador")
    ap.add_argument("--config", default=None)
    a = ap.parse_args()

    panel = Panel(a.config, red=a.red, puerto=a.puerto)
    host = "0.0.0.0" if a.red else "127.0.0.1"
    try:
        srv = servir(panel, host, a.puerto)
    except OSError as e:
        raise SystemExit(f"No se pudo usar el puerto {a.puerto} ({e}). ¿Ya hay un panel abierto? Pruebe --puerto 8001")

    url = f"http://localhost:{a.puerto}"
    print(f"Panel LAB 03 en {url}")
    if a.red:
        for ip in ips_locales():
            print(f"   desde otra PC / celular: http://{ip}:{a.puerto}")
        print("   (si no conecta: permitir Python en el Firewall de Windows)")
    print(f"UHD: {panel.uhd_version if panel.uhd_ok else 'no (sólo simulación)'}  |  Ctrl+C para salir")
    if a.modo:
        panel.elegir_modo(a.modo)            # (sin buscar USRP en paralelo mientras se abre uno)
    elif panel.uhd_ok:
        panel.buscar_dispositivos()
    if not a.no_abrir:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever(poll_interval=0.3)
    except KeyboardInterrupt:
        print("\nCerrando ...")
    finally:
        panel.cerrar_modo()
        srv.server_close()


if __name__ == "__main__":
    main()
