import os, sys, subprocess, time, threading, tempfile
sys.path.insert(0, os.path.dirname(__file__)); sys.path.insert(0, "../dashboard")
import test_gateway as T
from spc_ia import alertas
T.FakeSupa.filas.clear(); T.FakeSupa.caido = False
url = T.levantar_supa(); tmp = tempfile.mkdtemp()
cfg = T.cfg_base(url, os.path.join(tmp, "r.csv"), lote="B_simulacion_deriva", cognex_telnet_port=T.libre())
gw = T.G.Gateway(cfg); sc, su = gw.abrir_puertos(); threading.Thread(target=gw.escuchar_cognex, args=(sc,), daemon=True).start(); time.sleep(0.3)
p = subprocess.Popen([sys.executable, "../gateway/simulador_cognex.py", "--puerto-telnet", str(cfg["cognex_telnet_port"]),
                      "--puerto-gw", str(cfg["cognex_result_port"])], stdout=subprocess.DEVNULL)
time.sleep(0.8); threading.Thread(target=gw.escuchar_ur, args=(su,), daemon=True).start(); time.sleep(0.3)
resp = T.ur_cliente(cfg["ur_port"], 40); p.kill()
x = [f["diametro_mm"] for f in T.FakeSupa.filas]
assert len(x) == 40 and all(f["lote"] == "B_simulacion_deriva" for f in T.FakeSupa.filas)
fuera = next(i+1 for i, v in enumerate(x) if not 23.85 <= v <= 24.15)
alerta = next(i for i in range(10, 41) if alertas(x[:i], 23.85, 24.15))
print("respuestas UR:", "".join(r[1] for r in resp)); print(f"primera alerta IA: pieza {alerta} | primera fuera de tolerancia: pieza {fuera}")
assert alerta < fuera
