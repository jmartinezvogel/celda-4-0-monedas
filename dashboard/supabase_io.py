"""Lectura de la tabla de mediciones desde la API REST de Supabase (solo libreria estandar)."""
import json
import urllib.request


def leer_supabase(url_base, key, tabla="mediciones", pagina=1000, timeout=10):
    """Trae TODAS las filas de la tabla, en paginas.

    Supabase (PostgREST) regresa como maximo 1,000 filas por consulta (ajuste "Max rows" del proyecto),
    asi que se piden en bloques con limit/offset, ordenados por id (unico y estable), hasta que llegue
    una pagina vacia. Se avanza segun las filas que de verdad llegaron, por si el servidor tiene un
    maximo menor que la pagina pedida."""
    base = f"{url_base.rstrip('/')}/rest/v1/{tabla}?select=*&order=id.asc"
    filas, offset = [], 0
    while True:
        req = urllib.request.Request(f"{base}&limit={pagina}&offset={offset}", headers={"apikey": key})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            bloque = json.loads(r.read())
        if not bloque:
            return filas
        filas.extend(bloque)
        offset += len(bloque)
