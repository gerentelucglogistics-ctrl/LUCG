-- 0005_catalogos: catálogos del dominio como migración de datos idempotente (D-13, ADR-010). Nunca pisa nombres editados por LUCG.
-- migrate.yml aplica migraciones sin seed: esta es la única vía de los catálogos a dev y prod.
-- Reaplicar no cambia conteos: `on conflict (codigo)` conserva el nombre; los alias nuevos se agregan al final (el orden existente se conserva) y la categoría solo se rellena si falta.
-- Cambios futuros de catálogo van en una migración nueva; este archivo no se edita (ADR-010).

-- Los 9 municipios de cobertura (alias = nombre normalizado sin acentos)
insert into app.municipios (codigo, nombre, alias) values
 ('05045','APARTADÓ',array['APARTADO']),
 ('05147','CAREPA',array['CAREPA']),
 ('05172','CHIGORODÓ',array['CHIGORODO']),
 ('05480','MUTATÁ',array['MUTATA']),
 ('05490','NECOCLÍ',array['NECOCLI']),
 ('05665','SAN PEDRO DE URABÁ',array['SAN PEDRO DE URABA']),
 ('05659','SAN JUAN DE URABÁ',array['SAN JUAN DE URABA']),
 ('05051','ARBOLETES',array['ARBOLETES']),
 ('05837','TURBO',array['TURBO'])
on conflict (codigo) do update set alias = app.municipios.alias || array(select x from unnest(excluded.alias) x where x <> all(app.municipios.alias));

-- Una zona por municipio al arranque (D-19); las subzonas las carga LUCG en el catálogo
insert into app.zonas (municipio_codigo, codigo, nombre) values
 ('05045','APARTADO','Apartadó'),
 ('05147','CAREPA','Carepa'),
 ('05172','CHIGORODO','Chigorodó'),
 ('05480','MUTATA','Mutatá'),
 ('05490','NECOCLI','Necoclí'),
 ('05665','SAN_PEDRO_DE_URABA','San Pedro de Urabá'),
 ('05659','SAN_JUAN_DE_URABA','San Juan de Urabá'),
 ('05051','ARBOLETES','Arboletes'),
 ('05837','TURBO','Turbo')
on conflict (codigo) do nothing;

-- Causas de novedad: categoría de pantalla (catalogos.md) y alias del informe y de la CRC (Desconocido, Rehusado, No reside, No reclamado, Dirección errada, Otros)
insert into app.causas_novedad (codigo, nombre, origen, categoria, alias) values
 ('AUSENTE','Destinatario ausente','DESTINATARIO','No entregado',array['No reclamado']),
 ('NO_CONTACTABLE','No contactable','DESTINATARIO','No entregado',array['Apagado']),
 ('RECHAZADO','Rechazado','DESTINATARIO','No entregado',array['Rehusado']),
 ('DIRECCION_INCORRECTA','Dirección incorrecta','REMITENTE','Debido al remitente',array['Dirección errada','Desconocido','No reside']),
 ('ZONA_RIESGO','Zona peligrosa','EXTERNO','Reprogramado',array[]::text[]),
 ('CLIMA','Condiciones naturales','EXTERNO','Reprogramado',array[]::text[]),
 ('DANO','Bulto dañado','LUCG','Novedad',array[]::text[]),
 ('REPROGRAMADO_DESTINATARIO','Reprogramado por el destinatario','DESTINATARIO','Reprogramado',array[]::text[]),
 ('OTRO','Otras novedades','OTRO','Novedad',array['Otros'])
on conflict (codigo) do update set
  categoria = coalesce(nullif(app.causas_novedad.categoria, ''), excluded.categoria),
  alias = app.causas_novedad.alias || array(select x from unnest(excluded.alias) x where x <> all(app.causas_novedad.alias));

-- Tipos de receptor: el alias es el valor de Signer Relationship de IMILE
insert into app.tipos_receptor (codigo, nombre, alias) values
 ('DESTINATARIO','Destinatario',array['En persona']),
 ('FAMILIAR','Familiar',array[]::text[]),
 ('HIJO','Hijo o hija',array['Hijo/Hija']),
 ('PADRE','Padre o madre',array['Padres']),
 ('AMIGO','Amigo',array['Amigo']),
 ('AUTORIZADO','Persona autorizada',array[]::text[]),
 ('PORTERIA','Portería',array['Concierge']),
 ('VECINO','Vecino',array['Vecino']),
 ('TIENDA','Tienda o establecimiento autorizado',array[]::text[]),
 ('OTRO','Otro receptor',array['otros'])
on conflict (codigo) do update set alias = app.tipos_receptor.alias || array(select x from unnest(excluded.alias) x where x <> all(app.tipos_receptor.alias));

insert into app.conceptos_cargo (codigo, nombre, sentido) values
 ('ENTREGA','Envío entregado','COBRO'),
 ('INTENTO','Intento fallido','COBRO'),
 ('DEVOLUCION','Devolución gestionada','COBRO'),
 ('MULTA_RETRASO','Multa por retraso','PAGO'),
 ('PERDIDO','Envío perdido','PAGO'),
 ('PAGO_ENTREGA','Pago al repartidor por entrega','PAGO'),
 ('DESCUENTO_FALTANTE','Descuento por faltante','COBRO')
on conflict (codigo) do nothing;

-- Motivos de bloqueo en bodega (B-04, valores iniciales por confirmar con bodega)
insert into app.motivos_bloqueo (codigo, nombre) values
 ('RETENIDO_POR_CUENTA','Retenido por solicitud de la cuenta'),
 ('DANO_EN_REVISION','Bulto dañado en revisión'),
 ('DATOS_INCOMPLETOS','Datos incompletos'),
 ('DIRECCION_EN_VERIFICACION','Dirección en verificación'),
 ('OTRO','Otro motivo')
on conflict (codigo) do nothing;

-- §1 pasos 2 y 3 de 3: toda causa queda con categoría y la columna pasa a not null (Pitfall 9)
update app.causas_novedad set categoria = 'Novedad' where categoria is null or categoria = '';
alter table app.causas_novedad alter column categoria set not null;
alter table app.causas_novedad drop constraint if exists causas_novedad_categoria_no_vacia;
alter table app.causas_novedad add constraint causas_novedad_categoria_no_vacia check (categoria <> '');
