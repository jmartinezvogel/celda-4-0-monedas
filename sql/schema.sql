-- Celda 4.0: tabla de mediciones (pegar en Supabase > SQL Editor > Run)
create table if not exists public.mediciones (
  id               bigint generated always as identity primary key,
  ts               timestamptz      not null,              -- timestamp que pone el gateway (UTC)
  lote             text             not null,              -- A_reales / B_sinteticas
  pieza            integer          not null,
  diametro_mm      double precision not null,
  lsl_mm           double precision not null,
  usl_mm           double precision not null,
  resultado        smallint         not null check (resultado in (0, 1)),  -- 1 buena, 0 mala
  coincide_limites boolean,                                -- la decision de Cognex coincide con LSL/USL
  recibido         timestamptz      not null default now() -- hora en que llego a la nube
);

create index if not exists mediciones_lote_ts on public.mediciones (lote, ts);

-- Ciberseguridad (minimo privilegio):
--  * el gateway usa la llave PUBLISHABLE y solo puede INSERTAR
--  * el dashboard usa la llave SECRET (guardada en los secrets de Streamlit) para leer
alter table public.mediciones enable row level security;

drop policy if exists "gateway solo inserta" on public.mediciones;
create policy "gateway solo inserta" on public.mediciones
  for insert to anon with check (resultado in (0, 1) and diametro_mm between 0 and 100);
-- No hay politica SELECT/UPDATE/DELETE para anon: con la llave publica no se puede leer ni borrar nada.

-- Permisos de la Data API (el proyecto no expone tablas nuevas automaticamente)
grant usage on schema public to anon, service_role;
grant insert on public.mediciones to anon;
grant usage on all sequences in schema public to anon;
grant select, insert, update, delete on public.mediciones to service_role;
