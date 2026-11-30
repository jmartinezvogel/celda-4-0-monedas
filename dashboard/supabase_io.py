# Lectura de la tabla de Supabase
import json
import urllib.request


def leer_supabase(url_base, key, tabla="mediciones", pagina=1000, timeout=10):
    # Supabase regresa maximo 1000 filas por consulta, asi que se pide por paginas hasta que llega una vacia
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
