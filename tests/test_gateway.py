"""Pruebas del gateway con simuladores de Cognex, URSim y Supabase (sin hardware)."""
import json, os, socket, sys, tempfile, threading, time
from http.server import BaseHTTPRequestHandler, HTTPServer

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "gateway"))
import gateway as G

G.log = lambda m: None  # silencio en pruebas


# ---------- Supabase simulada ----------
class FakeSupa(BaseHTTPRequestHandler):
    filas, caido, headers_vistos = [], False, []
    def do_POST(self):
        cuerpo = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FakeSupa.headers_vistos.append(dict(self.headers))
        if FakeSupa.caido:
            self.send_response(503); self.end_headers(); return
        FakeSupa.filas.extend(cuerpo); self.send_response(201); self.end_headers()
    def log_message(self, *a): pass


def levantar_supa():
    srv = HTTPServer(("127.0.0.1", 0), FakeSupa)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{srv.server_port}"


# ---------- Cognex simulada: Native Mode + push TCPDevice ----------
def cognex_native(port, valores, puerto_gw, limites=(23.85, 24.15), respuesta_trigger="1"):
    it = iter(valores)
    srv = socket.create_server(("127.0.0.1", port))
    def run():
        c, _ = srv.accept(); f = c.makefile("rwb")
        tx = lambda t: (f.write(t.encode()), f.flush())
        tx("Welcome to In-Sight(tm) Emulator\r\nUser: "); f.readline()
        tx("Password: "); f.readline(); tx("User Logged In\r\n")
        push = socket.create_connection(("127.0.0.1", puerto_gw))  # TCPDevice cliente
        for l in f:
            if l.strip().upper() == b"SE8":
                tx(respuesta_trigger + "\r\n")
                if respuesta_trigger == "1":
                    v = next(it); ok = int(limites[0] <= v <= limites[1])
                    push.sendall(f"{v:.3f},{ok}\r\n".encode())
    threading.Thread(target=run, daemon=True).start()


def libre():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def cfg_base(url, csvp, **extra):
    c = json.load(open(os.path.join(os.path.dirname(__file__), "..", "gateway", "config.example.json")))
    c.update(ur_port=libre(), cognex_result_port=libre(), cognex_telnet_port=libre(),
             supabase_url=url, supabase_key="llave_prueba", csv_respaldo=csvp, result_timeout_s=3, trigger_mode="native", esperar_marcador_inicio=False)
    c.update(extra); return c


def ur_cliente(port, n):
    s = socket.create_connection(("127.0.0.1", port)); f = s.makefile("rwb"); out = []
    for k in range(1, n + 1):
        f.write(f"LISTO,{k}\n".encode()); f.flush(); out.append(f.readline().decode().strip())
    s.close(); return out


def arrancar(cfg):
    gw = G.Gateway(cfg); gw.iniciar(); time.sleep(0.4); return gw


# ================= PRUEBAS =================
def test_parser():
    assert G.parsear_resultado("28.012,1\r") == (28.012, 1)
    assert G.parsear_resultado("27.9;0") == (27.9, 0)
    assert G.parsear_resultado("28.1") == (28.1, None)
    try: G.parsear_resultado("   "); assert False
    except ValueError: pass


def test_30_ciclos_native():
    FakeSupa.filas.clear(); FakeSupa.caido = False
    url, tmp = levantar_supa(), tempfile.mkdtemp()
    vals = [24.0 + 0.01 * ((i * 7) % 11 - 5) for i in range(28)] + [23.70, 24.30]
    cfg = cfg_base(url, os.path.join(tmp, "r.csv"))
    gw = G.Gateway(cfg); gw._srv_c, gw._srv_u = gw.abrir_puertos(); threading.Thread(target=gw.escuchar_cognex, args=(gw._srv_c,), daemon=True).start(); time.sleep(0.3)
    cognex_native(cfg["cognex_telnet_port"], vals, cfg["cognex_result_port"])
    threading.Thread(target=gw.escuchar_ur, args=(gw._srv_u,), daemon=True).start(); time.sleep(0.3)
    resp = ur_cliente(cfg["ur_port"], 30)
    assert resp[:28] == ["(1)"] * 28 and resp[28:] == ["(0)", "(0)"], resp
    assert len(FakeSupa.filas) == 30 and FakeSupa.filas[-1]["pieza"] == 30
    assert all(f["coincide_limites"] for f in FakeSupa.filas)
    assert {k.lower(): v for k, v in FakeSupa.headers_vistos[-1].items()}["apikey"] == "llave_prueba"
    assert sum(1 for _ in open(cfg["csv_respaldo"])) == 31  # encabezado + 30
    gw.detener.set()


def test_nube_caida_y_recupera():
    FakeSupa.filas.clear(); FakeSupa.caido = True
    url, tmp = levantar_supa(), tempfile.mkdtemp()
    db = G.Supabase(url, "k", os.path.join(tmp, "r.csv"))
    assert db.guardar({"pieza": 1}) is False and len(db.pendientes) == 1
    assert db.guardar({"pieza": 2}) is False and len(db.pendientes) == 2
    FakeSupa.caido = False
    assert db.guardar({"pieza": 3}) is True and db.pendientes == []
    assert [f["pieza"] for f in FakeSupa.filas] == [1, 2, 3]  # nada se perdio


def test_timeout_cognex_responde_9():
    FakeSupa.filas.clear(); FakeSupa.caido = False
    url, tmp = levantar_supa(), tempfile.mkdtemp()
    cfg = cfg_base(url, os.path.join(tmp, "r.csv"), trigger_mode="none", result_timeout_s=1)
    gw = arrancar(cfg)
    assert ur_cliente(cfg["ur_port"], 1) == ["(9)"] and FakeSupa.filas == []
    gw.detener.set()


def test_modo_playback_sin_trigger():
    """Si el emulador no acepta el trigger por red, la Cognex corre sola y el gateway toma el siguiente resultado."""
    FakeSupa.filas.clear(); FakeSupa.caido = False
    url, tmp = levantar_supa(), tempfile.mkdtemp()
    cfg = cfg_base(url, os.path.join(tmp, "r.csv"), trigger_mode="none")
    gw = arrancar(cfg)
    def cognex_sola():
        time.sleep(0.5); s = socket.create_connection(("127.0.0.1", cfg["cognex_result_port"]))
        for v in (24.01, 23.5):
            s.sendall(f"{v},{int(23.85 <= v <= 24.15)}\r\n".encode()); time.sleep(0.6)
    threading.Thread(target=cognex_sola, daemon=True).start()
    assert ur_cliente(cfg["ur_port"], 2) == ["(1)", "(0)"]
    gw.detener.set()


def test_playback_fila_en_orden():
    """Con el robot ya conectado, la Cognex manda 3 resultados ANTES de que el robot pregunte:
    se procesan en orden, sin perder ninguno."""
    FakeSupa.filas.clear(); FakeSupa.caido = False
    url, tmp = levantar_supa(), tempfile.mkdtemp()
    cfg = cfg_base(url, os.path.join(tmp, "r.csv"), trigger_mode="none")
    gw = arrancar(cfg)
    ur = socket.create_connection(("127.0.0.1", cfg["ur_port"])); f = ur.makefile("rwb"); time.sleep(0.3)
    s = socket.create_connection(("127.0.0.1", cfg["cognex_result_port"]))
    for v in (24.01, 23.70, 24.05):
        s.sendall(f"{v},{int(23.85 <= v <= 24.15)}\r\n".encode())
    time.sleep(0.5)
    out = []
    for k in (1, 2, 3):
        f.write(f"LISTO,{k}\n".encode()); f.flush(); out.append(f.readline().decode().strip())
    assert out == ["(1)", "(0)", "(1)"]
    assert [x["diametro_mm"] for x in FakeSupa.filas] == [24.01, 23.70, 24.05]
    ts = [x["ts"] for x in FakeSupa.filas]; assert ts == sorted(ts)
    gw.detener.set()


def test_resultado_viejo_antes_del_robot_se_descarta():
    """Caso real del emulador: al reconectarse, la Cognex reenvia la ultima imagen que tenia en memoria.
    Ese dato llega ANTES de que el robot se conecte y no debe tomarse como la pieza 1."""
    FakeSupa.filas.clear(); FakeSupa.caido = False
    url, tmp = levantar_supa(), tempfile.mkdtemp()
    cfg = cfg_base(url, os.path.join(tmp, "r.csv"), trigger_mode="none")
    gw = arrancar(cfg)
    s = socket.create_connection(("127.0.0.1", cfg["cognex_result_port"]))
    s.sendall(b"23.9551,1\r\n"); time.sleep(0.4)          # dato viejo
    def cognex_lote():
        time.sleep(0.8)
        for v in (24.0652, 24.0324, 23.695):
            s.sendall(f"{v},{int(23.85 <= v <= 24.15)}\r\n".encode()); time.sleep(0.3)
    threading.Thread(target=cognex_lote, daemon=True).start()
    assert ur_cliente(cfg["ur_port"], 3) == ["(1)", "(1)", "(0)"]
    assert [x["diametro_mm"] for x in FakeSupa.filas] == [24.0652, 24.0324, 23.695]
    gw.detener.set()


def test_marcador_inicio_filtra_datos_viejos():
    """Caso real del playback: al dar Play el emulador reenvia 2 datos viejos, luego la imagen de calibracion
    manda INICIO y despues vienen las monedas en orden. El robot ya esta esperando la pieza 1."""
    FakeSupa.filas.clear(); FakeSupa.caido = False
    url, tmp = levantar_supa(), tempfile.mkdtemp()
    cfg = cfg_base(url, os.path.join(tmp, "r.csv"), trigger_mode="none", esperar_marcador_inicio=True)
    gw = arrancar(cfg)
    def cognex_play():
        time.sleep(0.6); s = socket.create_connection(("127.0.0.1", cfg["cognex_result_port"]))
        for linea in ("23.916,1", "23.990,1", "INICIO", "24.0652,1", "24.0324,1", "23.695,0"):
            s.sendall(f"{linea}\r\n".encode()); time.sleep(0.2)
    threading.Thread(target=cognex_play, daemon=True).start()
    assert ur_cliente(cfg["ur_port"], 3) == ["(1)", "(1)", "(0)"]
    assert [x["diametro_mm"] for x in FakeSupa.filas] == [24.0652, 24.0324, 23.695]
    gw.detener.set()


def test_cognex_formato_real():
    """Formato que manda el job: Concatenate(G12, ",", A20) -> '24.0652,1' o '23.695,0.000'."""
    assert G.parsear_resultado("24.0652,1") == (24.0652, 1)
    assert G.parsear_resultado("23.695,0.000") == (23.695, 0)


def test_trigger_rechazado_responde_9():
    FakeSupa.filas.clear()
    url, tmp = levantar_supa(), tempfile.mkdtemp()
    cfg = cfg_base(url, os.path.join(tmp, "r.csv"))
    gw = G.Gateway(cfg); gw._srv_c, gw._srv_u = gw.abrir_puertos(); threading.Thread(target=gw.escuchar_cognex, args=(gw._srv_c,), daemon=True).start(); time.sleep(0.3)
    cognex_native(cfg["cognex_telnet_port"], [24.0], cfg["cognex_result_port"], respuesta_trigger="0")
    threading.Thread(target=gw.escuchar_ur, args=(gw._srv_u,), daemon=True).start(); time.sleep(0.3)
    assert ur_cliente(cfg["ur_port"], 1) == ["(9)"]
    gw.detener.set()


def test_puerto_ocupado_falla_claro():
    url, tmp = levantar_supa(), tempfile.mkdtemp()
    cfg = cfg_base(url, os.path.join(tmp, "r.csv"), trigger_mode="none")
    gw1 = arrancar(cfg)
    try:
        G.Gateway(cfg).iniciar(); assert False, "debio fallar"
    except SystemExit as e:
        assert "ocupado" in str(e)
    gw1.detener.set()


def test_lote_video_unico():
    from datetime import datetime
    assert G.lote_video(datetime(2026, 11, 28, 11, 5)) == "video_1128_1105"
    assert G.lote_video(datetime(2026, 12, 3, 9, 45)) == "video_1203_0945"
    assert G.lote_video().startswith("video_") and not G.lote_video().startswith("Z_")


if __name__ == "__main__":
    for nombre, fn in list(globals().items()):
        if nombre.startswith("test_"):
            fn(); print("OK ", nombre)
