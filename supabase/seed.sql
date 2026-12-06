-- Seed solo local y de pruebas: datos ficticios, nunca reales. Los catálogos viven en la migración 0005 (ADR-010).

-- Solo local/CI: en el alojado la contraseña la fija el humano por SQL Editor (runbook H-2).
alter role lucg_api password 'lucg_api';

-- Cuenta IMILE (aliado): 2 días calendario con corte al final del día, 3 intentos en 3 días (fase 0.2; por confirmar con el contrato)
insert into app.cuentas (id, tipo, nombre) values ('00000000-0000-0000-0000-000000000001','ALIADO','IMILE') on conflict do nothing;
-- Contrato y operador responsable ficticios, solo local; en dev y prod el contrato lo carga 1.4/1.5.
-- Reglas explícitas: el seed corre después de las migraciones, así que trae también las claves de 0007
-- (flete_por_envio y controles_calidad por defecto). Multa y flete en null: ningún monto inventado (D-09).
-- Idempotente como la cuenta de arriba: correr el seed dos veces no crea un segundo contrato vigente.
-- vigente_desde en la fecha de Bogotá (no current_date en UTC): de 19:00 a 24:00 de Bogotá el contrato quedaba vigente
-- desde mañana y la importación local respondía CUENTA_SIN_CONTRATO.
insert into app.contratos (cuenta_id, vigente_desde, modalidad_legal, operador_responsable, reglas)
select '00000000-0000-0000-0000-000000000001', (now() at time zone 'America/Bogota')::date, 'SUBCONTRATISTA',
  '{"razon_social":"Operador habilitado ficticio","nit":"000000000-0"}',
  '{"intentos_max":3,"intentos_ventana_dias":3,"plazo_dias":2,"plazo_habiles":false,"plazo_corte":"fin_de_dia","multa":{"tipo":null,"valor":null},"riesgo_perdido_dias":null,"semaforo_amarillo_horas":24,"pqr_plazo_habiles":15,"pqr_recurso_plazo_habiles":15,"evidencias_requeridas":["foto"],"receptores_permitidos":["DESTINATARIO","FAMILIAR","HIJO","PADRE","AMIGO","AUTORIZADO","PORTERIA","VECINO","OTRO"],"firma_delegada_permitida":false,"recaudo_permitido":false,"evento_facturable":"ENTREGADO","flete_por_envio":null,"controles_calidad":{"WEB_SIN_APP":{"activo":true},"SIN_COORDENADAS":{"activo":true},"MISMO_PUNTO":{"activo":true,"max_por_dia":5,"radio_m":20},"RAFAGA":{"activo":true,"min_segundos":60},"RECEPTOR_OTROS_SIN_NOMBRE":{"activo":true},"FUERA_HORARIO":{"activo":true,"desde":"06:00","hasta":"21:00"},"OFFLINE_TARDIO":{"activo":true,"max_horas":6},"MUNICIPIO_DISTINTO":{"activo":true}}}'
where not exists (select 1 from app.contratos where cuenta_id = '00000000-0000-0000-0000-000000000001');
