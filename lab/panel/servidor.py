"""Servidor HTTP del panel (sólo biblioteca estándar: funciona en cualquier PC con Python).

Rutas:
  GET  /                      página del panel          GET /plotly.js   Plotly sin internet
  GET  /api/estado            estado general (la página lo consulta cada ~0.7 s)
  GET  /api/ultima            última captura (para gráficas)   GET /api/serie, /api/escaneo, /api/datos
  POST /api/<acción>          acciones (JSON en el cuerpo)
  GET  /reporte               reporte HTML generado            GET /descargas/<zip>
"""
import json
import mimetypes
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from .nucleo import CARPETA_EXPORTES, Ocupado, limpio

WEB = Path(__file__).resolve().parent / "web"
_PLOTLY = {}


def plotly_js():
    if "js" not in _PLOTLY:
        try:
            from plotly.offline import get_plotlyjs
            _PLOTLY["js"] = get_plotlyjs().encode()
        except Exception:
            _PLOTLY["js"] = None
    return _PLOTLY["js"]


def crear_manejador(panel):
    P = panel

    acciones = {
        "modo": lambda d: P.elegir_modo(d["modo"]),
        "salir_modo": lambda d: P.cerrar_modo(),
        "buscar": lambda d: P.buscar_dispositivos(),
        "cancelar": lambda d: P.cancelar(),
        "monitor": lambda d: P.iniciar_monitor() if d.get("encender", True) else P.cancelar(),
        "tx/encender": lambda d: P.tx_encender(True),
        "tx/apagar": lambda d: P.tx_encender(False),
        "ganancia": lambda d: P.fijar_ganancia(d["lado"], d["valor"]),
        "config": lambda d: P.guardar_config(d),
        "bloqueo": lambda d: P.bloquear(bool(d.get("bloquear"))),
        "sim": lambda d: P.fijar_sim(d),
        "remoto/url": lambda d: P.fijar_remoto(d.get("url", "")),
        "remoto/accion": lambda d: P.remoto_accion(d["accion"], d.get("datos")),
        "serie/crear": lambda d: P.crear_serie(d),
        "serie/borrar": lambda d: P.borrar_serie(),
        "serie/medir": lambda d: P.medir(d.get("id"), todos=bool(d.get("todos"))),
        "serie/saltar": lambda d: P.saltar_punto(d.get("id")),
        "escaneo": lambda d: P.escanear(d.get("inicio", 2400), d.get("fin", 2483.5)),
        "datos/borrar": lambda d: P.borrar_datos(d.get("rutas", [])),
        "reporte": lambda d: P.generar_reporte(latex=d.get("latex", True)),
        "exportar": lambda d: P.exportar(d.get("tipo", "resultados")),
    }

    class Manejador(BaseHTTPRequestHandler):
        server_version = "PanelLab03/1.0"

        def log_message(self, fmt, *args):          # silencio: la consola queda para avisos
            pass

        # ---------- respuestas
        def _enviar(self, codigo, cuerpo, tipo="application/json; charset=utf-8", extra=None):
            if isinstance(cuerpo, str):
                cuerpo = cuerpo.encode("utf-8")
            self.send_response(codigo)
            self.send_header("Content-Type", tipo)
            self.send_header("Content-Length", str(len(cuerpo)))
            self.send_header("Cache-Control", "no-store")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(cuerpo)

        def _json(self, obj, codigo=200):
            self._enviar(codigo, json.dumps(limpio(obj), ensure_ascii=False))

        def _archivo(self, ruta, tipo=None, descarga=False):
            ruta = Path(ruta)
            if not ruta.is_file():
                return self._json({"error": "No encontrado"}, 404)
            tipo = tipo or mimetypes.guess_type(ruta.name)[0] or "application/octet-stream"
            if tipo.startswith("text/") or tipo.endswith("javascript"):
                tipo += "; charset=utf-8"
            extra = {"Content-Disposition": f'attachment; filename="{ruta.name}"'} if descarga else None
            self._enviar(200, ruta.read_bytes(), tipo, extra)

        # ---------- GET
        def do_GET(self):
            u = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            ruta = u.path
            try:
                if ruta in ("/", "/index.html"):
                    return self._archivo(WEB / "index.html", "text/html")
                if ruta.startswith("/static/"):
                    f = (WEB / unquote(ruta[len("/static/"):])).resolve()
                    if WEB not in f.parents:
                        return self._json({"error": "No permitido"}, 403)
                    return self._archivo(f)
                if ruta == "/plotly.js":
                    js = plotly_js()
                    if js is None:
                        return self._json({"error": "plotly no instalado"}, 404)
                    return self._enviar(200, js, "application/javascript; charset=utf-8",
                                        {"Cache-Control": "max-age=86400"})
                if ruta == "/api/estado":
                    return self._json(P.estado(int(q.get("log_desde", 0))))
                if ruta == "/api/senal":
                    return self._json(P.senal())
                if ruta == "/api/ultima":
                    return self._json(dict(ver=P.ver_ultima, captura=P.ultima))
                if ruta == "/api/serie":
                    return self._json(P.serie())
                if ruta == "/api/escaneo":
                    return self._json(dict(ver=P.ver_escaneo, escaneo=P.escaneo))
                if ruta == "/api/datos":
                    if not P.modo:
                        return self._json({"error": "Elija un modo primero"}, 400)
                    return self._json(P.listar_datos())
                if ruta == "/api/datos/ver":
                    return self._json(P.ver_captura(q["ruta"]))
                if ruta == "/reporte":
                    if not P.modo:
                        return self._json({"error": "Elija un modo primero"}, 400)
                    return self._archivo(P.ruta_reporte(), "text/html")
                if ruta.startswith("/descargas/"):
                    nombre = Path(unquote(ruta[len("/descargas/"):])).name
                    return self._archivo(CARPETA_EXPORTES / nombre, "application/zip", descarga=True)
                return self._json({"error": "No encontrado"}, 404)
            except (ValueError, KeyError) as e:
                return self._json({"error": str(e)}, 400)
            except (ConnectionAbortedError, BrokenPipeError, ConnectionResetError):
                pass
            except Exception as e:
                traceback.print_exc()
                return self._json({"error": f"Error interno: {e}"}, 500)

        # ---------- POST
        def do_POST(self):
            ruta = urlparse(self.path).path
            if not ruta.startswith("/api/"):
                return self._json({"error": "No encontrado"}, 404)
            accion = ruta[len("/api/"):]
            try:
                n = int(self.headers.get("Content-Length") or 0)
                datos = json.loads(self.rfile.read(n).decode("utf-8")) if n else {}
                if accion not in acciones:
                    return self._json({"error": f"Acción desconocida: {accion}"}, 404)
                r = acciones[accion](datos)
                return self._json({"ok": True, "resultado": r})
            except Ocupado as e:
                return self._json({"error": str(e)}, 409)
            except (ValueError, KeyError, TypeError) as e:
                return self._json({"error": str(e) if not isinstance(e, KeyError) else f"Falta el campo {e}"}, 400)
            except (ConnectionAbortedError, BrokenPipeError, ConnectionResetError):
                pass
            except Exception as e:
                traceback.print_exc()
                return self._json({"error": f"Error interno: {e}"}, 500)

    return Manejador


def servir(panel, host, puerto):
    srv = ThreadingHTTPServer((host, puerto), crear_manejador(panel))
    srv.daemon_threads = True
    return srv
