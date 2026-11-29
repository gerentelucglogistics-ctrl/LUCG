-- Seed de catálogos (local y pruebas). Nunca datos reales.

-- Solo local/CI: en el alojado la contraseña la fija el humano por SQL Editor (runbook H-2).
alter role lucg_api password 'lucg_api';

insert into app.municipios (codigo, nombre, alias) values
 ('05045','APARTADÓ', array['APARTADO']),
 ('05147','CAREPA', array['CAREPA']),
 ('05172','CHIGORODÓ', array['CHIGORODO']),
 ('05480','MUTATÁ', array['MUTATA']),
 ('05490','NECOCLÍ', array['NECOCLI']),
 ('05665','SAN PEDRO DE URABÁ', array['SAN PEDRO DE URABA']),
 ('05659','SAN JUAN DE URABÁ', array['SAN JUAN DE URABA']),
 ('05051','ARBOLETES', array['ARBOLETES']),
 ('05837','TURBO', array['TURBO'])
on conflict (codigo) do nothing;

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

-- Los nombres cambiaron en la fase 0.2: se actualizan sobre una base sembrada antes (seed solo local)
insert into app.causas_novedad (codigo, nombre, origen) values
 ('AUSENTE','Destinatario ausente','DESTINATARIO'),
 ('NO_CONTACTABLE','No contactable','DESTINATARIO'),
 ('RECHAZADO','Rechazado','DESTINATARIO'),
 ('DIRECCION_INCORRECTA','Dirección incorrecta','REMITENTE'),
 ('ZONA_RIESGO','Zona peligrosa','EXTERNO'),
 ('CLIMA','Condiciones naturales','EXTERNO'),
 ('DANO','Bulto dañado','LUCG'),
 ('REPROGRAMADO_DESTINATARIO','Reprogramado por el destinatario','DESTINATARIO'),
 ('OTRO','Otras novedades','OTRO')
on conflict (codigo) do update set nombre = excluded.nombre;

insert into app.tipos_receptor (codigo, nombre) values
 ('DESTINATARIO','Destinatario'),('FAMILIAR','Familiar'),('HIJO','Hijo o hija'),('PADRE','Padre o madre'),
 ('AMIGO','Amigo'),('AUTORIZADO','Persona autorizada'),('PORTERIA','Portería'),('VECINO','Vecino'),
 ('TIENDA','Tienda o establecimiento autorizado'),('OTRO','Otro receptor')
on conflict (codigo) do nothing;

insert into app.conceptos_cargo (codigo, nombre, sentido) values
 ('ENTREGA','Envío entregado','COBRO'),('INTENTO','Intento fallido','COBRO'),('DEVOLUCION','Devolución gestionada','COBRO'),
 ('MULTA_RETRASO','Multa por retraso','PAGO'),('PERDIDO','Envío perdido','PAGO'),
 ('PAGO_ENTREGA','Pago al repartidor por entrega','PAGO'),('DESCUENTO_FALTANTE','Descuento por faltante','COBRO')
on conflict (codigo) do update set nombre = excluded.nombre;

-- Cuenta IMILE (aliado): 2 días calendario con corte al final del día, 3 intentos en 3 días (fase 0.2; por confirmar con el contrato)
insert into app.cuentas (id, tipo, nombre) values ('00000000-0000-0000-0000-000000000001','ALIADO','IMILE') on conflict do nothing;
insert into app.contratos (cuenta_id, vigente_desde, reglas) values
 ('00000000-0000-0000-0000-000000000001', current_date,
  '{"intentos_max":3,"intentos_ventana_dias":3,"plazo_dias":2,"plazo_habiles":false,"plazo_corte":"fin_de_dia","multa":{"tipo":null,"valor":null},"riesgo_perdido_dias":null,"semaforo_amarillo_horas":24,"evidencias_requeridas":["foto"],"receptores_permitidos":["DESTINATARIO","FAMILIAR","HIJO","PADRE","AMIGO","AUTORIZADO","PORTERIA","VECINO","OTRO"],"firma_delegada_permitida":false,"recaudo_permitido":false,"evento_facturable":"ENTREGADO"}');
