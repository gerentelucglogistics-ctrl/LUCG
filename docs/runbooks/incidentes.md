# Runbook: incidentes
Severidades: S1 bodega o repartidores no pueden operar; S2 función degradada con alternativa; S3 defecto sin impacto operativo.
- S1: contingencia en papel (planilla numerada), aviso a coordinación, `/incident-response` para triage, estado cada 30 min, postmortem sin culpas en 48 h.
- Fuentes: Sentry (errores), `/health`, logs de la plataforma, Supabase (métricas), bandeja de sincronización.
- Nunca corregir datos a mano en producción: evento CORRECCION o migración revisada.

## Copia de seguridad fallida o que no corrió

S2 mientras la operación siga bien: se puede trabajar, pero no hay copia nueva. La avisa Sentry › Crons, monitor `respaldo`,
con un correo; falta confirmar quién lo recibe (jaras97).

- **Falló** (la corrida terminó con error) o **no corrió** (no llegó el aviso a su hora): seguir
  [`copias.md`](copias.md), sección 7, y lanzar la corrida el mismo día.
- **«quedan N archivos sin copiar»** o **«Storage: N % de la cuota»**: también en la sección 7.
- Si además hay un daño en la base o en los archivos, es S1: [`restauracion.md`](restauracion.md). No borrar el proyecto
  dañado ni las copias.
