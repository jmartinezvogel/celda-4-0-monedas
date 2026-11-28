"""Tablero de la celda 4.0: historiador, SPC (Cp/Cpk) e IA de alertas tempranas."""
import hmac
import io
import json
import os
import urllib.request

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from spc_ia import alertas, anomalias, capacidad, ewma, limites_imr, pronostico

st.set_page_config(page_title="Celda 4.0 | Inspeccion de monedas", layout="wide")


# ---------------- Ciberseguridad: login del tablero ----------------
def secreto(nombre, defecto=None):
    try:
        return st.secrets.get(nombre, defecto)
    except Exception:  # no hay secrets.toml (modo prueba local)
        return defecto


def autenticado():
    clave = secreto("dashboard_password")
    if not clave or st.session_state.get("ok"):
        return True
    st.title("🔒 Celda 4.0")
    intento = st.text_input("Contrasena", type="password")
    if st.button("Entrar"):
        if hmac.compare_digest(intento.encode(), str(clave).encode()):
            st.session_state.ok = True
            st.rerun()
        st.error("Contrasena incorrecta")
    return False


# ---------------- Datos ----------------
@st.cache_data(ttl=2)
def leer_datos():
    csv_demo = os.environ.get("DATA_CSV")
    if csv_demo:  # modo prueba local
        df = pd.read_csv(csv_demo)
    else:
        url = st.secrets["supabase_url"].rstrip("/") + "/rest/v1/mediciones?select=*&order=ts.asc"
        req = urllib.request.Request(url, headers={"apikey": st.secrets["supabase_secret_key"]})
        with urllib.request.urlopen(req, timeout=10) as r:
            df = pd.DataFrame(json.loads(r.read()))
    if df.empty:
        return df
    # format ISO8601: Supabase quita los ceros de los microsegundos (y si caen en segundo exacto no manda fraccion)
    df["ts"] = pd.to_datetime(df["ts"], utc=True, format="ISO8601").dt.tz_convert("America/Monterrey")
    return df.sort_values("ts").reset_index(drop=True)


def tablero():
    df_all = leer_datos()
    st.title("🪙 Celda 4.0: inspeccion de diametro de monedas")
    if df_all.empty:
        st.info("Aun no hay mediciones. Arranca el gateway y corre el programa del robot.")
        return
    lotes = list(dict.fromkeys(df_all["lote"]))
    # los lotes "Z_..." son corridas de prueba descartadas: se ocultan salvo que se pidan
    if not st.sidebar.checkbox("Mostrar corridas de prueba", value=False):
        lotes = [l for l in lotes if not str(l).startswith("Z_")] or lotes
    lote = st.sidebar.selectbox("Lote", lotes, index=len(lotes) - 1)
    df = df_all[df_all["lote"] == lote].reset_index(drop=True)
    x = df["diametro_mm"].to_numpy()
    lsl, usl = float(df["lsl_mm"].iloc[-1]), float(df["usl_mm"].iloc[-1])
    st.sidebar.caption(f"Tolerancia: {lsl:.2f} a {usl:.2f} mm")
    st.sidebar.caption(f"Ultima lectura: {df['ts'].iloc[-1]:%d/%m %H:%M:%S}")

    # ---- Alertas (IA + reglas) ----
    for nivel, msg in alertas(x, lsl, usl):
        (st.error if nivel == "error" else st.warning)("🚨 " + msg)
    anom = anomalias(x)
    if anom.any():
        st.warning(f"🤖 Detector de anomalias marco {int(anom.sum())} pieza(s) como anomalas: "
                   + ", ".join(str(p) for p in df.loc[anom, "pieza"]))

    # ---- KPIs ----
    cap = capacidad(x, lsl, usl)
    c = st.columns(7)
    c[0].metric("Piezas", len(x))
    c[1].metric("Buenas", f"{(df['resultado'] == 1).mean():.0%}")
    c[2].metric("Media (mm)", f"{x.mean():.3f}")
    if cap:
        for col, k in zip(c[3:], ["cp", "cpk", "pp", "ppk"]):
            v = cap[k]
            col.metric(k.upper(), "∞" if np.isinf(v) else f"{v:.2f}",
                       delta="OK" if v >= 1.33 else ("Marginal" if v >= 1 else "No capaz"),
                       delta_color="normal" if v >= 1.33 else ("off" if v >= 1 else "inverse"))

    # ---- Historiador / carta I ----
    tab1, tab2, tab3, tab4 = st.tabs(["📈 Historiador (carta I)", "📉 Rango movil", "📊 Histograma", "🧾 Registros"])
    with tab1:
        fig = go.Figure()
        colores = np.where(df["resultado"] == 1, "#2e7d32", "#c62828")
        fig.add_scatter(x=df["pieza"], y=x, mode="lines+markers", name="Diametro",
                        marker=dict(color=colores, size=9), line=dict(color="#90a4ae"),
                        customdata=df["ts"].dt.strftime("%H:%M:%S"),
                        hovertemplate="Pieza %{x}<br>%{y:.3f} mm<br>%{customdata}<extra></extra>")
        if len(x) >= 2:
            lcl, cl, ucl = limites_imr(x)
            for y, n, dash, col in [(usl, "USL", "dash", "#c62828"), (lsl, "LSL", "dash", "#c62828"),
                                    (ucl, "UCL", "dot", "#ef6c00"), (lcl, "LCL", "dot", "#ef6c00"),
                                    (cl, "Media", "solid", "#546e7a")]:
                fig.add_hline(y=y, line_dash=dash, line_color=col, annotation_text=n, annotation_position="right")
        if len(x) >= 10:
            z, li, ls, _ = ewma(x)
            fig.add_scatter(x=df["pieza"], y=z, mode="lines", name="EWMA", line=dict(color="#1565c0", width=2))
        p = pronostico(x)
        if p:
            px = [df["pieza"].iloc[-1], df["pieza"].iloc[-1] + p["horizonte"]]
            fig.add_scatter(x=px, y=[x[-1], p["valor"]], mode="lines+markers", name="Pronostico IA",
                            line=dict(color="#6a1b9a", dash="dash"))
        if anom.any():
            fig.add_scatter(x=df.loc[anom, "pieza"], y=x[anom], mode="markers", name="Anomalia (IA)",
                            marker=dict(symbol="x", size=14, color="#6a1b9a"))
        fig.update_layout(height=430, xaxis_title="Pieza", yaxis_title="Diametro (mm)", margin=dict(r=60))
        st.plotly_chart(fig, width="stretch")
    with tab2:
        mr = np.abs(np.diff(x))
        f2 = go.Figure(go.Scatter(x=df["pieza"].iloc[1:], y=mr, mode="lines+markers"))
        if len(mr):
            f2.add_hline(y=mr.mean(), annotation_text="MR promedio")
            f2.add_hline(y=3.267 * mr.mean(), line_dash="dot", annotation_text="UCL")
        f2.update_layout(height=350, xaxis_title="Pieza", yaxis_title="|Δ| (mm)")
        st.plotly_chart(f2, width="stretch")
    with tab3:
        f3 = go.Figure(go.Histogram(x=x, nbinsx=12))
        for y, n in [(lsl, "LSL"), (usl, "USL")]:
            f3.add_vline(x=y, line_dash="dash", line_color="#c62828", annotation_text=n)
        f3.update_layout(height=350, xaxis_title="Diametro (mm)", yaxis_title="Frecuencia")
        st.plotly_chart(f3, width="stretch")
    with tab4:
        st.dataframe(df[["pieza", "ts", "diametro_mm", "resultado", "lsl_mm", "usl_mm"]].iloc[::-1], width="stretch")
        buf = io.StringIO(); df.to_csv(buf, index=False)
        st.download_button("Descargar CSV", buf.getvalue(), f"mediciones_{lote}.csv", "text/csv")


if autenticado():
    st.sidebar.header("⚙️ Celda 4.0")
    vivo = st.sidebar.toggle("Actualizar en tiempo real (cada 3 s)", value=True)
    if vivo:
        st.fragment(run_every=3)(tablero)()
    else:
        tablero()
