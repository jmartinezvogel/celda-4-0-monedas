"""Cognex VIRTUAL para la prueba de estres del modulo de IA (lote B).

Habla igual que la Cognex real (Native Mode: login + SE8) y manda "<diametro>,<pasa>" al gateway,
pero los diametros salen de un modelo: proceso estable y, a partir de cierta pieza, una deriva lenta
(como el desgaste de una herramienta). Asi se valida que la IA avise ANTES de que salgan piezas malas.
Estos datos se guardan con lote "B_simulacion_deriva" para no mezclarlos con las mediciones reales.

Uso:  python simulador_cognex.py --nominal 24.0 --sigma 0.03 --lsl 23.85 --usl 24.15
      (y en config_simulacion.json: cognex_telnet_port = 2323)
"""
import argparse
import socket

import random


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--puerto-telnet", type=int, default=2323)
    ap.add_argument("--gateway", default="127.0.0.1")
    ap.add_argument("--puerto-gw", type=int, default=3000)
    ap.add_argument("--nominal", type=float, default=24.0)
    ap.add_argument("--sigma", type=float, default=0.03)
    ap.add_argument("--deriva-desde", type=int, default=20)
    ap.add_argument("--paso", type=float, default=0.012, help="mm que se corre la media por pieza")
    ap.add_argument("--lsl", type=float, default=23.85)
    ap.add_argument("--usl", type=float, default=24.15)
    ap.add_argument("--semilla", type=int, default=7)
    a = ap.parse_args()
    rng = random.Random(a.semilla)

    srv = socket.create_server(("127.0.0.1", a.puerto_telnet))
    print(f"Cognex virtual esperando al gateway en {a.puerto_telnet}")
    con, _ = srv.accept()
    f = con.makefile("rwb")
    tx = lambda t: (f.write(t.encode()), f.flush())
    tx("Welcome to In-Sight(tm) VIRTUAL\r\nUser: "); f.readline()
    tx("Password: "); f.readline(); tx("User Logged In\r\n")
    push = socket.create_connection((a.gateway, a.puerto_gw))
    pieza = 0
    for linea in f:
        if linea.strip().upper() in (b"SE8", b"SW8"):
            pieza += 1
            media = a.nominal + max(0, pieza - a.deriva_desde) * a.paso
            d = rng.gauss(media, a.sigma)
            ok = int(a.lsl <= d <= a.usl)
            tx("1\r\n")
            push.sendall(f"{d:.4f},{ok}\r\n".encode())
            print(f"pieza {pieza}: {d:.4f} mm -> {ok}")
        else:
            tx("-1\r\n")


if __name__ == "__main__":
    main()
