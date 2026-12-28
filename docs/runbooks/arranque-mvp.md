# Runbook: arranque del MVP (IMILE, operación en paralelo y diez días)

Todo lo que hacen las personas desde que LUCG decide la fecha de arranque hasta cumplir los diez días de la compuerta H4.
Los pasos van en orden. Cada uno dice **Quién**, **Cómo** y **Resultado**.

- Este runbook no repite los demás: enlaza [`arranque-prod.md`](arranque-prod.md), [`primera-recepcion.md`](primera-recepcion.md),
  [`primera-hoja-ruta.md`](primera-hoja-ruta.md), [`copias.md`](copias.md), [`restauracion.md`](restauracion.md) e
  [`incidentes.md`](incidentes.md).
- **Prod lo toca siempre una persona.** El agente solo trabaja en dev y en local.
- Aquí no se escriben correos, teléfonos, claves ni datos de personas.

## Lo que LUCG debe completar antes de empezar

| Dato | Dónde se usa | Respuesta |
|------|--------------|-----------|
| Fecha de arranque | Todo este runbook | Por completar por LUCG |
| Teléfono de coordinación | Las tres guías, el reporte diario y `TELEFONO_COORDINACION` | Por completar por LUCG |
| A qué hora se carga el archivo de entregas de IMILE | Rutina diaria (paso 9) | Por completar por LUCG |
| Si el repartidor registra la entrega de IMILE en las dos aplicaciones, y en cuál primero | Guía del repartidor | Por completar por LUCG |

## 1. Requisitos

- **Quién:** jaras97, con gerencia de LUCG.
- **Cómo:** no se pasa al piloto hasta tener todo marcado.
  - [ ] Las fases hasta la 4.4 están promovidas a prod y aprobadas ([`arranque-prod.md`](arranque-prod.md)).
  - [ ] **Copias de prod activas** ([`copias.md`](copias.md)): servicio `respaldo` con horario y el monitor en verde.
  - [ ] **Una copia de prod restaurada** en una base aparte, con todo en ok
    ([`restauracion.md`](restauracion.md), «Ensayo»).
  - [ ] **Las 11 pruebas con teléfonos reales** de
    `.planning/phases/03.5-sincronizaci-n-idempotente-conflictos-bandeja-del-coordinado/03.5-HUMAN-UAT.md`, con un Android y
    un iPhone, contra dev. Se hacen dentro de la capacitación de los pilotos, siguiendo `03.5-H3-GUIA.md`, y se anota el
    resultado de cada una en ese mismo archivo. Sin ellas no empieza el piloto.
  - [ ] **Plan de pago:** prod pasa a plan de pago **antes de sumar a todos los repartidores**, o antes si Storage llega al
    **60 %** de la cuota (el servicio de copias avisa; [`copias.md`](copias.md), secciones 7 y 8).
  - [ ] Teléfono de coordinación escrito en las tres guías y cargado en `TELEFONO_COORDINACION`, en la API y el worker de
    prod ([`despliegue.md`](despliegue.md)).
  - [ ] Respondidas las preguntas de la tabla de arriba.
  - [ ] Correo de prod listo (SMTP de Auth en [`arranque-prod.md`](arranque-prod.md); actas en
    [`primera-recepcion.md`](primera-recepcion.md), sección 1).
  - [ ] La aplicación del repartidor de prod abre «Mi hoja de hoy» sin error de conexión
    ([`primera-hoja-ruta.md`](primera-hoja-ruta.md), sección 4).
- **Resultado:** lista completa. Lo que falte se anota con quién lo debe.

## 2. Datos de arranque

- **Quién:** jaras97 crea la cuenta IMILE y los primeros usuarios; el coordinador carga todo lo demás en la consola.
- **Cómo:** en este orden. La ficha del repartidor va antes que su usuario, porque la invitación la pide.

  De jaras97:
  - [ ] Cuenta IMILE y contrato ([`arranque-prod.md`](arranque-prod.md), paso 0).
  - [ ] Primeros usuarios: superadministrador y coordinadores ([`arranque-prod.md`](arranque-prod.md), paso 1).

  Del coordinador:
  - [ ] **Repartidores:** Consola › Liquidación › Repartidores › «Nuevo repartidor», con licencia, categoría, vencimiento y
    municipios ([`primera-hoja-ruta.md`](primera-hoja-ruta.md), sección 1).
  - [ ] **Tarifas:** en cada repartidor, «Nueva tarifa» con su fecha de vigencia.
  - [ ] **Usuarios:** Consola › Administración › Usuarios › «Invitar usuario», para bodega y repartidores. Al marcar el rol
    repartidor se elige su «Ficha de repartidor». Cada persona fija su clave desde el correo.
  - [ ] **Vehículos:** Consola › Rutas › Vehículos › «Nuevo vehículo», con SOAT, RTM, capacidad, propietario, conductores
    autorizados y vehículo por defecto.
- **Resultado:** cada repartidor tiene ficha, tarifa, usuario y vehículo. Con un documento vencido la hoja de ruta no se
  crea: se corrige ahora y no el día de la salida.

## 3. Práctica en dev

- **Quién:** el desarrollador siembra los datos (lo puede hacer el agente); practican coordinación, bodega y repartidores.
- **Cómo:**
  - La práctica se hace **en dev, nunca en prod**: lo registrado no se borra.
  - Sembrar **después de las 05:00 de Bogotá** del día de la práctica, con las variables que dice el encabezado de
    `scripts/sembrar-practica.sh` y una carpeta fuera del repositorio.
  - El script solo envía datos y claves a dev: la URL de la API debe ser `https://…-dev.lucglogistics.com` y la de Supabase
    la del proyecto de dev. Para comprobarlo consulta GitHub, así que hace falta `gh` con sesión iniciada. Con otro destino
    se detiene (código 3) sin enviar nada.

    ```bash
    just sembrar-practica-dev <carpeta> --usuarios
    ```

    Crea la cuenta «IMILE Práctica», cuatro repartidores, un vehículo, los archivos de IMILE ficticios y un PDF de rótulos
    para escanear. Repetirlo el mismo día no crea nada; otro día agrega solo su jornada.
  - Cada rol sigue su guía: [`guia-coordinacion.pdf`](../guias/guia-coordinacion.pdf),
    [`guia-bodega.pdf`](../guias/guia-bodega.pdf) y [`guia-repartidores.pdf`](../guias/guia-repartidores.pdf).
- **Resultado:** cada persona hizo los pasos de su guía de principio a fin, y los pilotos terminaron las 11 pruebas del
  paso 1.

## 4. La noche antes: todo vuelve a bodega

- **Quién:** coordinador y bodega, con todos los repartidores.
- **Cómo:** cada paquete que esté en la calle, de cualquier repartidor, vuelve a la bodega antes de terminar el día. Avisar
  con al menos un día de anticipación.
- **Resultado:** no queda ningún paquete fuera de la bodega.

## 5. Día del arranque: importar, cruzar y contar

- **Quién:** coordinador (importa y cierra el conteo) y bodega (escanea).
- **Cómo:**
  1. **Importar** en prod los archivos de IMILE del **mes anterior y del mes en curso**: primero las llegadas y después las
     entregas. Consola › IMILE › «Cargar archivo»; revisar en «Importaciones» que cada uno quede «Completada». Resolver las
     equivalencias pendientes ([`arranque-prod.md`](arranque-prod.md), paso 3).
     Las demás cuentas **no** cargan lo anterior: empiezan con su primera relación de llegada
     ([`primera-recepcion.md`](primera-recepcion.md)).
  2. **Esperar el cruce.** Abrir Consola › IMILE › «Cruce diario». Los días se miden solos, empezando por ayer; hoy no se
     mide. Con dos meses de archivos puede tardar un buen rato. Antes de registrar el inicio, algunos días viejos pueden
     quedar en «Falta el reconteo»: no frena nada.
  3. **Conteo total con la bodega quieta** (sin recepciones ni salidas): Consola › Bodega › Inventario › «Abrir conteo» ›
     «Toda la bodega». Bodega escanea cada bulto; el coordinador pulsa «Cerrar conteo»
     ([`primera-recepcion.md`](primera-recepcion.md), sección 10).
  4. **No encontrados:** buscarlos otra vez. Los que no aparezcan se retienen con «Retener como no ubicado» (motivo
     `NO_UBICADO`).
  5. **No identificados:** revisarlos uno por uno. Puede ser un rótulo mal leído o una llegada anterior al mes anterior, que
     no está en los archivos cargados. El conteo no crea envíos: se anota qué se hizo con cada uno.
  6. Guardar el PDF del conteo («Descargar PDF»).

  El conteo total se hace **una sola vez, hoy**. **No se repite durante el piloto:** daría como no encontrado lo que llevan
  quienes aún no usan la app.
- **Resultado:** archivos importados, conteo cerrado, no encontrados retenidos y no identificados revisados.

## 6. Piloto de una semana

- **Quién:** coordinador, bodega y **3 o 4 repartidores**, con **Android y iPhone** entre ellos.
- **Cómo:** los pilotos trabajan con la app según su guía. Los demás siguen como hoy; sus entregas se cierran con el archivo
  de IMILE, y salen aparte como **«Entregas sin hoja de ruta»** (no son diferencias). Desde el primer día se hace la rutina
  del paso 9. La primera hoja real sigue [`primera-hoja-ruta.md`](primera-hoja-ruta.md).
- **Resultado:** una semana de salidas y cierres registrados, y los problemas anotados. Si hay uno que impide operar, se
  resuelve antes de seguir ([`incidentes.md`](incidentes.md)).

## 7. Sumar a todos los repartidores

- **Quién:** jaras97 (plan de pago) y coordinador (capacitación).
- **Cómo:**
  1. jaras97 comprueba que prod **ya está en plan de pago** ([`copias.md`](copias.md), sección 8).
  2. Los demás repartidores practican (paso 3), tienen sus datos (paso 2) y empiezan a usar la app.
- **Resultado:** todos los repartidores reciben, entregan y registran novedades en la app.

## 8. Registrar el inicio de los diez días

- **Quién:** coordinador.
- **Cómo:** Consola › IMILE › «Cruce diario», caja «Diez días seguidos» › **«Registrar inicio»**. En «Primer día» va el primer
  día en que **todos** los repartidores usaron la app, no el primer día del piloto. Si se escogió mal, «Cambiar inicio», con
  el motivo. Si desde el inicio hubo un error de la plataforma, la fecha nueva tiene que ser posterior al día en que se
  corrigió. Por eso conviene revisar bien la **primera** fecha que se registra: a esa siempre se puede volver, pero una
  demasiado temprana deja dentro los errores del piloto.
- **Resultado:** la pantalla muestra la fecha de inicio. Los días anteriores salen como «Antes del inicio» y no suman.

## 9. Rutina diaria

- **Quién:** coordinador, todos los días de operación.
- **Cómo:**
  1. **Cargar los archivos de IMILE que lleguen hasta el día anterior** (llegada y entregas). También **después de un domingo
     o un festivo**: un día solo se compara cuando se ha cargado, después de terminado ese día, un archivo de cada tipo que
     llegue hasta él. Sin eso queda en «Faltan archivos de IMILE», no en «Sin movimiento». Si el día no tuvo movimientos y el
     archivo termina antes, se resuelve solo al cargar uno posterior.
  2. Abrir **«Cruce diario»** y entrar en cada día «Por explicar». La medición corre sola; si el día aún no aparece medido,
     volver más tarde.
  3. **Anotar la causa** de cada diferencia («Anotar causa»; [guía de coordinación](../guias/guia-coordinacion.pdf)).
  4. **Revisar las entregas sin hoja de ruta.** Después del inicio no rompen los días seguidos, pero si siguen apareciendo,
     alguien no está usando la app: hablar con esa persona y, si persiste, cambiar el inicio.
  5. **Revisar la bandeja de conflictos.** Una entrega que subió del teléfono después de cargar el archivo de IMILE queda ahí y
     no aparece en el cruce.
- **Resultado:** ningún día anterior queda por explicar.

## 10. Si hay un error de la plataforma

- **Quién:**
  - **Lo anota** el coordinador (o el superadministrador): en el día, «Anotar causa» › «Error de la plataforma», y avisa a
    jaras97.
  - **Lo corrige** el desarrollador, y llega a prod cuando jaras97 aprueba la promoción.
  - **Lo marca corregido** el superadministrador, y solo él: «Marcar error corregido», escribiendo qué se corrigió.
- **Cómo:** «Error de la plataforma» es cuando los datos estaban bien y la plataforma los perdió, los duplicó o los calculó
  mal. No se corrigen datos a mano: ver [`incidentes.md`](incidentes.md). Marcarlo corregido **apenas** la corrección esté
  en prod: cada día que se demora es un día que no suma.
- **Resultado:** el día del error, los días siguientes hasta la corrección y el día de la corrección **no suman**. Los días
  seguidos vuelven a empezar **el día siguiente**. El reinicio se mantiene aunque la diferencia desaparezca.

## 11. Diez días completos: marcar H4

- **Quién:** jaras97.
- **Cómo:** cuando «Cruce diario» muestre «Diez días seguidos completos el …», anotar la fecha en `.planning/STATE.md` y
  marcar la compuerta H4 en `.planning/ROADMAP.md`. **Solo con diez días reales de operación en prod**: ni la práctica ni los
  ensayos cuentan.
- **Antes de marcar:** en «Cruce diario», abrir cada día «Antes del inicio» que no sea del piloto; la lista sola no muestra un error
  cuya diferencia ya desapareció. Si alguno está «Por explicar» o tiene un error de la plataforma, preguntar por qué se dejó atrás y si el inicio se cambió. La plataforma no lo impide en dos casos:
  volver a la primera fecha registrada, y anotar el error cuando los diez días ya estaban completos.
- **Resultado:** H4 marcado con su fecha.

## Propuestas por confirmar con LUCG

**Ninguna de estas tres está decidida.** Son propuestas del plan; LUCG las confirma o las cambia antes del piloto.

| Tema | Propuesta (sin confirmar) | Respuesta de LUCG |
|------|---------------------------|-------------------|
| Soporte la primera semana | jaras97 disponible la primera semana del piloto y el primer día con todos en la app, por un solo canal acordado | Por completar |
| Plan de **vuelta atrás** | Si pasan **dos horas sin poder registrar salidas**, ese día se vuelve al proceso anterior (IMILE y Excel) y se siguen importando los archivos. Nada se borra | Por completar |
| Reporte diario de IMILE | **Apagado** hasta completar los diez días y tener el visto bueno de LUCG | Por completar |
