"""Gateway IIoT de la celda de inspeccion de monedas.

Flujo de un ciclo:
  1. URSim se conecta (cliente TCP) y manda "LISTO,<pieza>".
  2. El gateway dispara la Cognex (Native Mode por Telnet) o espera el resultado del playback.
  3. La Cognex manda "<diametro_mm>,<pasa>" (TCPDevice cliente) al puerto de resultados.
  4. El gateway le pone timestamp, lo guarda en Supabase (y en un CSV de respaldo)
     y le responde al UR "(1)" (buena) o "(0)" (mala). "(9)" = error.

Solo usa la libreria estandar de Python (nada que instalar con pip).
"""
import csv
import json
import os
import queue
import socket
import sys
import threading
import time
import urllib.request
from datetime import datetime, timezone

AQUI = os.path.dirname(os.path.abspath(__file__))


def cargar_config(ruta=None):
    ruta = ruta or os.path.join(AQUI, "config.json")
    with open(ruta, encoding="utf-8") as f:
        return json.load(f)


def lote_video(ahora=None):
    """Nombre unico para cada corrida del video, por ejemplo video_1128_1145 (mes, dia, hora, minuto).
    Asi repetir un take nunca mezcla piezas de dos corridas en el mismo lote."""
    ahora = ahora or datetime.now()
    return "video_" + ahora.strftime("%m%d_%H%M")


def log(msg):
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def parsear_resultado(linea):
    """'28.012,1' -> (28.012, 1). Acepta coma, punto y coma o tab como separador."""
    limpio = linea.strip().replace(";", ",").replace("\t", ",")
    partes = [p.strip() for p in limpio.split(",") if p.strip()]
    if not partes:
        raise ValueError(f"resultado vacio: {linea!r}")
    diametro = float(partes[0])
    pasa = int(round(float(partes[1]))) if len(partes) > 1 else None
    return diametro, pasa


class Supabase:
    """Inserta filas via la API REST de Supabase. Si la nube falla, guarda en CSV y reintenta despues."""

    def __init__(self, url, key, csv_respaldo, tabla="mediciones"):
        self.endpoint = f"{url.rstrip('/')}/rest/v1/{tabla}"
        self.key = key
        self.csv = csv_respaldo
        self.pendientes = []

    def _post(self, filas):
        req = urllib.request.Request(
            self.endpoint,
            data=json.dumps(filas).encode(),
            method="POST",
            headers={
                "apikey": self.key,  # llaves sb_publishable/sb_secret van SOLO aqui, nunca en Authorization
                "Content-Type": "application/json",
                "Prefer": "return=minimal",
            },
        )
        with urllib.request.urlopen(req, timeout=10) as r:
            if r.status not in (200, 201, 204):
                raise RuntimeError(f"HTTP {r.status}")

    def guardar(self, fila):
        self._respaldo(fila)
        self.pendientes.append(fila)
        try:
            self._post(self.pendientes)
            self.pendientes = []
            return True
        except Exception as e:  # sin internet, llave mala, etc.
            log(f"AVISO nube: {e}. Quedan {len(self.pendientes)} filas pendientes (estan en el CSV).")
            return False

    def _respaldo(self, fila):
        nuevo = not os.path.exists(self.csv)
        with open(self.csv, "a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(fila.keys()))
            if nuevo:
                w.writeheader()
            w.writerow(fila)


class CognexTrigger:
    """Cliente Native Mode: login por Telnet y disparo por software."""

    def __init__(self, host, port, user, password, comando):
        self.host, self.port, self.user, self.password, self.comando = host, port, user, password, comando
        self.f = None

    def _leer_hasta(self, token, timeout=5):
        fin, buf = time.time() + timeout, b""
        while token not in buf:
            if time.time() > fin:
                raise TimeoutError(f"no llego {token!r}, llego {buf!r}")
            c = self.f.read(1)
            if not c:
                raise ConnectionError("Cognex cerro la conexion")
            buf += c
        return buf

    def conectar(self):
        s = socket.create_connection((self.host, self.port), timeout=5)
        self.f = s.makefile("rwb")
        self._leer_hasta(b"User:")
        self._tx(self.user)
        self._leer_hasta(b"Password:")
        self._tx(self.password)
        resp = self._leer_hasta(b"\n")
        if b"Logged In" not in resp:
            raise ConnectionError(f"login fallo: {resp!r}")
        log("Cognex: sesion Native Mode abierta")

    def _tx(self, texto):
        self.f.write(texto.encode() + b"\r\n")
        self.f.flush()

    def disparar(self):
        if self.f is None:
            self.conectar()
        self._tx(self.comando)
        estado = self.f.readline().decode(errors="ignore").strip()
        if estado != "1":
            raise RuntimeError(f"trigger rechazado, codigo {estado!r}")


class Gateway:
    def __init__(self, cfg, supabase=None):
        self.cfg = cfg
        self.resultados = queue.Queue()
        self.db = supabase or Supabase(cfg["supabase_url"], cfg["supabase_key"], cfg["csv_respaldo"])
        self.trigger = None
        if cfg["trigger_mode"] == "native":
            self.trigger = CognexTrigger(cfg["cognex_host"], cfg["cognex_telnet_port"],
                                         cfg["cognex_user"], cfg["cognex_password"], cfg["trigger_command"])
        self.detener = threading.Event()
        # Con playback, la Cognex manda "INICIO" al evaluar la imagen de calibracion (primera del lote).
        # Si esperar_marcador_inicio = true, todo lo que llegue antes de ese marcador se ignora.
        self.esperar_marcador = bool(cfg.get("esperar_marcador_inicio", False)) and cfg["trigger_mode"] == "none"
        self.lote_abierto = not self.esperar_marcador

    # ---------- lado Cognex: recibe "<diametro>,<pasa>" ----------
    def escuchar_cognex(self, srv):
        log(f"Esperando a la Cognex en el puerto {self.cfg['cognex_result_port']}")
        while not self.detener.is_set():
            try:
                con, addr = srv.accept()
            except socket.timeout:
                continue
            log(f"Cognex conectada desde {addr[0]}")
            threading.Thread(target=self._leer_cognex, args=(con,), daemon=True).start()
        srv.close()

    def _leer_cognex(self, con):
        buf = b""
        with con:
            while not self.detener.is_set():
                datos = con.recv(1024)
                if not datos:
                    log("Cognex se desconecto")
                    return
                buf += datos
                while b"\n" in buf or b"\r" in buf:
                    corte = min(i for i in (buf.find(b"\n"), buf.find(b"\r")) if i >= 0)
                    linea, buf = buf[:corte], buf[corte + 1:]
                    texto = linea.decode(errors="ignore").strip()
                    if texto.upper().startswith("INICIO"):
                        if self.lote_abierto:
                            log("Marcador INICIO ignorado: el lote ya esta abierto")
                            continue
                        viejos = self.descartar_pendientes()
                        self.lote_abierto = True
                        log(f"Marcador INICIO de la Cognex: empieza el lote (se descartaron {viejos} datos viejos)")
                        continue
                    if texto and not self.lote_abierto:
                        log(f"Ignorado (llego antes del marcador INICIO): {texto}")
                        continue
                    if texto:
                        try:
                            d, ok = parsear_resultado(texto)
                            # timestamp = momento en que la Cognex entrego la medicion
                            self.resultados.put((d, ok, datetime.now(timezone.utc)))
                        except ValueError as e:
                            log(f"AVISO: no entendi a la Cognex: {e}")

    # ---------- lado UR: "LISTO,<pieza>" -> "(1)" / "(0)" ----------
    def escuchar_ur(self, srv):
        log(f"Esperando a URSim en el puerto {self.cfg['ur_port']}")
        while not self.detener.is_set():
            try:
                con, addr = srv.accept()
            except socket.timeout:
                continue
            log(f"URSim conectado desde {addr[0]}")
            # Arranca un lote nuevo: lo que la Cognex haya mandado ANTES de que el robot se conectara
            # (por ejemplo, la ultima imagen que tenia en memoria al reconectarse) no es de este lote.
            viejos = self.descartar_pendientes()
            if self.esperar_marcador:
                self.lote_abierto = False
                log("Esperando el marcador INICIO de la Cognex (imagen de calibracion) para arrancar el lote")
            if viejos:
                log(f"Descartados {viejos} resultados viejos de la Cognex (llegaron antes que el robot)")
            threading.Thread(target=self._atender_ur, args=(con,), daemon=True).start()
        srv.close()

    def descartar_pendientes(self):
        n = 0
        while True:
            try:
                self.resultados.get_nowait()
                n += 1
            except queue.Empty:
                return n

    def _atender_ur(self, con):
        f = con.makefile("rwb")
        with con:
            for crudo in f:
                msg = crudo.decode(errors="ignore").strip()
                if not msg.upper().startswith("LISTO"):
                    continue
                pieza = int(msg.split(",")[1]) if "," in msg else 0
                respuesta = self.ciclo(pieza)
                f.write(f"({respuesta})\n".encode())
                f.flush()
        log("URSim se desconecto")

    def ciclo(self, pieza):
        if self.trigger:
            # con disparo por red, cualquier resultado previo es viejo: se descarta
            self.descartar_pendientes()
        # sin disparo (playback automatico) los resultados hacen fila en orden: pieza que llega, pieza que se procesa
        try:
            if self.trigger:
                self.trigger.disparar()
            diametro, pasa_cognex, ts_medicion = self.resultados.get(timeout=self.cfg["result_timeout_s"])
        except Exception as e:
            log(f"ERROR pieza {pieza}: {e}")
            if self.trigger:
                self.trigger.f = None  # reconecta en el siguiente ciclo
            return 9
        lsl, usl = self.cfg["lsl_mm"], self.cfg["usl_mm"]
        pasa_limites = int(lsl <= diametro <= usl)
        pasa = pasa_cognex if pasa_cognex is not None else pasa_limites
        fila = {
            "ts": ts_medicion.isoformat(timespec="milliseconds"),
            "lote": self.cfg["lote"],
            "pieza": pieza,
            "diametro_mm": round(diametro, 4),
            "lsl_mm": lsl,
            "usl_mm": usl,
            "resultado": pasa,
            "coincide_limites": pasa == pasa_limites,
        }
        nube = self.db.guardar(fila)
        log(f"Pieza {pieza}: {diametro:.3f} mm -> {'BUENA' if pasa else 'MALA'} | nube {'OK' if nube else 'PENDIENTE'}")
        return pasa

    def abrir_puertos(self):
        """Abre los dos puertos ANTES de arrancar los hilos: si un puerto esta ocupado
        (por ejemplo, otro gateway sigue abierto) el error sale aqui y el gateway no arranca a medias."""
        puertos = []
        for clave in ("cognex_result_port", "ur_port"):
            try:
                srv = socket.create_server(("0.0.0.0", self.cfg[clave]))
            except OSError as e:
                for p in puertos:
                    p.close()
                raise SystemExit(f"ERROR: el puerto {self.cfg[clave]} esta ocupado (otro gateway abierto?). {e}")
            srv.settimeout(1)
            puertos.append(srv)
        return puertos

    def iniciar(self):
        srv_cognex, srv_ur = self.abrir_puertos()
        hilos = [threading.Thread(target=self.escuchar_cognex, args=(srv_cognex,), daemon=True),
                 threading.Thread(target=self.escuchar_ur, args=(srv_ur,), daemon=True)]
        for h in hilos:
            h.start()
        return hilos


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="Gateway IIoT de la celda 4.0")
    ap.add_argument("config", nargs="?", default=None, help="archivo de configuracion (por defecto config.json)")
    grupo = ap.add_mutually_exclusive_group()
    grupo.add_argument("--lote", help="nombre del lote para esta corrida, por ejemplo Z_prueba (si no se da, se usa el del config)")
    grupo.add_argument("--video", action="store_true", help="corrida del video: el lote se llama video_MMDD_HHMM con la fecha y hora de hoy")
    args = ap.parse_args()
    cfg = cargar_config(args.config)
    if args.lote:
        cfg["lote"] = args.lote
    elif args.video:
        cfg["lote"] = lote_video()
    gw = Gateway(cfg)
    gw.iniciar()
    log(f"Gateway listo, lote \"{cfg['lote']}\". Ctrl+C para salir.")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        gw.detener.set()
        log("Gateway detenido")
