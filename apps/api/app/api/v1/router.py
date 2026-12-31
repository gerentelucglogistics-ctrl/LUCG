from fastapi import APIRouter

from app.api.v1 import diagnostico, health, yo
from app.modules.bodega import router as bodega
from app.modules.catalogos import router as catalogos
from app.modules.conectores.imile import router as importaciones_imile
from app.modules.conectores.imile import router_calidad, router_cierre
from app.modules.conflictos import router as conflictos
from app.modules.cruce import router as cruce
from app.modules.cuentas import router as cuentas
from app.modules.devoluciones import router as devoluciones
from app.modules.dispositivos import router as dispositivos
from app.modules.entregas import router as entregas
from app.modules.envios import router as envios
from app.modules.envios import router_seguimiento
from app.modules.etiquetas import router as etiquetas
from app.modules.hojas_ruta import router as hojas_ruta
from app.modules.hojas_ruta import router_repartidor
from app.modules.inventario import router as inventario
from app.modules.legal import router as legal
from app.modules.liquidacion import router as liquidacion
from app.modules.novedades import router as novedades
from app.modules.operacion import router as operacion
from app.modules.pqr import router as pqr
from app.modules.recepcion import router as recepcion
from app.modules.reportes import router_diarios, router_facturables
from app.modules.sync import router as sync
from app.modules.tarifas import router as tarifas
from app.modules.usuarios import router as usuarios
from app.modules.vehiculos import router as vehiculos

api_v1 = APIRouter(prefix="/api/v1")
api_v1.include_router(diagnostico.router)
api_v1.include_router(health.router)
api_v1.include_router(yo.router)
api_v1.include_router(envios.router)
api_v1.include_router(cuentas.router)
# Fase 5.1, ADR-040: tarifas de la cuenta (/cuentas/{cuenta_id}/tarifas y /tarifas).
api_v1.include_router(tarifas.router)
api_v1.include_router(legal.router)
api_v1.include_router(usuarios.router)
api_v1.include_router(usuarios.router_cuenta)
api_v1.include_router(catalogos.router)
api_v1.include_router(importaciones_imile.router)
api_v1.include_router(router_seguimiento.router)
api_v1.include_router(router_calidad.router)
api_v1.include_router(router_cierre.router)
api_v1.include_router(liquidacion.router_equivalencias)
api_v1.include_router(liquidacion.router_repartidores)
api_v1.include_router(liquidacion.router_liquidacion)
api_v1.include_router(recepcion.router)
api_v1.include_router(recepcion.router_actas)
api_v1.include_router(recepcion.router_capturas)
api_v1.include_router(etiquetas.router)
api_v1.include_router(bodega.router)
api_v1.include_router(inventario.router)
api_v1.include_router(vehiculos.router)
# Las rutas del repartidor (/hojas-ruta/mia...) van antes: que `mia` no se lea como {hoja_id}.
api_v1.include_router(router_repartidor.router)
api_v1.include_router(hojas_ruta.router)
# Teléfonos del repartidor (fase 3.2): /dispositivos y la revocación bajo /repartidores (permiso por ruta).
api_v1.include_router(dispositivos.router)
api_v1.include_router(dispositivos.router_repartidores)
# Cola del teléfono (fase 3.2, ADR-030 §3): /sync/eventos; 3.3 y 3.4 agregan tipos de ítem, no rutas.
api_v1.include_router(sync.router)
# Fase 3.3 (ADR-031): evidencias y prueba de entrega (/evidencias/{id}, /envios/{id}/entregas).
api_v1.include_router(entregas.router)
# Fase 3.4 (ADR-033 §7): lista «Novedades» y decisiones del coordinador (/novedades).
api_v1.include_router(novedades.router)
# Fase 3.5 (ADR-034 §6): bandeja de conflictos (/conflictos).
api_v1.include_router(conflictos.router)
# Fase 4.1, ADR-035: decisiones de devolución (/devoluciones).
api_v1.include_router(devoluciones.router)
# Fase 4.2, ADR-036: lista de facturables (/facturables).
api_v1.include_router(router_facturables.router)
# Fase 4.2, ADR-036: reporte diario (/reportes/diarios).
api_v1.include_router(router_diarios.router)
# Fase 4.3, ADR-037: PQR (/pqr).
api_v1.include_router(pqr.router)
# Fase 4.3, ADR-037: tablero «Operación» e indicadores (/operacion).
api_v1.include_router(operacion.router)
# Fase 4.4, ADR-038: cruce diario contra los archivos de IMILE (/cruce).
api_v1.include_router(cruce.router)
# El módulo desechable de la prueba de campo de 0.3 se retiró en 3.2 (D-21); sus tablas se borran en 3.5.
