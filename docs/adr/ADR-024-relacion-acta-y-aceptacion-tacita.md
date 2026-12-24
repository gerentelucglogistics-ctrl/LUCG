# ADR-024: Relación de llegada, acta de recepción congelada y aceptación tácita
**Estado:** Aceptada · **Fecha:** 2026-12-09 · **Deciden:** desarrollador principal (en nombre de LUCG) · Fase 2.3
(CONTEXT D-01..D-16)
**Enmendada por ADR-026 (2026-12-10): punto 11 y la identificación de lecturas.**

## Contexto
- R30 y R31 piden que una cuenta anuncie lo que entregará (relación de llegada), que bodega reciba bulto a bulto por
  escaneo contra esa relación y que las diferencias queden en un acta que la cuenta acepta o objeta.
- IMILE ya tiene su propio flujo: su archivo de llegada es su recepción (IMILE_LLEGADA → RECIBIDO_BODEGA) y la
  conciliación sigue por archivos (D-02). Sus importaciones (`app.importaciones`) alimentan el cierre de mes congelado
  (ADR-018) y el predicado «cuenta con conector IMILE».
- La matriz de estados (2.2, ADR-023) ya tiene RELACION_IMPORTADA, RECEPCION_ESCANEO, DIFERENCIA_RECEPCION y
  RECEPCION_CERRADA, pero la semántica de RECEPCION_CERRADA quedó pendiente (D-18 de 2.2) y no hay entidad de relación,
  acta ni notificación.
- La fase no puede agregar estados operativos ni filas a la matriz (D-10).

## Decisión
1. **Tablas propias, no `app.importaciones` (D-04, D-02).** `app.relaciones` (con `cuenta_id` y RLS) guarda la cuenta,
   el archivo original en Storage privado, la fecha anunciada de llegada y el estado; cada envío y bulto importado
   apunta a su relación. La importación sigue el patrón de ADR-014 (202, worker, `Idempotency-Key`, reporte por fila)
   pero no comparte tabla con IMILE, y rechaza cuentas con conector IMILE (D-03).
2. **Códigos estables.** Relación: `IMPORTANDO | ABIERTA | EN_RECEPCION | CERRADA | FALLIDA`. Acta:
   `EMITIDA | ACEPTADA_TACITA | OBJETADA | RESUELTA`, tipo `PRINCIPAL | COMPLEMENTARIA`. Renglón del acta:
   `RECIBIDO | FALTANTE | SOBRANTE | DANADO`. Notificación: `PENDIENTE | ENVIADA | FALLIDA`. Son catálogos de la
   recepción, no estados operativos del envío.
3. **Acta congelada con huella (patrón ADR-018).** Al cerrar, la API arma en una transacción, con candado de la
   relación y desde la base (no desde el navegador), el contenido del acta como JSON canónico y su
   `huella = sha256(json.dumps(contenido, sort_keys=True, separators=(",", ":"), default=str))`. Un trigger impide
   cambiar contenido, huella, número, relación, cuenta, datos de cierre y, una vez fijados, la ruta y el sha256 del PDF;
   los renglones no admiten UPDATE ni DELETE. Al leer se recalcula la huella; si no coincide, error `INTEGRIDAD_ACTA`.
   El PDF se genera después en el worker y se guarda una sola vez con su sha256; imprime la huella del contenido.
4. **Actas complementarias (D-11).** Una relación puede tener varias actas: la principal y las complementarias por
   bultos que llegan después. Cada una es inmutable, con su propia huella y su propio plazo de aceptación. Un bulto por
   recibir de una relación CERRADA que llega después se recibe en ella y la relación vuelve a `EN_RECEPCION`; su
   siguiente cierre emite un acta complementaria.
5. **RECEPCION_CERRADA (D-11, semántica que deja pendiente D-18 de 2.2).** Evento sin cambio de estado, uno por envío
   incluido en el acta, con actor = quien cerró e id derivado del acta y del envío (reprocesar no duplica). Se admite
   también desde `GUIA_CREADA` para el envío cuyos bultos son todos faltantes; no es una fila nueva de la matriz ni un
   estado nuevo.
6. **Faltantes sin FALTANTE (D-10).** Un bulto anunciado que no se escaneó al cerrar sigue por recibir (`GUIA_CREADA`,
   custodia de la cuenta) y el acta lo lista como faltante de recepción. No se usa el evento FALTANTE, que imputa a un
   custodio de LUCG que nunca lo tuvo.
7. **Sobrantes confirmados por el operador (D-08).** Una lectura que no pertenece a ninguna relación abierta de la
   cuenta no crea un sobrante sola: la consola lo ofrece y el operador lo confirma con observación y foto opcional. El
   sobrante es un renglón del acta y no crea envío.
8. **Aceptación tácita a 24 horas corridas (D-12).** El plazo corre desde que el proveedor de correo aceptó la
   notificación (`vence_en = enviada_en + 24 h`, horas corridas, no hábiles), no desde el cierre. Un periódico del
   worker con `ahora` inyectable marca `ACEPTADA_TACITA` el acta `EMITIDA` vencida, con actor SISTEMA. Sin destinatarios
   la notificación queda `FALLIDA` y el acta sigue `EMITIDA` sin plazo.
9. **Objeción y resolución sin estados operativos nuevos (D-12).** La cuenta objeta respondiendo el correo; el
   coordinador registra la objeción en la consola con la hora en que se recibió y el motivo, y el acta pasa a
   `OBJETADA` (también desde `ACEPTADA_TACITA` si la objeción llegó dentro del plazo). La resuelve con un texto y el acta
   pasa a `RESUELTA`. Ambas quedan en auditoría. Lo que implique sobre los envíos se hace con eventos existentes
   (CORRECCION por bulto, ANULADO, captura rápida en 2.4).
10. **Deshacer una lectura.** Antes de que el bulto entre en un acta, una lectura errónea se deshace con CORRECCION
    por bulto del coordinador (`envios.corregir`) a `GUIA_CREADA` con custodia de la cuenta. Nunca se borra el evento
    (regla 2).
11. **`fecha_limite` en la primera recepción (D-14).** La primera RECEPCION_ESCANEO del envío fija `fecha_limite` con
    `calcular_fecha_limite` y el contrato vigente ese día (ADR-021), con la hora del servidor de esa RECEPCION_ESCANEO
    (ADR-026; la del dispositivo se guarda como dato); las siguientes no lo mueven. Si una CORRECCION
    deshace todas las recepciones de un envío, la siguiente recepción es una nueva primera llegada y vuelve a fijar
    `fecha_limite`: decisión consciente.
12. **Dependencia nueva: fpdf2.** Es la única dependencia Python nueva de la fase (PDF del acta en el worker, Python
    puro).

## Enmienda (2026-12-24, fase 4.1, ADR-035)
El plazo de 24 horas y la aceptación tácita son solo del acta de recepción. El acta de devolución se congela con la misma
huella y la misma minimización de datos, pero no tiene plazo, objeción ni aceptación tácita: su prueba es el acta firmada
que se adjunta al recibo. Ver [ADR-035](ADR-035-devoluciones-lote-acta-y-recibo.md) §5, §7 y §8.

## Alternativas descartadas
- **Reutilizar `app.importaciones`:** mezclaría las relaciones con el cierre de mes IMILE (ADR-018) y contaminaría el
  predicado del conector.
- **Evento FALTANTE para los no escaneados:** imputa la pérdida a un custodio de LUCG que nunca tuvo el bulto.
- **Huella sobre los bytes del PDF:** el PDF lleva fecha e identificadores internos del generador; la huella del JSON
  canónico es estable y comparable con la de ADR-018.
- **WeasyPrint o Chromium para el PDF:** necesitan binarios del sistema (Pango/Cairo o un navegador) en la imagen del
  worker; fpdf2 basta para una tabla.

## Consecuencias
+ La recepción reusa `registrar_evento`, la matriz por bulto y la agregación de ADR-023 sin estados ni filas nuevas.
+ El acta es verificable: cualquiera puede recalcular la huella del contenido y cotejarla con la impresa en el PDF.
+ Por minimización (docs/legal/datos-personales.md), el acta y el correo no llevan nombre, teléfono ni dirección del
  destinatario: solo referencia, bultos y diferencias.
+ Para la compuerta H2 (D-15) hay una CLI de aceptación con reloj inyectado que se niega a correr en prod: aceptar
  antes de tiempo en prod sería saltarse el plazo.
− Un envío totalmente faltante sigue en `GUIA_CREADA` con custodia de la cuenta indefinidamente hasta que llegue o se
  anule; la consola lo lista como por recibir.
− El plazo de 24 horas corridas y la resolución de objeciones son propuestas «por confirmar: coordinación».
