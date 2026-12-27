# Runbook: primera hoja de ruta real en prod (fase 3.1)

Guía para gerencia y el coordinador la primera vez que LUCG arma una hoja de ruta con la plataforma: asignar bultos a un
repartidor y un vehículo, que el repartidor los reciba en su teléfono y registrar la salida. Solo se hace después de que
la fase 3.1 esté en prod y la compuerta de dev (`scripts/compuerta-3-1.sh`) haya pasado.
Decisiones: ADR-029. Glosario: `docs/glosario.md` (hoja de ruta, asignación, custodia, transferencia).

El orden completo del arranque de la operación está en [`arranque-mvp.md`](arranque-mvp.md).

## 1. Antes de la primera hoja (gerencia y coordinador, con un día de anticipación)

### Por cada repartidor (Consola › Liquidación › Repartidores y Consola › Administración › Usuarios)

- [ ] **Usuario ACTIVO vinculado a la ficha.** En Usuarios, el usuario del repartidor tiene el rol repartidor, está
  activo y está vinculado a su ficha. Sin usuario activo la consola no deja crear la hoja (`REPARTIDOR_SIN_USUARIO`):
  nadie podría recibir los bultos en el teléfono.
- [ ] **LICENCIA** cargada en la ficha con número, **categoría** (A1, A2, B1…) y fecha de vencimiento. Sin licencia
  vigente o con una categoría que no corresponde al vehículo, la hoja se rechaza.
- [ ] **Municipios** que atiende el repartidor. Con la lista vacía no hay avisos de zona; con la lista llena, la
  asignación avisa (sin bloquear) cuando un envío es de otro municipio.
- [ ] El repartidor inició sesión una vez en el driver de prod (enlace que le comparte el coordinador) y ve «Mi hoja
  de hoy». El teléfono necesita señal para recibir bultos.

### Por cada vehículo (Consola › Rutas › Vehículos › «Nuevo vehículo»)

- [ ] **Placa**, tipo, **capacidad en bultos** y **propietario** (LUCG, el repartidor o un tercero).
- [ ] **SOAT** y **RTM** (revisión técnico-mecánica) con su fecha de vencimiento. Ambos son requisito legal: con uno
  vencido el vehículo no sale (PR-14 para la RTM).
- [ ] **Categoría de licencia requerida** del vehículo (la del repartidor debe cubrirla).
- [ ] **Conductores autorizados** y, para cada repartidor que siempre usa el mismo vehículo, marcar ese vehículo como
  **vehículo por defecto** (uno solo por repartidor). La hoja toma el vehículo por defecto si no se elige otro.
- [ ] **Exportar la relación de vehículos** («Descargar relación de vehículos», XLSX) y guardarla donde gerencia guarda
  los soportes de habilitación (HP-03). El archivo tiene placas y nombres: no se comparte por chat ni se sube al repositorio.

## 2. El día de la ruta

1. **Crear la hoja.** Consola › Rutas › Hojas de ruta › «Nueva hoja»: repartidor, fecha (hoy por defecto; se puede
   preparar hasta 7 días antes) y vehículo. Hay una sola hoja por repartidor y día: si ya existe, la consola ofrece
   «Abrir la hoja existente».
2. **Si aparece «Requisito legal».** Por ejemplo «SOAT vencido · Requisito legal» o «La categoría de la licencia no
   corresponde al vehículo · Requisito legal»: la hoja no se crea con ese vehículo. **Cambiar el vehículo** por uno al
   día (o actualizar el documento en la ficha si el dato estaba mal cargado) y volver a crear. No hay forma de saltarse
   el bloqueo. Los avisos «por vencer» no bloquean: son para renovar a tiempo.
3. **Asignar por escaneo.** En la hoja, con el cursor en «Código del bulto o guía», leer cada bulto con el lector (modo
   teclado con sufijo Enter, como en la recepción). Cada lectura asignable queda asignada sola y la pantalla dice
   «Bulto asignado a esta hoja.» y «N de M bultos del envío en esta hoja».
   - **Avisos que no bloquean:** otro municipio, envío sin zona, envío vencido o que vence hoy, capacidad del vehículo
     superada, o el resto del envío en otra hoja. Se asigna igual; el coordinador decide si lo deja.
   - Bulto en otra hoja: la consola ofrece moverlo a esta. Bulto retenido o en otro estado: no se asigna.
   - Error de asignación: «Desasignar» en la fila (vuelve a quedar disponible en bodega; queda registrado).
4. **Recepción en el teléfono.** El repartidor abre «Mi hoja de hoy» en el driver, ve sus bultos en «Por recibir» y lee
   cada uno con la cámara (o «Escribir código»). El bulto pasa a «Recibidos»: desde ese momento está en su poder.
5. **Transferencia entre repartidores.** Si un bulto lo debe llevar otro repartidor, quien lo recibe lo lee en su
   teléfono; la pantalla dice «Lo tiene <nombre>» y pide tocar «Recibir». Necesita señal: sin red el driver muestra
   «Necesitas señal para recibir bultos» y no recibe nada.
6. **Registrar la salida.** En la hoja, «Registrar salida» (kilometraje opcional) y confirmar. Exige al menos un bulto
   recibido por el repartidor; avisa si quedan bultos asignados sin recibir y vuelve a revisar los requisitos legales.
   La hoja queda «En curso» con quién autorizó la salida y la hora. Después de la salida ya no se cambia el vehículo.

## 3. Qué no hace la plataforma (todavía o por diseño)

- **No registra rechazos de rutas ni mide repartidores.** No hay turnos, sanciones ni bloqueos por desempeño: el
  repartidor es contratista (PR-11, contrato realidad). La hoja solo registra qué lleva, en qué vehículo y quién autorizó.
- **Cierre de ruta (desde 3.4, ADR-033):** en la hoja, sección «Cierre de ruta»: bodega escanea cada bulto que vuelve,
  el coordinador confirma con observación el FALTANTE de lo que no volvió, quien recibe el dinero legaliza el recaudo y
  se registra el regreso del vehículo (kilometraje opcional); la hoja queda «Cerrada» solo sin bultos sin resolver.
- Las entregas y novedades se registran en el teléfono, también sin señal (fases 3.3 y 3.4).

## 4. Verificación previa en prod (jaras97)

El agente no toca prod. Antes de la primera hoja real, jaras97 confirma en Railway (servicio `api` de prod) que
`CORS_ORIGINS` (o `CORS_ORIGIN_REGEX`) incluye el origen del driver de prod. Prueba rápida: con un repartidor de
verdad, abrir el driver de prod y ver «Mi hoja de hoy» sin error de conexión. Si falla, agregar el origen, redesplegar
la API y repetir.

## 5. Supuesto pendiente del abogado

La jerarquía de licencias B/C (B1 ⊂ B2 ⊂ B3; C1 incluye B1, C2 incluye B2, C3 incluye B3) es supuesto pendiente del
abogado (PR-13). La de motos (A2 incluye A1) está verificada. Si el abogado la corrige, se ajusta el catálogo por
migración; mientras tanto, ante una duda con un carro o camioneta, el coordinador elige un conductor con la categoría
exacta del vehículo.
