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
| `gateway/` | Gateway IIoT (solo libreria estandar de Python), simulador de Cognex para la prueba de estres, configs |
| `dashboard/` | Tablero Streamlit: historiador, cartas I-MR, Cp/Cpk/Pp/Ppk, alertas de IA |
| `sql/` | Tabla `mediciones` y politicas de seguridad (RLS) |
| `ur/` | Programa URScript del robot |
| `tests/` | Pruebas automaticas (gateway, simulador, tablero) |

## Como correrlo
1. Supabase: ejecutar `sql/schema.sql` en el SQL Editor.
2. Windows: poner URL y llave *publishable* en `gateway/config.json` y correr `gateway/iniciar_gateway.bat`.
3. Cognex: abrir `celda_monedas.jobx`, playback de `JPEG_monedas`, Play.
4. URSim: programa con un nodo Script (File) que carga `celda_monedas.script`, Play.
5. Dashboard: Streamlit Cloud con `dashboard/app.py` y los secrets de `dashboard/.streamlit/secrets.example.toml`.

## Pruebas
```
python tests/test_gateway.py
python tests/test_simulador.py
python tests/test_dashboard.py
```
