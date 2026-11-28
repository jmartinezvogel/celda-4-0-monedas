# Celda de manufactura 4.0: inspeccion de monedas (gemelo digital)

Proyecto final, Tecnologias e Industria 4.0 (MNA, Tec de Monterrey).

Un UR5e (URSim) separa monedas buenas y malas segun la medicion de diametro de una camara Cognex (emulador In-Sight).
Cada medicion se guarda con timestamp en la nube (Supabase) y un tablero (Streamlit) calcula Cp/Cpk y dispara alertas de IA.

```
Cognex (job celda_monedas) --"diametro,1/0"--> Gateway Python (Windows) --"(1)/(0)"--> URSim (Docker)
                                                   |
                                                   +--> Supabase (Postgres, nube) --> Dashboard Streamlit (nube, con login)
```

## Carpetas
| Carpeta | Que hay |
|---|---|
| `gateway/` | Gateway IIoT (solo libreria estandar de Python) y configuracion de ejemplo |
| `dashboard/` | Tablero Streamlit: historiador, cartas I-MR, Cp/Cpk/Pp/Ppk, alertas de IA (`supabase_io.py` lee la tabla en paginas de 1,000 filas) |
| `sql/` | Tabla `mediciones` y politicas de seguridad (RLS) |
| `ur/` | Programa del robot: `celda_monedas_nativo.urp` es el programa nativo de PolyScope (MoveJ, Set, Wait, Loop, If/Else, Popup y Assignment), `celda_monedas_nativo_arbol.txt` describe su arbol y `celda_monedas_nativo_generado.script` es el URScript que PolyScope genera al guardarlo; `celda_monedas.script` es la version original en URScript con la misma logica, de referencia |
| `cognex/` | Job de In-Sight Vision Suite `celda_monedas.jobx` (copia del job de la tarea + envio TCP al gateway) |
| `tests/` | Pruebas automaticas (gateway y tablero) |

## Como correrlo
1. Supabase: ejecutar `sql/schema.sql` en el SQL Editor.
2. Windows: copiar `gateway/config.example.json` a `gateway/config.json`, poner la llave *publishable* y correr `gateway/iniciar_gateway.bat`.
   Para grabar el video sin tocar el lote oficial: `python gateway.py config.json --video` (o doble clic en `gateway/grabar_video.bat`); cada corrida queda en su propio lote `video_MMDD_HHMM`. Para una prueba con otro nombre: `--lote Z_prueba` (los lotes `Z_` se ocultan en el tablero).
3. Cognex: abrir `celda_monedas.jobx` y en Record/Playback ir al primer cuadro (`grid_calibracion`). Esa imagen manda `INICIO`,
   que le dice al gateway donde empieza el lote (asi se descartan datos viejos que el emulador reenvia al dar Play).
4. URSim: copiar `ur/celda_monedas_nativo.urp` a la carpeta de programas de URSim y abrirlo (arbol nativo de PolyScope, ver `ur/celda_monedas_nativo_arbol.txt`), Play desde el inicio. Si PolyScope pide "Move robot into position", mantener presionado "Move robot to" hasta que llegue a home.
5. Cognex: Play con Delay de 9000 ms. El robot recibe `(1)` o `(0)` por moneda y termina con el resumen Buenas/Malas.
6. Dashboard: Streamlit Cloud con `dashboard/app.py` y los secrets de `dashboard/.streamlit/secrets.example.toml`.

## Pruebas
```
python tests/test_gateway.py
python tests/test_dashboard.py
python tests/test_supabase_io.py
```
