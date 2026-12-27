# ADR-039: Copias cifradas fuera de Supabase
**Estado:** Aceptada · **Fecha:** 2026-12-26 · **Deciden:** desarrollador principal (en nombre de LUCG) · Fase 4.4
(CONTEXT D-16..D-19, con la enmienda del 2026-12-26 a D-16) · Complementa ADR-008 (ambientes) y ADR-013 (promoción a prod)

## Contexto
- Prod está en el plan gratuito de Supabase, sin copias propias del proveedor que LUCG pueda usar, y las copias de Supabase
  de cualquier plan **no incluyen los objetos de Storage**.
- N03 pide respaldo diario y restauración probada. D-19: la restauración se ensaya con una copia de dev en una base aparte,
  comparando conteos y midiendo el tiempo.
- Las copias llevan datos personales (destinatarios, firmas, fotos).
- Cada apartado dice **quién decidió**: «usuario» es una decisión cerrada en el contexto de la fase; «plan» es una elección
  del plan de la fase, que se puede revertir.

## Decisión

### §1. Qué se copia y cuándo (usuario, D-16)
- La **base completa, cada día**: esquemas `app`, `public`, `supabase_migrations`, `auth` y `storage`, con `pg_dump -Fc`.
  Antes de subir se comprueba que el volcado se puede leer (`pg_restore -l`). Nunca en una sola tubería: un volcado cortado
  parecería bueno.
- De Storage, **solo los archivos que falten** en la copia (fotos, firmas, actas, reportes y originales de IMILE).

### §2. Dos interruptores (usuario, D-16 enmendada)
- `COPIAR_BASE` y `COPIAR_ARCHIVOS`, cada uno por separado.
- **Al pasar a plan de pago se apaga solo `COPIAR_BASE`.** La copia de archivos sigue, porque las copias de Supabase no los
  incluyen.
- Los dos en 0 es una configuración inválida.

### §3. Destino: Backblaze B2 a nombre de LUCG
- El usuario decidió (D-17): copias cifradas, en un almacenamiento externo aparte de Supabase y a nombre de LUCG, con capa
  gratuita. **Cambiar de servicio es costoso:** hay que mover copias y credenciales.
- El plan eligió Backblaze B2 por la llave limitada a un bucket y el bloqueo de objetos documentados. La región se elige al
  crear la cuenta y no se cambia.
- El bucket es privado, con **bloqueo de objetos**, y la llave del trabajo **lista y escribe, sin leer ni borrar**. Con
  rclone esa llave mínima no se ha probado; qué hacer si no alcanza está en `docs/runbooks/copias.md`.
- El script solo conoce una ruta de rclone (`DESTINO`), así que el proveedor queda aislado.

### §4. Cifrado: `age` con dos destinatarios (plan)
- Cada copia se cifra para **dos llaves públicas**; cualquiera de las dos privadas la abre por separado.
- Una la guarda **gerencia de LUCG** y la otra **jaras97**, cada una fuera de línea, en un gestor de contraseñas y con copia
  impresa. Las privadas nunca van a GitHub, Railway, Supabase, B2 ni al repositorio. El trabajo solo conoce las públicas:
  quien lo comprometa no puede leer copias viejas.
- **Si se pierde una:** se genera otra, se cambian los destinatarios y las copias viejas siguen abriendo con la que queda.
- **Si se pierden las dos:** las copias anteriores son irrecuperables. Se generan llaves nuevas y ese mismo día se lanza una
  copia completa.
- Cada trimestre, cada custodio descifra una copia (N03).

### §5. Dónde corre: servicio `respaldo` con cron en Railway (plan)
- **No en GitHub Actions.** El entorno `prod` pide aprobación en cada corrida: cada noche esperaría a jaras97, y una corrida
  en espera además bloquea las promociones. Sacar los secretos de ese entorno los dejaría al alcance de la rama `dev`, que el
  bot fusiona sin revisión humana, en un repositorio público.
- Tampoco en el worker de la API: metería en la API un rol que salta RLS, y un trabajo largo frena los demás.
- Las variables las carga una persona en Railway. El código se despliega con la aprobación normal de cada fase.
- **El horario, el reinicio y la región viven en el servicio**, no en un `railway.json`, que este proyecto no aplica
  (desviación 2 de `00.1-10-SUMMARY.md`). Se comprueban **leyéndolos de vuelta**: reinicio «Never», la región del worker y el
  horario `0 6 * * *` en UTC (01:00 en Bogotá, antes del reporte de las 7:00).
- El mismo servicio existe primero en dev y produce la copia del ensayo de D-19.

### §6. Rol de la base: `lucg_respaldo` (plan)
- `login`, `bypassrls` y `pg_read_all_data`, con las transacciones en solo lectura por defecto. No puede escribir ni borrar.
- La migración lo crea **sin contraseña**; en prod la pone una persona, igual que con `lucg_api`.
- Sin `bypassrls`, `pg_dump` falla por la RLS. Si el Supabase alojado no deja crear el rol con `bypassrls`, el volcado usaría
  la cuenta `postgres`, con más privilegio en el servicio: se anota aquí antes de desplegar.

### §7. Clave para bajar los archivos (plan)
- Los archivos se bajan por la **API de Storage** con una clave secreta **propia del servicio** (`sb_secret_…`, llamada
  `respaldo`), que se puede borrar sola sin tocar la de la API.
- Si las comprobaciones en dev (plan 03 de la fase) dicen que no sirve, se usa la de la API, por referencia de Railway.
- **Riesgo que queda, sin suavizarlo:** el rol de la base es de solo lectura, pero **esta clave no lo es**. Salta RLS y
  **puede escribir y borrar en Storage**. No se encontró una clave de solo lectura documentada; las llaves S3 de Supabase
  tampoco lo son. Quien tome el servicio puede alterar o borrar los archivos de prod.
- Se mitiga con: imagen fijada por digest, código de solo lectura (GET y HEAD), clave aparte que se revoca sola y bloqueo de
  objetos en la copia. Ninguna de estas medidas le quita a la clave el permiso.
- **Un objeto que no baja no frena a los demás ni se pierde de vista:** queda marcado como pendiente, se reintenta cada noche
  y la corrida **termina en error** hasta que se copie.

### §8. Aviso (plan)
- **Sentry Crons:** el trabajo avisa al empezar y al terminar, bien o mal. Si no llega ningún aviso a su hora, Sentry avisa
  que **no corrió**: un trabajo que no arranca no puede avisar por sí mismo.
- El trabajo avisa además cuando Storage llega al 60 % de la cuota (§11).
- Los avisos y los registros no llevan datos de personas, direcciones de conexión ni claves.

### §9. Retención (plan, propuesta)

| Qué | Retención propuesta |
|---|---|
| Base, diaria | 30 días |
| Base, primer día del mes | 12 meses |
| Evidencias (fotos y firmas) | 3 años |
| Documentos (originales, actas y reportes) | 10 años |

- Los plazos de archivos siguen los de `docs/legal/datos-personales.md`. Los de la base son una propuesta que LUCG debe
  decidir (`docs/dominio/riesgos-abiertos.md`).
- El bloqueo de objetos es corto, de 7 a 30 días: protege de un borrado malicioso sin impedir una supresión pedida por un
  titular.

### §10. Restaurar, sin modo de solo lectura (plan)
- **`READ_ONLY` no se construye.** Bloquear los métodos de escritura no bastaría: algunos GET escriben y el worker escribe
  solo cada pocos minutos.
- Para restaurar, una persona **detiene el worker y la API** en Railway, restaura en un **proyecto nuevo** (no encima del
  dañado), compara conteos, cambia las variables y arranca la API y después el worker. Así se conserva la evidencia.
- La app del repartidor no pierde registros: sin API, los eventos quedan en la cola del teléfono. La consola no permite ni
  consultar mientras tanto.
- Restaurar no es solo `pg_restore`: hay que reponer permisos, el disparador de usuarios, las contraseñas y los archivos. Los
  pasos y sus comprobaciones están en `docs/runbooks/restauracion.md`.

### §11. Paso a plan de pago (usuario, D-18)
- Prod pasa a plan de pago **antes de sumar a todos los repartidores**, o **antes si Storage llega al 60 %** de la cuota. Es
  requisito del runbook de arranque.
- Motivo: en el peor caso, las fotos de las entregas llenarían la cuota gratuita en cerca de una semana.
- Con el proyecto ya bloqueado por cuota no se puede copiar: por eso el aviso es al 60 %.
- Ese día se pone `COPIAR_BASE=0` y `COPIAR_ARCHIVOS` se queda en 1 (§2).

## Límites conocidos
- Los archivos nuevos desde la última corrida, y los registros de la base desde el último volcado, se pierden si prod se daña
  antes de la corrida siguiente.
- La llave mínima de B2 con rclone no se ha probado.
- Cifrar antes de subir reduce el riesgo, pero no quita la obligación de tratar a Backblaze como subencargado: validar con
  abogado.

## Alternativas descartadas
- **Cloudflare R2:** no se comprobó que ofrezca la llave sin borrado y el bloqueo de objetos.
- **`restic`:** su clave es simétrica; el trabajo tendría la llave que abre todas las copias.
- **`supabase db dump`:** necesita Docker dentro del contenedor.
- **Llaves S3 de Supabase:** son también de acceso total y van por otro protocolo.
- **Entorno de GitHub sin revisor o secretos del repositorio:** `deploy-prod.yml` lo prohíbe.

## Consecuencias
+ Hay copia de la base y de los archivos fuera de Supabase, que solo abren dos personas.
+ Que la copia falle, o no corra, se sabe.
− Un servicio más, con una clave que puede escribir en Storage.
− Si se pierden las dos llaves privadas, las copias no sirven.
