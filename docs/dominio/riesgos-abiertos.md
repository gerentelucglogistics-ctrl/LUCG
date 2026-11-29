# Riesgos abiertos del dominio

Decisión D-04: si LUCG no responde un punto antes de firmar, queda el valor por defecto editable (en `contratos.reglas` o en el catálogo) y se anota aquí como riesgo abierto. Un punto abierto no bloquea la firma. Cuando se resuelve, `estado` pasa a `resuelto` y se anota la respuesta.

Los puntos de estados y transiciones salen de `estados.md` y `transiciones.md` (plan 01); el plan 07 vuelve a contar las marcas «por confirmar» de todos los documentos.

| punto | valor por defecto | dónde vive | a quién | estado |
|---|---|---|---|---|
| Hitos por estado (qué evento marca cada estado) | Los propuestos en estados.md | estados.md | coordinación | abierto |
| Nombres propuestos de estados | Los del glosario sin sinónimos | estados.md | gerencia | abierto |
| Partición del panel de estados | La propuesta en estados.md | estados.md | coordinación | abierto |
| Recogida de guía ya creada | Se permite asociar a la guía existente | transiciones.md | bodega | abierto |
| Viaje troncal entre bodegas | Un solo tramo, sin estado intermedio | transiciones.md | coordinación | abierto |
| Diferencia aceptada al recibir | Se registra la diferencia y se acepta con nota | transiciones.md | bodega | abierto |
| Devolución desde diferencia | Se permite iniciar devolución desde una diferencia | transiciones.md | coordinación | abierto |
| Destino fuera de cobertura | Fila válida marcada fuera_cobertura | transiciones.md | gerencia | abierto |
| Reintento en la misma salida | Se permite un reintento antes de volver a bodega | transiciones.md | coordinación | abierto |
| Faltante que aparece después | Se registra evento y vuelve a su estado previo | transiciones.md | bodega | abierto |
| Casos de borde del conector IMILE | Fila marcada y enviada a revisión | transiciones.md | coordinación | abierto |
| Subzonas dentro de cada municipio | Una zona por municipio | catálogo zonas | bodega | abierto |
| Nombre «Debido al remitente» (informe: «Debido al cliente») | Debido al remitente | catálogo causas_novedad | gerencia | abierto |
| Origen de DANO | LUCG | catálogo causas_novedad | bodega | abierto |
| Alias de Signer Relationship en receptores | Los propuestos en catalogos.md | catálogo tipos_receptor | coordinación | abierto |
| Tarifa del repartidor por cuenta | Una tarifa por repartidor, sin variar por cuenta | tarifas_repartidor (1.1) | liquidación | abierto |
| Plazo y corte del contrato | 2 días calendario, corte 23:59 America/Bogota | contratos.reglas (plazo_dias, plazo_habiles, plazo_corte) | gerencia | abierto |
| Multa por retraso | tipo null, valor null (sin cálculo) | contratos.reglas (multa) | gerencia | abierto |
| Días de riesgo de perdido | null (sin alerta) | contratos.reglas (riesgo_perdido_dias) | gerencia | abierto |
| Intentos máximos y ventana | 3 intentos en 3 días | contratos.reglas (intentos_max, intentos_ventana_dias) | gerencia | abierto |
| Umbral del semáforo amarillo | 24 horas | contratos.reglas (semaforo_amarillo_horas) | gerencia | abierto |
| Exportaciones IMILE de ruta, fallidos y devoluciones | Solo llegada y entregas | conector IMILE | gerencia | abierto |
