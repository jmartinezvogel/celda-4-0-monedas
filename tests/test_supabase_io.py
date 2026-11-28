"""Prueba la lectura paginada de Supabase y el tablero completo contra un servidor falso tipo PostgREST.

El servidor falso se comporta como Supabase: regresa como maximo MAX_ROWS filas por consulta,
respeta limit/offset y order=id.asc, y exige el encabezado apikey."""
import json, os, sys, threading
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse, parse_qs

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(AQUI, "..", "dashboard"))
from supabase_io import leer_supabase


def filas_falsas(n):
    t0 = datetime(2026, 11, 28, 4, 58, 5, 658000, tzinfo=timezone.utc)
    filas = []
    for i in range(n):
        lote = f"lote_{i // 30:03d}"
        ts = t0 + timedelta(seconds=10.6 * i)
        # como Supabase: sin ceros de sobra en microsegundos y, a veces, sin fraccion
        texto = ts.isoformat() if ts.microsecond else ts.replace(microsecond=0).isoformat()
        filas.append({"id": i + 1, "ts": texto, "lote": lote, "pieza": i % 30 + 1, "diametro_mm": 24.0 + (i % 7 - 3) * 0.03,
                      "lsl_mm": 23.85, "usl_mm": 24.15, "resultado": 1, "coincide_limites": True})
    return filas


def servidor(filas, max_rows):
    llamadas = []

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.headers.get("apikey") != "llave-de-prueba":
                self.send_response(401); self.end_headers(); return
            q = parse_qs(urlparse(self.path).query)
            assert q["order"] == ["id.asc"] and q["select"] == ["*"]
            limit = min(int(q.get("limit", [max_rows])[0]), max_rows)
            offset = int(q.get("offset", ["0"])[0])
            llamadas.append((offset, limit))
            cuerpo = json.dumps(filas[offset:offset + limit]).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers()
            self.wfile.write(cuerpo)

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}", llamadas


def test_pagina_mas_de_1000_filas():
    filas = filas_falsas(2345)
    srv, url, llamadas = servidor(filas, max_rows=1000)
    leidas = leer_supabase(url, "llave-de-prueba")
    srv.shutdown()
    assert len(leidas) == 2345 and [f["id"] for f in leidas] == list(range(1, 2346))
    assert [o for o, _ in llamadas] == [0, 1000, 2000, 2345]   # 3 paginas con datos + 1 vacia


def test_servidor_con_maximo_menor_que_la_pagina():
    filas = filas_falsas(1234)
    srv, url, _ = servidor(filas, max_rows=500)
    leidas = leer_supabase(url, "llave-de-prueba", pagina=1000)
    srv.shutdown()
    assert len(leidas) == 1234 and len({f["id"] for f in leidas}) == 1234


def test_tabla_vacia():
    srv, url, _ = servidor([], max_rows=1000)
    assert leer_supabase(url, "llave-de-prueba") == []
    srv.shutdown()


def test_tablero_completo_con_1200_filas():
    from streamlit.testing.v1 import AppTest
    filas = filas_falsas(1200)          # 40 lotes de 30 piezas: antes del arreglo los ultimos 6 no aparecian
    srv, url, _ = servidor(filas, max_rows=1000)
    os.environ.pop("DATA_CSV", None)
    at = AppTest.from_file(os.path.join(AQUI, "..", "dashboard", "app.py"), default_timeout=60)
    at.secrets["supabase_url"] = url
    at.secrets["supabase_secret_key"] = "llave-de-prueba"
    at.run()
    srv.shutdown()
    assert not at.exception, at.exception
    opciones = at.sidebar.selectbox[0].options
    assert len(opciones) == 40 and at.sidebar.selectbox[0].value == "lote_039", (len(opciones), at.sidebar.selectbox[0].value)
    assert [m.value for m in at.metric][0] == "30"


if __name__ == "__main__":
    for nombre, fn in list(globals().items()):
        if nombre.startswith("test_"):
            fn(); print("OK ", nombre)
