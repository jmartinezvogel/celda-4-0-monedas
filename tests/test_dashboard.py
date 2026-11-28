"""Prueba el tablero sin nube: datos en CSV con un lote estable y un lote de prueba con tendencia (para validar las alertas de IA)."""
import os, sys, numpy as np, pandas as pd
from datetime import datetime, timedelta, timezone
from streamlit.testing.v1 import AppTest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "dashboard"))
from spc_ia import capacidad, alertas, anomalias

rng = np.random.default_rng(1); t0 = datetime(2026, 11, 28, 18, tzinfo=timezone.utc); filas = []
for i in range(30):   # lote estable
    v = rng.normal(28.0, 0.03); filas.append(("quarters_reales", i+1, v, 27.85, 28.15))
for i in range(40):   # lote de prueba con tendencia desde la 25 (solo para esta prueba)
    v = rng.normal(28.0 + (0.025*(i-24) if i >= 25 else 0), 0.05); filas.append(("prueba_tendencia", i+1, v, 27.7, 28.3))
filas.append(("Z_prueba_descartada", 1, 28.0, 27.85, 28.15))   # corrida de prueba: debe quedar oculta
df = pd.DataFrame(filas, columns=["lote","pieza","diametro_mm","lsl_mm","usl_mm"])
df["ts"] = [(t0 + timedelta(seconds=5*k)).isoformat() for k in range(len(df))]
df.loc[0, "ts"] = "2026-11-28T18:00:00+00:00"; df.loc[1, "ts"] = "2026-11-28T18:00:05.12+00:00"   # formatos reales de Supabase: sin fraccion y con fraccion corta
df["resultado"] = ((df.diametro_mm >= df.lsl_mm) & (df.diametro_mm <= df.usl_mm)).astype(int)
df.to_csv("/tmp/med.csv", index=False); os.environ["DATA_CSV"] = "/tmp/med.csv"

# 1) Cp/Cpk vs calculo manual
a = df[df.lote=="quarters_reales"].diametro_mm.to_numpy(); c = capacidad(a, 27.85, 28.15)
s = np.abs(np.diff(a)).mean()/1.128; assert abs(c["cp"] - 0.30/(6*s)) < 1e-9
assert abs(c["ppk"] - min(28.15-a.mean(), a.mean()-27.85)/(3*a.std(ddof=1))) < 1e-9
print("Cp/Cpk OK", {k: round(v,3) for k,v in c.items()})
# 2) alertas: estable sin alertas, deriva con alerta temprana antes de salir
assert alertas(a, 27.85, 28.15) == [], alertas(a, 27.85, 28.15)
b = df[df.lote=="prueba_tendencia"].diametro_mm.to_numpy()
primera_fuera = next(i for i,v in enumerate(b) if not 27.7 <= v <= 28.3)
primera_alerta = next(i for i in range(10, len(b)) if alertas(b[:i+1], 27.7, 28.3))
print(f"Lote con tendencia: alerta en pieza {primera_alerta+1}, primera fuera en {primera_fuera+1}")
assert primera_alerta < primera_fuera
print("Anomalias (MAD) lote estable:", int(anomalias(a).sum()))
# 3) App completa sin errores, ambos lotes
at = AppTest.from_file("../dashboard/app.py", default_timeout=60).run()
assert not at.exception, at.exception
assert "Z_prueba_descartada" not in at.sidebar.selectbox[0].options
assert at.sidebar.selectbox[0].value == "prueba_tendencia"
print("App lote por defecto:", at.sidebar.selectbox[0].value, "| warnings:", len(at.warning), "| metricas:", [m.label for m in at.metric])
at.sidebar.selectbox[0].select("quarters_reales").run(); assert not at.exception, at.exception
print("App lote estable | warnings:", [w.value for w in at.warning], "errors:", [e.value for e in at.error])
at.sidebar.toggle[0].set_value(False).run(); assert not at.exception
# 4) login
at2 = AppTest.from_file("../dashboard/app.py", default_timeout=60); at2.secrets["dashboard_password"] = "celda2026"; at2.run()
assert at2.text_input[0] is not None and len(at2.metric) == 0
at2.text_input[0].input("mala"); at2.button[0].click().run(); assert len(at2.metric) == 0 and at2.error
at2.text_input[0].input("celda2026"); at2.button[0].click().run(); assert not at2.exception and len(at2.metric) > 0
print("Login OK")
