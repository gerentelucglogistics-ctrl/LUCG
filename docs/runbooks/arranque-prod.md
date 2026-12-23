# Runbook: arranque en prod
Primer uso de la consola en prod tras cerrar la fase 1.5 (D-17, ADR-019). Cada paso dice quién y cómo. Sin datos personales
ni secretos aquí: los correos, la razón social y el NIT se escriben solo en el formulario de Actions.

## Antes de empezar (humano, una vez)
| Quién | Qué | Dónde |
|-------|-----|-------|
| jaras97 | Fase cerrada y promovida: `just promover-prod "<título>"` fusionado y `deploy-prod.yml` aprobado | GitHub |
| jaras97 | **SMTP propio** en Auth de prod con el dominio de LUCG. Sin él, el correo integrado de Supabase solo llega a miembros del equipo y las invitaciones terminan con código 3 | Supabase prod → Authentication → SMTP |
| jaras97 | Agregar `<web prod>/clave` (valor de la variable `URL_WEB_PROD`) a las Redirect URLs | Supabase prod → Authentication → URL Configuration |
| jaras97 | Verificar que el entorno `prod` tiene los secretos `SUPABASE_SECRET_KEY` y `SUPABASE_ACCESS_TOKEN` y la variable `SUPABASE_PROJECT_REF`; el agente no puede leerlos (A2) | GitHub → Settings → Environments → prod |
| jaras97 | Confirmar que las variables del repositorio `URL_WEB_PROD` y `URL_WEB_DEV` apuntan a la web (el workflow arma `/clave` con ellas) | GitHub → Settings → Variables |

Todas las corridas de prod: Actions → **Usuarios** → Run workflow, rama **`main`**, entorno **prod**. El workflow
rechaza prod desde otra rama. Luego jaras97 aprueba el entorno `prod`. El agente nunca dispara con entorno prod.

## Paso 0: cuenta IMILE y contrato
- **Quién:** jaras97.
- **Cómo:** Usuarios → `main`, entorno `prod`, modo `cuenta-imile`, `operador_razon_social` y `operador_nit` (formato
  `900123456-7`) del operador habilitado del contrato con IMILE. Aprobar el entorno.
- **Resultado:** el log dice `cuenta IMILE: creada|ya existía; contrato: creado|ya vigente`. Repetirlo no duplica nada.
  El contrato queda SUBCONTRATISTA con las reglas por defecto (plazo 2 días, fin de día, multa y flete sin valor).
- **Si falla:** la validación rechaza razón social con caracteres fuera de la lista o NIT mal formado; corregir y repetir.
- **Nombre de la cuenta:** el nombre debe empezar por «IMILE» **antes de su primera carga** (este paso la crea como
  `IMILE`). Una cuenta ALIADO con otro nombre y sin importaciones no usa el conector: no ve la sección IMILE de la consola
  y la carga responde 409 `CUENTA_SIN_CONECTOR`. Administración lo muestra en Cuentas, en «Usa conector IMILE». Después de
  la primera importación el nombre deja de importar.
- **Cuenta inactiva:** no sale en el selector del encabezado y sus datos no se ven en la consola. No se borran:
  reactivarla desde Administración, en Cuentas, devuelve el acceso.

## Paso 1: usuarios internos (D-16)
- **Quién:** jaras97.
- **Cómo:** Usuarios → `main`, entorno `prod`, modo `usuario`, `correo`, `rol`, `enlace` activado.
  1. jaras97 como `superadministrador` primero.
  2. Uno o dos coordinadores con rol `coordinador`, una corrida por persona.
- Cada persona recibe el correo, abre el enlace y fija su clave en `/clave`; después entra por `/login`.
- **Código 3:** Supabase no pudo enviar el correo, falta el SMTP propio (ver «Antes de empezar»).
- Repetir con el mismo correo cambia el rol y manda un enlace nuevo; con `enlace` desactivado solo cambia el rol.

## Paso 2: repartidores y tarifas
- **Quién:** coordinador.
- **Cómo:** consola → `/consola/repartidores`: crear cada repartidor y su tarifa con fecha de vigencia.

## Paso 3: primer mes
- **Quién:** coordinador.
1. Cargar los archivos de IMILE en `/consola/imile/carga` y revisar el estado en `/consola/imile/importaciones`.
2. Seguir el tablero en `/consola/imile`.
3. Resolver las equivalencias de DA en `/consola/imile/equivalencias` (confirmar, no liquidable o reasignar).
4. Revisar la liquidación del mes en `/consola/liquidacion`.

## Paso 4: cierre de mes
- **Quién:** coordinador o superadministrador.
- **Cómo:** `/consola/imile/cierre`, con la verificación previa en verde.
- **Es irreversible:** no hay reapertura y el reporte cerrado no se recalcula (ADR-018). Revisar el paso 3 antes de cerrar.

## Referencias
ADR-019 (provisión), ADR-018 (cierre congelado), ADR-013 (promoción a prod), `.github/workflows/usuarios.yml`.
