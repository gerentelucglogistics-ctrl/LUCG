# ADR-038: Cruce diario independiente y días seguidos
**Estado:** Aceptada · **Fecha:** 2026-12-26 · **Deciden:** desarrollador principal (en nombre de LUCG) · Fase 4.4
(CONTEXT D-06..D-10 y D-14, con las aclaraciones del 2026-12-26 a D-08 y D-14) · Complementa ADR-004 (eventos inmutables),
ADR-014 (importación), ADR-015 (derivados recalculables y marca de agua), ADR-028 (conteo), ADR-032 (una entrega cuenta una
vez), ADR-036 (reconteo) y ADR-037 (entregas sin hoja de ruta)

## Contexto
- La compuerta del hito H4 pide diez días de operación seguidos sin diferencias sin explicar (D-07, D-08).
- La plataforma importa los mismos Excel de IMILE contra los que se compara. Si el cruce reutiliza la importación, solo
  prueba que la importación funcionó.
- Sin estados operativos ni tipos de evento nuevos. El cruce es un documento: no registra eventos ni cambia envíos.
- Los apartados dicen lo que decidió el usuario (D-06 a D-10 y D-14) y las reglas que de ello se siguen. Lo que escogió el
  plan y se puede revertir está aparte, en «Elecciones reversibles del plan».

## Decisión

### §1. Tres fuentes, y por qué el cruce no es circular (D-06)
Cada día de Bogotá se comparan tres fuentes:

| Fuente | De dónde sale | Qué puede detectar |
|---|---|---|
| Archivos de IMILE | El original guardado en Storage, releído por código propio (`app/modules/cruce`), con su `sha256` comprobado | Lo que IMILE dice que llegó y que se entregó |
| Plataforma | El estado al cierre del día, derivado de los eventos con `envios.pasos` | Una importación incompleta o una derivación errada |
| Bodega y repartidores | Registros propios que no vienen del conector: recepción, clasificación, bloqueos, custodia, novedades, retorno, entregas en la app y lecturas de conteo | Lo que LUCG vio y no está en ningún archivo, o al revés |

- El módulo **no importa el conector** (`conectores.imile`) ni lee `app.importacion_filas`. Una prueba sobre el árbol de
  código lo impide. Otra prueba hace que el importador omita filas y exige que el cruce las reporte.
- El lector propio llama a `reset_dimensions()` antes de recorrer cada hoja: un Excel con la dimensión mal escrita se lee a
  medias sin ningún error, y dos lectores con el mismo defecto coincidirían.
- Se leen **todas** las importaciones de la cuenta, también las FALLIDA: un archivo que la importación no pudo terminar sigue
  diciendo lo que dice.

### §2. Conceptos y las diez situaciones
Los conceptos son LLEGADAS, ENTREGAS, PENDIENTES, RECONTEO y ARCHIVO. Una diferencia es una guía, un concepto y una de estas
diez situaciones:

| Situación | Concepto | Regla |
|---|---|---|
| ARCHIVO_SIN_PLATAFORMA | Llegadas, entregas | La guía está en un archivo y no en la plataforma (en entregas, el envío no existe) |
| PLATAFORMA_SIN_ARCHIVO | Llegadas, entregas | La plataforma la tiene ese día y ningún archivo la trae. En entregas, solo si no hay entrega en la app |
| IMILE_ENTREGADA_PLATAFORMA_NO | Entregas | El archivo la da por entregada y la plataforma no |
| APP_SIN_ARCHIVO | Entregas | Entregada en la app y sin entrega en ningún archivo |
| VISTO_SIN_ARCHIVO | Llegadas | Bodega o un conteo la vieron y ningún archivo trae su llegada |
| FECHA_DISTINTA | Llegadas, entregas | Las fuentes la tienen en días distintos, también si la app la registró después que IMILE. Sale una sola vez, en el día del archivo |
| PENDIENTE_DISTINTO | Pendientes | Pendiente en una fuente y no en la otra al cierre |
| RECONTEO_NO_COINCIDE | Reconteo | El reconteo de ADR-036 no coincide con lo derivado |
| FILA_ILEGIBLE | Archivo | Una fila del original no se pudo leer (guía u hora) |
| HISTORIA_ILEGIBLE | El que se estaba comparando | La historia del envío no se puede derivar: se muestra, nunca se salta en silencio |

Reglas que evitan diferencias falsas o silencios:

- Una CORRECCION que deshace una entrega la deshace **en el día de esa entrega**, se registre cuando se registre.
- Una entrega propia que IMILE confirma cuenta una sola vez (ADR-032).
- Un envío devuelto, siniestrado o anulado **no** es diferencia de pendientes: IMILE no lo informa.
- Un pendiente distinto sale **solo el primer día**: solo si el día anterior coincidía y la guía no tiene ya otra diferencia.
  No sale cuando las dos fuentes tienen la entrega en días distintos: esa ya es FECHA_DISTINTA, en el día del archivo.
- Una fila ilegible **sí** es diferencia: no puede desaparecer. Va al último día de su archivo; si el archivo no tiene
  ninguna hora legible, o ese último día es posterior a la carga, va al día en que se cargó. Sin guía legible, la llave es
  `archivo <8 caracteres del sha> fila <n>`.
- Una lectura de conteo NO_IDENTIFICADO solo cuenta como «visto» si su código es una guía de los archivos de la cuenta.

### §3. Cobertura y operación: dos preguntas distintas
**Cobertura: ¿se puede comparar el día D?** Se responde por tipo de archivo (llegada y entregas):

- Un archivo cubre D solo si **se cargó después del cierre de D** y su rango abarca D.
- Si ninguno lo abarca, D queda cubierto en cero solo cuando uno cargado después del cierre **llega hasta D o más allá** y
  nada de ese tipo se movió ese día.
- En cualquier otro caso, D queda EN_ESPERA.
- Un archivo que termina antes de D no dice nada de D, aunque se haya cargado después. Un archivo ilegible no cubre nada.
  Un archivo del día D cargado a mitad del día tampoco lo cubre, aunque traiga filas de ese día.

**Operación (`hubo_operacion`): ¿ese día hubo trabajo?** Es verdadero si ese día quedó algún registro **de operación**: hechos
de los archivos, eventos de la plataforma, de bodega o de repartidores (aunque sean solo clasificación, visitas fallidas o
cambios de custodia) y lecturas de conteo. Se cuenta por la hora del hecho, no por la de carga. No depende de la cobertura.

D-08 habla de días **de operación**, así que lo contable no cuenta. La lista de exclusión es cerrada y vive en un solo sitio:

| No es operación | Por qué |
|---|---|
| `CARGO_GENERADO` | Lo escribe solo el sistema, con la hora en que corre |
| La `CORRECCION` que reversa un cargo | Es un ajuste de dinero, no trabajo sobre el envío |

Sin esa lista, importar un domingo el archivo del sábado volvería operativo el domingo. Los eventos de la importación no
entran en la lista porque llevan la hora del archivo. **Un tipo de evento nuevo hace fallar una prueba** hasta que alguien lo
clasifique como operación o no.

### §4. Mediciones de solo agregar
- Cada medición del día es una fila nueva **solo si cambia la huella** de su contenido y sus diferencias (ADR-015). Lleva su
  motivo (primera, archivo de llegada, archivo de entregas, evento tardío o manual) y el resultado de ese momento.
- La vigente es la última; las anteriores son el historial. Nada se edita ni se borra: la base lo impide.
- Un archivo nuevo mide solo los días que afecta. Un periódico con marca de agua y margen de 6 horas recoge los registros que
  llegan tarde del teléfono. Hoy y los días futuros no se miden, y ningún texto promete una hora.
- El periódico encola hasta 200 días por vuelta: primero el de ayer y luego los atrasados, del más antiguo al más nuevo. Una
  acumulación grande no demora el dato del día.
- También repite, a lo sumo una vez por hora, los días que esperan su reconteo y los trabajos que agotaron sus reintentos: una
  base caída un minuto no deja un día con su resultado viejo.
- Un día no se congela por fecha: un archivo muy tardío puede cambiar un día viejo.

### §5. Resultado del día y días seguidos (D-07, D-08)
El resultado se decide en este orden; el primero que se cumple gana:

| Orden | Resultado | Cuándo |
|---|---|---|
| 1 | EN_ESPERA («Faltan archivos de IMILE») | El día no está cubierto |
| 2 | ERROR_PLATAFORMA | Hay diferencias y alguna tiene esa causa, corregida o no |
| 3 | POR_EXPLICAR | Hay alguna diferencia sin causa, incluida la del reconteo |
| 4 | EXPLICADO | Todas las diferencias tienen causa |
| 5 | SIN_MOVIMIENTO | **Sin ninguna diferencia y sin operación** |
| 6 | SIN_DIFERENCIAS | Sin ninguna diferencia, con operación |

Cualquier diferencia gana sobre SIN_MOVIMIENTO. Varias diferencias de la misma guía, concepto y situación son **una sola**,
con todos sus valores a la vista, y una causa explica la fila entera.

Cuatro casos que fijan la regla:

- (a) Un día con solo clasificación, visitas fallidas o cambios de custodia **sí tuvo operación**.
- (b) Un día con una entrega en la app que el archivo fecha al día siguiente **también** tuvo operación; la diferencia de
  fecha sale en el día del archivo.
- (c) Un domingo quieto con RECONTEO_NO_COINCIDE, HISTORIA_ILEGIBLE, PLATAFORMA_SIN_ARCHIVO o PENDIENTE_DISTINTO queda por
  explicar y **frena** los días seguidos.
- (d) Un domingo en el que solo se importó el archivo del sábado y se generaron sus cargos es SIN_MOVIMIENTO una vez cubierto.

**Efecto en los días seguidos.** Cada día lleva un solo código, el primero de esta tabla cuya condición se cumple:

| Orden | Código | Cuándo |
|---|---|---|
| 1 | ANTES_DEL_INICIO | El piloto y todo día anterior al inicio, o sin inicio registrado (D-10) |
| 2 | NO_SUMA | Sin movimiento, o explicado en un día sin operación: ni suma ni interrumpe |
| 3 | REINICIA | El día tiene un error de la plataforma, corregido o no |
| 4 | NO_SUMA | Posterior a un día con error, hasta el día en que se corrige, **incluido** |
| 5 | DETIENE | Tiene diferencias sin causa |
| 6 | POR_DEFINIR | En espera, o posterior a un día en espera o por explicar |
| 7 | SUMA | Sin diferencias o explicado, en un día con operación |

- Los días entre el error y su corrección, incluido el de la corrección, **no suman**; los días seguidos vuelven a empezar el
  día siguiente (D-08, aclarado el 2026-12-26).
- Un día sin movimiento no suma ni interrumpe. Un día sin operación cuyas diferencias ya se explicaron tampoco suma, porque
  los diez son días de operación.
- Un día sin medición se comporta como en espera. El número no se detiene en diez.
- Todo lo calcula el servidor con una función pura; la consola solo pinta códigos.

### §6. Causas y corrección de errores
- Las causas son un catálogo de códigos estables: ARCHIVO_TARDIO, REGISTRO_TARDIO, ERROR_OPERACION, ERROR_IMILE,
  ERROR_PLATAFORMA y OTRA, con nota obligatoria de al menos 10 caracteres y sin datos personales.
- La causa tiene **llave propia** (cuenta, día, guía, concepto y situación): sigue vigente en la medición siguiente si la
  diferencia sigue, y si desaparece queda en el historial.
- Una causa se corrige con motivo, en una fila nueva; la anterior queda.
- **Salir de ERROR_PLATAFORMA y marcar el error como corregido son solo del superadministrador.** Si no, cambiar la causa
  rescataría unos días seguidos que ya se habían roto.
- Un error está corregido solo si la corrección es posterior a la última causa ERROR_PLATAFORMA vigente de ese día: si después
  de corregido se anota otro error ese día, **vuelve a quedar sin corregir**. Cambiar solo la nota de un error no es otro error: vale la hora en que se anotó esa causa.
  Salir de ERROR_PLATAFORMA y volver a ella sí lo es.
- **El reinicio no depende de que la diferencia siga** (aclarado el 2026-12-26). Al arreglar el fallo, la medición siguiente
  puede salir sin esa diferencia y el día, «Sin diferencias»; su efecto sigue siendo REINICIA (D-08). Por eso el error de un
  día se lee de **todas** sus causas cuya última versión sea ERROR_PLATAFORMA, estén o no en la medición vigente.
- Se puede anotar la misma causa a todas las diferencias sin causa de un filtro, en una transacción, con
  `Idempotency-Key`; si el día se midió de nuevo, no se anota nada.

### §7. Inicio y logro (D-10)
- Los diez días cuentan desde que **todos** los repartidores usan la app, no durante el piloto. Ese primer día lo **registra
  una persona** en la consola; cambiarlo es otra fila con motivo. La plataforma no lo deduce, porque el dato no está en ella.
- Cambiar el inicio **no puede dejar atrás un error de la plataforma** (aclarado el 2026-12-28): si hubo uno desde el
  inicio que se registró primero, el nuevo tiene que ser posterior al día en que se corrigió. Vale para todos los roles: si no, moverlo
  rescataría días que D-08 no deja sumar. Los errores del piloto, anteriores a ese inicio, no cuentan, y siempre se
  puede volver a él. Un error que se anote **después** de mover el inicio en uno de los días que quedaron atrás cuenta igual:
  el avance vuelve a cero hasta que se corrija.
- Al completar los diez se guarda el logro en una tabla de solo agregar y **no se retira**, aunque un archivo tardío cambie
  después un día. Ese día se ve en la lista y en su aviso.

### §8. Entregas sin hoja de ruta (D-14)
Van **siempre aparte** y nunca son una diferencia: antes del inicio, mientras haya repartidores sin app, y **también durante
los diez días** (aclarado el 2026-12-26). Son las de ADR-037. El runbook de arranque pide revisar esa cifra a diario y, si
persiste, cambiar el inicio.

### §9. Reconteo sin correos
El reconteo de 4.2 (ADR-036) se corre **en memoria** sobre la foto del día, con las 00:00 de Bogotá como inicio del tramo. El
resultado queda en la medición del cruce. **Nunca escribe** reportes, sus eventos ni notificaciones, y **no enciende el
reporte de IMILE**. Si el día ya tiene reporte emitido, se usa su reconteo guardado.

### §10. Permisos
`cruce.ver` (lista y detalle) y `cruce.anotar` (causas e inicio): superadministrador y coordinador. `cruce.corregir_error`:
solo superadministrador (D-09). Ámbito `lucg`; bodega, repartidor y los roles externos no tienen ninguno. Las tablas nuevas
tienen `cuenta_id` y RLS solo interna.

## Elecciones reversibles del plan (no las decidió el usuario)
Veredicto de los supuestos de la UI-SPEC:

| N.º | Supuesto | Veredicto |
|---|---|---|
| S-1 | El coordinador puede elegir «Error de la plataforma» | Se adopta |
| S-2 | Una causa se corrige con motivo y la anterior queda | Se adopta con un ajuste: salir de ERROR_PLATAFORMA es solo del superadministrador (§6) |
| S-3 | Un archivo tardío vuelve a medir el día y las mediciones anteriores quedan | Se adopta (§4) |
| S-4 | La causa se conserva si la diferencia sigue | Se adopta (§6) |
| S-5 | Una persona registra el primer día | Se adopta (§7) |
| S-6 | El superadministrador marca el error corregido | Se adopta (§6) |
| S-7 | Un día por explicar detiene el avance; lo posterior queda por definir | Se adopta (§5) |
| S-8 | No se congela por fecha y el logro no se retira | Se adopta (§4, §7) |
| S-9 | El reconteo sale sin encender el reporte | Confirmado (§9) |

S-10 y S-11 ya no son supuestos: los resolvió el usuario (aclaraciones de D-14 y D-08).

Además:

- SIN_MOVIMIENTO exige, por la cobertura de §3, **un archivo de cada tipo, cargado después del cierre, que llegue hasta ese
  día**. Sin él, «no hubo operación» sería una suposición.
- Los nombres de las diez situaciones y de los conceptos.
- `DIAS_RECONTEO`: cuántos días anteriores al inicio se recuentan. Vale **7** (el valor inicial era 35; medido en el plan 17,
  abajo). Desde el inicio registrado se recuentan todos, y un reconteo pendiente deja el día en espera.

## Volumen medido (N01, plan 17)
60 días con 2.000 llegadas y 2.000 entregas al día, en local. Las cifras están en la verificación de la fase 4.4, «Volumen».

- Recontar es lo caro. El reporte de 4.2 toma las entregas **registradas** desde el día que se recuenta, así que en la carga
  inicial, en la que todo se registra el mismo día, cada recuento lee la cuenta entera: un día recontado llegó a 71 s. Sin
  recuento, el día tomó entre 5 y 13 s.
- Con 35 días de recuento la carga de dos meses no cabía en 20 minutos (35 × ~70 s ya son 40). Con 7 tomó 14 minutos.
  Siete cubren una semana de registros tardíos en los días anteriores al inicio. Un día más viejo que se vuelva a medir
  queda con el reconteo PENDIENTE, que antes del inicio no detiene nada.
- En el día a día, un día reciente con recuento tomó 7 s.
- La plataforma se lee por la **hora del hecho**: los envíos terminados antes de dos días antes del día medido no se leen,
  aunque se hayan registrado después. Antes, en la carga inicial, cada día leía la cuenta entera (hasta 89 s por día).
- El logro (§7) no se guarda, tampoco al medir, mientras un día desde el inicio se vea comparado con el reconteo pendiente o
  esté en la cola o midiéndose otra vez.
- El worker lo guarda en una transacción corta aparte, después de confirmar la medición y con el candado de la cuenta: la foto
  con la que se mide puede tener más de un minuto, y un error anotado entretanto no se vería.

## Límites conocidos
- En la carga inicial, los 7 días recientes pasan de 20 s cada uno (hasta 71 s) por el recuento. El worker corre una tarea a
  la vez: una importación espera a lo sumo a que termine el día en curso.
- Volver a medir un día desde el inicio cuesta más cuanto más viejo es (26 s con 59 días), porque el recuento lee todo lo
  registrado desde entonces.
- Una lectura de conteo de un envío terminado antes de la ventana y que no está en los archivos del día sale sin el estado
  del envío.
- Las dos vías de lectura comparten openpyxl: un defecto de la librería no lo vería ninguna.
- Una entrega de la app que se sincroniza cuando el archivo de IMILE ya la dio por entregada no entra como registro: va a la
  bandeja de conflictos y el cruce no la ve, así que su fecha distinta no sale.
- Un error de la plataforma puede quedar atrás de dos formas: si es anterior al primer inicio registrado y se vuelve a ese
  inicio, o si se anota cuando el logro ya se guardó. El runbook `arranque-mvp.md` pide revisarlo antes de marcar H4.
- Un archivo que nadie cargó solo se nota si bodega o la app se movieron ese día.
- Una lectura NO_IDENTIFICADO de un conteo no tiene cuenta y queda en el conteo.
- Un original que Storage no encuentra se vuelve a buscar una vez al día, hasta cinco intentos, y mientras tanto no cubre
  nada.
- Lo que lleva un repartidor que aún no usa la app figura en bodega (D-14): el cruce no lo ve en la calle.
- Tras el inicio, un repartidor que dejara de usar la app no rompe los días seguidos; solo se ve en las entregas sin hoja.
- El reconteo hereda los límites de ADR-036 §7: «coincide» no prueba que los datos estén completos.
- IMILE no entrega un archivo de pendientes: la cifra se deduce de llegadas sin entrega en los archivos cargados (mes en
  curso y anterior, D-03).

## Alternativas descartadas
- **Comparar la plataforma con `importacion_filas`** o reutilizar el lector del conector: es circular.
- **Encender el reporte de IMILE** con un correo falso para obtener el reconteo.
- **Sobrescribir la medición** cuando llega un archivo tardío: se perdería lo que decía antes.
- **Guardar la causa en la diferencia:** la medición siguiente crea filas nuevas y se perdería.

## Consecuencias
+ Un error de importación o de derivación se ve sin esperar a que alguien reclame.
+ El historial de cada día se puede defender: quién explicó qué y cuándo.
− Un segundo lector de los archivos de IMILE que hay que mantener cuando cambie su formato.
− Un error corregido tarde cuesta todos los días intermedios.
