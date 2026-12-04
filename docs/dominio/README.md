# Dominio de LUCG

Estado del documento: Listo para firma (fase 0.2), 2026-12-02. Las respuestas de las entrevistas son defaults adoptados por el desarrollador el 2026-12-02, sin entrevista a LUCG; quedan pendientes de confirmación de LUCG en el acta y siguen en [riesgos-abiertos.md](riesgos-abiertos.md).

Este directorio reúne el modelo de dominio que LUCG revisa y firma antes de construir el núcleo de envíos (fase 1.1).
Cada punto lleva una propuesta por defecto para que las entrevistas corrijan sobre algo concreto (D-03).

## Índice

- [estados.md](estados.md): los 21 estados del envío, con nombre, hito, grupo del panel y custodia típica.
- [transiciones.md](transiciones.md): matriz de transiciones por actor (USUARIO, SISTEMA y CONECTOR), eventos sin cambio de estado y casos de borde.
- [catalogos.md](catalogos.md): catálogos con códigos estables y descripciones editables.
- [reglas-imile.md](reglas-imile.md): reglas de negocio de la cuenta IMILE (plazos, semáforo, intentos).
- [riesgos-abiertos.md](riesgos-abiertos.md): riesgos y preguntas abiertas.
- [especificacion-migracion-1.1.md](especificacion-migracion-1.1.md): qué cambia en el esquema al llegar a 1.1.
- [entrevistas/guia.md](entrevistas/guia.md): guía para las entrevistas con gerencia, bodega, coordinación y liquidación.
- [acta/acta.md](acta/acta.md): acta de aprobación de la fase 0.2.

## Convención «por confirmar»

Todo punto abierto lleva una de estas cuatro marcas, con comillas latinas y sin otra variante:

- «por confirmar: gerencia»
- «por confirmar: bodega»
- «por confirmar: coordinación»
- «por confirmar: liquidación»

El área indica quién debe responder. Una marca se quita solo cuando LUCG confirma la respuesta y el acta la registra; un default adoptado por el desarrollador no la quita.

## Alcance

El acta de 0.2 firma estados, transiciones, catálogos y reglas. Las pantallas se firman al cierre de la fase 0.3.
Una vez firmada, la matriz de transiciones pasa a `apps/api/app/modules/envios/estados.py` en la fase 1.1.

## Política de datos (D-22)

Estos documentos son públicos en el repositorio. No contienen nombres de personas, teléfonos, documentos ni montos.
Los valores se nombran como parámetros (por ejemplo `semaforo_amarillo_horas`). Los datos reales viven en la carpeta
privada de LUCG.

## Informe ↔ dominio

| informe | término del informe | en el dominio | decisión |
|---|---|---|---|
| §1.2 | «Recibido en bodega» | estado RECIBIDO_BODEGA | D-10 |
| §1.2 | «En clasificación» | evento CLASIFICADO, no es un estado | D-07 |
| §1.2 | «Pendiente de reintento» | estado REPROGRAMADO con fecha acordada | D-08 |
| §1.2 | Indicadores del panel | grupos del panel de estados.md (partición); «Entrega urgente» y «PQR» son marcas | D-11 |
| §1.7 | Semáforo verde, amarillo y rojo | `semaforo_amarillo_horas` y fecha límite (reglas-imile.md) | D-16 |
| §1.8 | Categorías de novedad | `causas_novedad`: categoría y origen | D-18 |
| §1.8 | «3 intentos en 3 días» | `intentos_max` e `intentos_ventana_dias` | D-16 |
| glosario | «paquete» (palabra evitada) | envío o bulto, según el caso | skill lucg-dominio |
| §1.8 | «Debido al cliente» | «Debido al remitente» «por confirmar: gerencia» | D-18 |
| §3 | Envíos IMILE entregados en la aplicación de IMILE | sección CONECTOR de transiciones.md | D-09 |
| §1.2 | «Paquetes recibidos» | acumulado de eventos de recepción, no es un grupo | D-11 |
