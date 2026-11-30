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
| `ur/` | Programa del robot: `celda_monedas_nativo.urp` (nodos nativos de PolyScope: MoveJ, Set, Wait, Loop, If/Else, Popup y Assignment) y `celda_monedas_nativo_arbol.txt`, que muestra el arbol, las variables y los waypoints en texto |
| `cognex/` | Job de In-Sight Vision Suite `celda_monedas.jobx` (copia del job de la tarea + envio TCP al gateway) |
| `tests/` | Pruebas automaticas (gateway y tablero) |
