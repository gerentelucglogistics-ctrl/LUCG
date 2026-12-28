
export type Json = string | number | boolean | null | { [key: string]: Json | undefined } | Json[]

export type Database = {
  
  "app": {
          Tables: {
            "aceptaciones_legales": {
                  Row: {
                    "aceptado_en": string,"aceptado_en_dispositivo": string | null,"cuenta_id": string | null,"hash_texto": string,"id": string,"texto_codigo": string,"usuario_id": string,"version": string
                  }
                  ComputedFields: never
                  Insert: {
                    "aceptado_en"?: string,"aceptado_en_dispositivo"?: string | null,"cuenta_id"?: string | null,"hash_texto": string,"id"?: string,"texto_codigo": string,"usuario_id": string,"version": string
                  }
                  Update: {
                    "aceptado_en"?: string,"aceptado_en_dispositivo"?: string | null,"cuenta_id"?: string | null,"hash_texto"?: string,"id"?: string,"texto_codigo"?: string,"usuario_id"?: string,"version"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "aceptaciones_legales_cuenta_id_fkey"
      columns: ["cuenta_id"]
isOneToOne: false
      referencedRelation: "cuentas"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "aceptaciones_legales_texto_codigo_version_fkey"
      columns: ["texto_codigo","version"]
isOneToOne: false
      referencedRelation: "textos_legales"
      referencedColumns: ["codigo","version"]
    },{
      foreignKeyName: "aceptaciones_legales_usuario_id_fkey"
      columns: ["usuario_id"]
isOneToOne: false
      referencedRelation: "usuarios"
      referencedColumns: ["id"]
    }
                  ]
                },"acta_renglones": {
                  Row: {
                    "acta_id": string,"bulto_id": string | null,"causa": string | null,"codigo_bulto": string | null,"cuenta_id": string,"envio_id": string | null,"foto_sha256": string | null,"id": string,"novedad_id": string | null,"observacion": string | null,"orden": number,"origen": string | null,"referencia": string | null,"tipo": string
                  }
                  ComputedFields: never
                  Insert: {
                    "acta_id": string,"bulto_id"?: string | null,"causa"?: string | null,"codigo_bulto"?: string | null,"cuenta_id": string,"envio_id"?: string | null,"foto_sha256"?: string | null,"id"?: string,"novedad_id"?: string | null,"observacion"?: string | null,"orden": number,"origen"?: string | null,"referencia"?: string | null,"tipo": string
                  }
                  Update: {
                    "acta_id"?: string,"bulto_id"?: string | null,"causa"?: string | null,"codigo_bulto"?: string | null,"cuenta_id"?: string,"envio_id"?: string | null,"foto_sha256"?: string | null,"id"?: string,"novedad_id"?: string | null,"observacion"?: string | null,"orden"?: number,"origen"?: string | null,"referencia"?: string | null,"tipo"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "acta_renglones_acta_id_fkey"
      columns: ["acta_id"]
isOneToOne: false
      referencedRelation: "actas_recepcion"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "acta_renglones_bulto_id_fkey"
      columns: ["bulto_id"]
isOneToOne: false
      referencedRelation: "bultos"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "acta_renglones_cuenta_id_fkey"
      columns: ["cuenta_id"]
isOneToOne: false
      referencedRelation: "cuentas"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "acta_renglones_envio_id_fkey"
      columns: ["envio_id"]
isOneToOne: false
      referencedRelation: "envios"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "acta_renglones_novedad_id_fkey"
      columns: ["novedad_id"]
isOneToOne: false
      referencedRelation: "recepcion_novedades"
      referencedColumns: ["id"]
    }
                  ]
                },"actas_recepcion": {
                  Row: {
                    "aceptada_en": string | null,"cerrada_en": string,"cerrada_por": string,"cierre_eventos_en": string | null,"contenido": NonNullable<Json>,"creado_en": string,"cuenta_id": string,"estado": string,"huella": string,"id": string,"numero": number,"objecion_motivo": string | null,"objecion_recibida_en": string | null,"objecion_registrada_por": string | null,"pdf_ruta": string | null,"pdf_sha256": string | null,"relacion_id": string,"resolucion": string | null,"resuelta_en": string | null,"resuelta_por": string | null,"tipo": string,"vence_en": string | null
                  }
                  ComputedFields: never
                  Insert: {
                    "aceptada_en"?: string | null,"cerrada_en": string,"cerrada_por": string,"cierre_eventos_en"?: string | null,"contenido": NonNullable<Json>,"creado_en"?: string,"cuenta_id": string,"estado"?: string,"huella": string,"id"?: string,"numero": number,"objecion_motivo"?: string | null,"objecion_recibida_en"?: string | null,"objecion_registrada_por"?: string | null,"pdf_ruta"?: string | null,"pdf_sha256"?: string | null,"relacion_id": string,"resolucion"?: string | null,"resuelta_en"?: string | null,"resuelta_por"?: string | null,"tipo": string,"vence_en"?: string | null
                  }
                  Update: {
                    "aceptada_en"?: string | null,"cerrada_en"?: string,"cerrada_por"?: string,"cierre_eventos_en"?: string | null,"contenido"?: NonNullable<Json>,"creado_en"?: string,"cuenta_id"?: string,"estado"?: string,"huella"?: string,"id"?: string,"numero"?: number,"objecion_motivo"?: string | null,"objecion_recibida_en"?: string | null,"objecion_registrada_por"?: string | null,"pdf_ruta"?: string | null,"pdf_sha256"?: string | null,"relacion_id"?: string,"resolucion"?: string | null,"resuelta_en"?: string | null,"resuelta_por"?: string | null,"tipo"?: string,"vence_en"?: string | null
                  }
                  Relationships: [
                    {
      foreignKeyName: "actas_recepcion_cuenta_id_fkey"
      columns: ["cuenta_id"]
isOneToOne: false
      referencedRelation: "cuentas"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "actas_recepcion_relacion_id_fkey"
      columns: ["relacion_id"]
isOneToOne: false
      referencedRelation: "relaciones"
      referencedColumns: ["id"]
    }
                  ]
                },"auditoria": {
                  Row: {
                    "accion": string,"actor_id": string | null,"cuenta_id": string | null,"hora": string,"id": number,"motivo": string | null,"objeto": string,"objeto_id": string | null,"valor_anterior": Json | null,"valor_nuevo": Json | null
                  }
                  ComputedFields: never
                  Insert: {
                    "accion": string,"actor_id"?: string | null,"cuenta_id"?: string | null,"hora"?: string,"id"?: number,"motivo"?: string | null,"objeto": string,"objeto_id"?: string | null,"valor_anterior"?: Json | null,"valor_nuevo"?: Json | null
                  }
                  Update: {
                    "accion"?: string,"actor_id"?: string | null,"cuenta_id"?: string | null,"hora"?: string,"id"?: number,"motivo"?: string | null,"objeto"?: string,"objeto_id"?: string | null,"valor_anterior"?: Json | null,"valor_nuevo"?: Json | null
                  }
                  Relationships: [
                    {
      foreignKeyName: "auditoria_cuenta_id_fkey"
      columns: ["cuenta_id"]
isOneToOne: false
      referencedRelation: "cuentas"
      referencedColumns: ["id"]
    }
                  ]
                },"bodegas": {
                  Row: {
                    "activo": boolean,"actualizado_en": string,"codigo": string,"creado_en": string,"id": string,"municipio_codigo": string | null,"nombre": string,"principal": boolean
                  }
                  ComputedFields: never
                  Insert: {
                    "activo"?: boolean,"actualizado_en"?: string,"codigo": string,"creado_en"?: string,"id"?: string,"municipio_codigo"?: string | null,"nombre": string,"principal"?: boolean
                  }
                  Update: {
                    "activo"?: boolean,"actualizado_en"?: string,"codigo"?: string,"creado_en"?: string,"id"?: string,"municipio_codigo"?: string | null,"nombre"?: string,"principal"?: boolean
                  }
                  Relationships: [
                    {
      foreignKeyName: "bodegas_municipio_codigo_fkey"
      columns: ["municipio_codigo"]
isOneToOne: false
      referencedRelation: "municipios"
      referencedColumns: ["codigo"]
    }
                  ]
                },"bultos": {
                  Row: {
                    "codigo": string,"cuenta_id": string,"custodia_id": string | null,"custodia_tipo": Database["app"]['Enums']["tipo_custodia"],"dimensiones": Json | null,"envio_id": string,"estado": Database["app"]['Enums']["estado_operativo"],"hoja_ruta_id": string | null,"id": string,"peso": number | null
                  }
                  ComputedFields: never
                  Insert: {
                    "codigo": string,"cuenta_id": string,"custodia_id"?: string | null,"custodia_tipo"?: Database["app"]['Enums']["tipo_custodia"],"dimensiones"?: Json | null,"envio_id": string,"estado"?: Database["app"]['Enums']["estado_operativo"],"hoja_ruta_id"?: string | null,"id"?: string,"peso"?: number | null
                  }
                  Update: {
                    "codigo"?: string,"cuenta_id"?: string,"custodia_id"?: string | null,"custodia_tipo"?: Database["app"]['Enums']["tipo_custodia"],"dimensiones"?: Json | null,"envio_id"?: string,"estado"?: Database["app"]['Enums']["estado_operativo"],"hoja_ruta_id"?: string | null,"id"?: string,"peso"?: number | null
                  }
                  Relationships: [
                    {
      foreignKeyName: "bultos_cuenta_id_fkey"
      columns: ["cuenta_id"]
isOneToOne: false
      referencedRelation: "cuentas"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "bultos_envio_id_fkey"
      columns: ["envio_id"]
isOneToOne: false
      referencedRelation: "envios"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "bultos_hoja_ruta_id_fkey"
      columns: ["hoja_ruta_id"]
isOneToOne: false
      referencedRelation: "hojas_ruta"
      referencedColumns: ["id"]
    }
                  ]
                },"calculos_calidad": {
                  Row: {
                    "calculado_en": string,"cuenta_id": string,"dia": string,"entregas": number,"hallazgos": number,"huella_umbrales": string,"llegadas": number,"marca_eventos": string | null
                  }
                  ComputedFields: never
                  Insert: {
                    "calculado_en"?: string,"cuenta_id": string,"dia": string,"entregas": number,"hallazgos": number,"huella_umbrales": string,"llegadas": number,"marca_eventos"?: string | null
                  }
                  Update: {
                    "calculado_en"?: string,"cuenta_id"?: string,"dia"?: string,"entregas"?: number,"hallazgos"?: number,"huella_umbrales"?: string,"llegadas"?: number,"marca_eventos"?: string | null
                  }
                  Relationships: [
                    {
      foreignKeyName: "calculos_calidad_cuenta_id_fkey"
      columns: ["cuenta_id"]
isOneToOne: false
      referencedRelation: "cuentas"
      referencedColumns: ["id"]
    }
                  ]
                },"cargos": {
                  Row: {
                    "cantidad": number,"concepto": string,"creado_en": string,"cuenta_id": string,"envio_id": string,"evento_entrega_id": string,"fecha_entrega": string,"hora_entrega": string,"id": string,"motivo": string | null,"municipio_codigo": string | null,"periodo": string,"periodo_entrega": string,"repartidor_id": string | null,"revierte_cargo_id": string | null,"semana_iso": string,"tarifa_id": string | null,"valor": number,"valor_unitario": number,"version": number
                  }
                  ComputedFields: never
                  Insert: {
                    "cantidad": number,"concepto": string,"creado_en"?: string,"cuenta_id": string,"envio_id": string,"evento_entrega_id": string,"fecha_entrega": string,"hora_entrega": string,"id": string,"motivo"?: string | null,"municipio_codigo"?: string | null,"periodo": string,"periodo_entrega": string,"repartidor_id"?: string | null,"revierte_cargo_id"?: string | null,"semana_iso": string,"tarifa_id"?: string | null,"valor": number,"valor_unitario": number,"version": number
                  }
                  Update: {
                    "cantidad"?: number,"concepto"?: string,"creado_en"?: string,"cuenta_id"?: string,"envio_id"?: string,"evento_entrega_id"?: string,"fecha_entrega"?: string,"hora_entrega"?: string,"id"?: string,"motivo"?: string | null,"municipio_codigo"?: string | null,"periodo"?: string,"periodo_entrega"?: string,"repartidor_id"?: string | null,"revierte_cargo_id"?: string | null,"semana_iso"?: string,"tarifa_id"?: string | null,"valor"?: number,"valor_unitario"?: number,"version"?: number
                  }
                  Relationships: [
                    {
      foreignKeyName: "cargos_concepto_fkey"
      columns: ["concepto"]
isOneToOne: false
      referencedRelation: "conceptos_cargo"
      referencedColumns: ["codigo"]
    },{
      foreignKeyName: "cargos_cuenta_id_fkey"
      columns: ["cuenta_id"]
isOneToOne: false
      referencedRelation: "cuentas"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "cargos_envio_id_fkey"
      columns: ["envio_id"]
isOneToOne: false
      referencedRelation: "envios"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "cargos_evento_entrega_id_fkey"
      columns: ["evento_entrega_id"]
isOneToOne: false
      referencedRelation: "eventos"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "cargos_id_fkey"
      columns: ["id"]
isOneToOne: true
      referencedRelation: "eventos"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "cargos_municipio_codigo_fkey"
      columns: ["municipio_codigo"]
isOneToOne: false
      referencedRelation: "municipios"
      referencedColumns: ["codigo"]
    },{
      foreignKeyName: "cargos_periodo_fkey"
      columns: ["periodo"]
isOneToOne: false
      referencedRelation: "periodos_liquidacion"
      referencedColumns: ["periodo"]
    },{
      foreignKeyName: "cargos_repartidor_id_fkey"
      columns: ["repartidor_id"]
isOneToOne: false
      referencedRelation: "repartidores"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "cargos_revierte_cargo_id_fkey"
      columns: ["revierte_cargo_id"]
isOneToOne: true
      referencedRelation: "cargos"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "cargos_tarifa_id_fkey"
      columns: ["tarifa_id"]
isOneToOne: false
      referencedRelation: "tarifas_repartidor"
      referencedColumns: ["id"]
    }
                  ]
                },"categorias_licencia": {
                  Row: {
                    "activo": boolean,"codigo": string,"incluye": (string)[],"nombre": string
                  }
                  ComputedFields: never
                  Insert: {
                    "activo"?: boolean,"codigo": string,"incluye": (string)[],"nombre": string
                  }
                  Update: {
                    "activo"?: boolean,"codigo"?: string,"incluye"?: (string)[],"nombre"?: string
                  }
                  Relationships: [
                    
                  ]
                },"causas_cruce": {
                  Row: {
                    "activo": boolean,"codigo": string,"nombre": string,"orden": number
                  }
                  ComputedFields: never
                  Insert: {
                    "activo"?: boolean,"codigo": string,"nombre": string,"orden": number
                  }
                  Update: {
                    "activo"?: boolean,"codigo"?: string,"nombre"?: string,"orden"?: number
                  }
                  Relationships: [
                    
                  ]
                },"causas_novedad": {
                  Row: {
                    "activo": boolean,"alias": (string)[],"categoria": string,"codigo": string,"exige_foto": boolean,"exige_nota": boolean,"nombre": string,"origen": string
                  }
                  ComputedFields: never
                  Insert: {
                    "activo"?: boolean,"alias"?: (string)[],"categoria": string,"codigo": string,"exige_foto"?: boolean,"exige_nota"?: boolean,"nombre": string,"origen": string
                  }
                  Update: {
                    "activo"?: boolean,"alias"?: (string)[],"categoria"?: string,"codigo"?: string,"exige_foto"?: boolean,"exige_nota"?: boolean,"nombre"?: string,"origen"?: string
                  }
                  Relationships: [
                    
                  ]
                },"conceptos_cargo": {
                  Row: {
                    "activo": boolean,"codigo": string,"nombre": string,"sentido": string
                  }
                  ComputedFields: never
                  Insert: {
                    "activo"?: boolean,"codigo": string,"nombre": string,"sentido": string
                  }
                  Update: {
                    "activo"?: boolean,"codigo"?: string,"nombre"?: string,"sentido"?: string
                  }
                  Relationships: [
                    
                  ]
                },"conflictos_sync": {
                  Row: {
                    "bultos": (string)[],"cuenta_id": string,"dispositivo_id": string,"envio_id": string,"estado": string,"hoja_ruta_id": string | null,"hora_dispositivo": string,"hora_servidor": string,"huella": string,"id": string,"item_id": string,"lote_id": string,"motivo": string,"motivo_resolucion": string | null,"payload": NonNullable<Json>,"receptor_documento": string | null,"receptor_documento_tipo": string | null,"repartidor_usuario_id": string,"resuelto_en": string | null,"resuelto_por": string | null,"tipo": string,"ultimo_en": string,"veces": number
                  }
                  ComputedFields: never
                  Insert: {
                    "bultos": (string)[],"cuenta_id": string,"dispositivo_id": string,"envio_id": string,"estado"?: string,"hoja_ruta_id"?: string | null,"hora_dispositivo": string,"hora_servidor"?: string,"huella": string,"id": string,"item_id": string,"lote_id": string,"motivo": string,"motivo_resolucion"?: string | null,"payload": NonNullable<Json>,"receptor_documento"?: string | null,"receptor_documento_tipo"?: string | null,"repartidor_usuario_id": string,"resuelto_en"?: string | null,"resuelto_por"?: string | null,"tipo": string,"ultimo_en"?: string,"veces"?: number
                  }
                  Update: {
                    "bultos"?: (string)[],"cuenta_id"?: string,"dispositivo_id"?: string,"envio_id"?: string,"estado"?: string,"hoja_ruta_id"?: string | null,"hora_dispositivo"?: string,"hora_servidor"?: string,"huella"?: string,"id"?: string,"item_id"?: string,"lote_id"?: string,"motivo"?: string,"motivo_resolucion"?: string | null,"payload"?: NonNullable<Json>,"receptor_documento"?: string | null,"receptor_documento_tipo"?: string | null,"repartidor_usuario_id"?: string,"resuelto_en"?: string | null,"resuelto_por"?: string | null,"tipo"?: string,"ultimo_en"?: string,"veces"?: number
                  }
                  Relationships: [
                    {
      foreignKeyName: "conflictos_sync_cuenta_id_fkey"
      columns: ["cuenta_id"]
isOneToOne: false
      referencedRelation: "cuentas"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "conflictos_sync_envio_id_fkey"
      columns: ["envio_id"]
isOneToOne: false
      referencedRelation: "envios"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "conflictos_sync_hoja_ruta_id_fkey"
      columns: ["hoja_ruta_id"]
isOneToOne: false
      referencedRelation: "hojas_ruta"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "conflictos_sync_repartidor_usuario_id_fkey"
      columns: ["repartidor_usuario_id"]
isOneToOne: false
      referencedRelation: "usuarios"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "conflictos_sync_resuelto_por_fkey"
      columns: ["resuelto_por"]
isOneToOne: false
      referencedRelation: "usuarios"
      referencedColumns: ["id"]
    }
                  ]
                },"conteo_lecturas": {
                  Row: {
                    "bulto_id": string | null,"codigo_leido": string,"conteo_id": string,"cuenta_id": string | null,"envio_id": string | null,"hora_dispositivo": string | null,"id": string,"leido_en": string,"leido_por": string,"resultado": string
                  }
                  ComputedFields: never
                  Insert: {
                    "bulto_id"?: string | null,"codigo_leido": string,"conteo_id": string,"cuenta_id"?: string | null,"envio_id"?: string | null,"hora_dispositivo"?: string | null,"id"?: string,"leido_en"?: string,"leido_por": string,"resultado": string
                  }
                  Update: {
                    "bulto_id"?: string | null,"codigo_leido"?: string,"conteo_id"?: string,"cuenta_id"?: string | null,"envio_id"?: string | null,"hora_dispositivo"?: string | null,"id"?: string,"leido_en"?: string,"leido_por"?: string,"resultado"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "conteo_lecturas_bulto_id_fkey"
      columns: ["bulto_id"]
isOneToOne: false
      referencedRelation: "bultos"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "conteo_lecturas_conteo_id_fkey"
      columns: ["conteo_id"]
isOneToOne: false
      referencedRelation: "conteos_inventario"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "conteo_lecturas_cuenta_id_fkey"
      columns: ["cuenta_id"]
isOneToOne: false
      referencedRelation: "cuentas"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "conteo_lecturas_envio_id_fkey"
      columns: ["envio_id"]
isOneToOne: false
      referencedRelation: "envios"
      referencedColumns: ["id"]
    }
                  ]
                },"conteos_inventario": {
                  Row: {
                    "abierto_en": string,"abierto_por": string,"anulado_en": string | null,"anulado_por": string | null,"bodega_id": string,"cerrado_en": string | null,"cerrado_por": string | null,"contenido": Json | null,"creado_en": string,"estado": string,"filtro_cuenta_id": string | null,"filtro_zona_id": string | null,"huella": string | null,"id": string,"motivo_anulacion": string | null,"numero": number,"pdf_ruta": string | null,"pdf_sha256": string | null
                  }
                  ComputedFields: never
                  Insert: {
                    "abierto_en"?: string,"abierto_por": string,"anulado_en"?: string | null,"anulado_por"?: string | null,"bodega_id": string,"cerrado_en"?: string | null,"cerrado_por"?: string | null,"contenido"?: Json | null,"creado_en"?: string,"estado"?: string,"filtro_cuenta_id"?: string | null,"filtro_zona_id"?: string | null,"huella"?: string | null,"id"?: string,"motivo_anulacion"?: string | null,"numero"?: never,"pdf_ruta"?: string | null,"pdf_sha256"?: string | null
                  }
                  Update: {
                    "abierto_en"?: string,"abierto_por"?: string,"anulado_en"?: string | null,"anulado_por"?: string | null,"bodega_id"?: string,"cerrado_en"?: string | null,"cerrado_por"?: string | null,"contenido"?: Json | null,"creado_en"?: string,"estado"?: string,"filtro_cuenta_id"?: string | null,"filtro_zona_id"?: string | null,"huella"?: string | null,"id"?: string,"motivo_anulacion"?: string | null,"numero"?: never,"pdf_ruta"?: string | null,"pdf_sha256"?: string | null
                  }
                  Relationships: [
                    {
      foreignKeyName: "conteos_inventario_bodega_id_fkey"
      columns: ["bodega_id"]
isOneToOne: false
      referencedRelation: "bodegas"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "conteos_inventario_filtro_cuenta_id_fkey"
      columns: ["filtro_cuenta_id"]
isOneToOne: false
      referencedRelation: "cuentas"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "conteos_inventario_filtro_zona_id_fkey"
      columns: ["filtro_zona_id"]
isOneToOne: false
      referencedRelation: "zonas"
      referencedColumns: ["id"]
    }
                  ]
                },"contratos": {
                  Row: {
                    "actualizado_en": string,"creado_en": string,"cuenta_id": string,"formato_reporte": NonNullable<Json>,"id": string,"modalidad_legal": string,"operador_responsable": Json | null,"reglas": NonNullable<Json>,"vigente_desde": string,"vigente_hasta": string | null
                  }
                  ComputedFields: never
                  Insert: {
                    "actualizado_en"?: string,"creado_en"?: string,"cuenta_id": string,"formato_reporte"?: NonNullable<Json>,"id"?: string,"modalidad_legal"?: string,"operador_responsable"?: Json | null,"reglas"?: NonNullable<Json>,"vigente_desde": string,"vigente_hasta"?: string | null
                  }
                  Update: {
                    "actualizado_en"?: string,"creado_en"?: string,"cuenta_id"?: string,"formato_reporte"?: NonNullable<Json>,"id"?: string,"modalidad_legal"?: string,"operador_responsable"?: Json | null,"reglas"?: NonNullable<Json>,"vigente_desde"?: string,"vigente_hasta"?: string | null
                  }
                  Relationships: [
                    {
      foreignKeyName: "contratos_cuenta_id_fkey"
      columns: ["cuenta_id"]
isOneToOne: false
      referencedRelation: "cuentas"
      referencedColumns: ["id"]
    }
                  ]
                },"controles_calidad": {
                  Row: {
                    "activo": boolean,"codigo": string,"nombre": string
                  }
                  ComputedFields: never
                  Insert: {
                    "activo"?: boolean,"codigo": string,"nombre": string
                  }
                  Update: {
                    "activo"?: boolean,"codigo"?: string,"nombre"?: string
                  }
                  Relationships: [
                    
                  ]
                },"cruce_archivos": {
                  Row: {
                    "cargado_en": string,"cuenta_id": string,"error": string | null,"filas": number,"id": string,"ilegibles": NonNullable<Json>,"importacion_id": string,"intento": number,"leido_en": string,"primer_dia": string | null,"sha256": string,"tipo": string,"ultimo_dia": string | null
                  }
                  ComputedFields: never
                  Insert: {
                    "cargado_en": string,"cuenta_id": string,"error"?: string | null,"filas"?: number,"id"?: string,"ilegibles"?: NonNullable<Json>,"importacion_id": string,"intento"?: number,"leido_en"?: string,"primer_dia"?: string | null,"sha256": string,"tipo": string,"ultimo_dia"?: string | null
                  }
                  Update: {
                    "cargado_en"?: string,"cuenta_id"?: string,"error"?: string | null,"filas"?: number,"id"?: string,"ilegibles"?: NonNullable<Json>,"importacion_id"?: string,"intento"?: number,"leido_en"?: string,"primer_dia"?: string | null,"sha256"?: string,"tipo"?: string,"ultimo_dia"?: string | null
                  }
                  Relationships: [
                    {
      foreignKeyName: "cruce_archivos_cuenta_id_fkey"
      columns: ["cuenta_id"]
isOneToOne: false
      referencedRelation: "cuentas"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "cruce_archivos_importacion_id_fkey"
      columns: ["importacion_id"]
isOneToOne: false
      referencedRelation: "importaciones"
      referencedColumns: ["id"]
    }
                  ]
                },"cruce_causas": {
                  Row: {
                    "actor_id": string,"causa": string,"concepto": string,"cuenta_id": string,"dia": string,"guia": string,"id": string,"lote_id": string | null,"medicion_id": string,"motivo_correccion": string | null,"nota": string,"reemplaza_id": string | null,"registrado_en": string,"situacion": string
                  }
                  ComputedFields: never
                  Insert: {
                    "actor_id": string,"causa": string,"concepto": string,"cuenta_id": string,"dia": string,"guia": string,"id"?: string,"lote_id"?: string | null,"medicion_id": string,"motivo_correccion"?: string | null,"nota": string,"reemplaza_id"?: string | null,"registrado_en"?: string,"situacion": string
                  }
                  Update: {
                    "actor_id"?: string,"causa"?: string,"concepto"?: string,"cuenta_id"?: string,"dia"?: string,"guia"?: string,"id"?: string,"lote_id"?: string | null,"medicion_id"?: string,"motivo_correccion"?: string | null,"nota"?: string,"reemplaza_id"?: string | null,"registrado_en"?: string,"situacion"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "cruce_causas_actor_id_fkey"
      columns: ["actor_id"]
isOneToOne: false
      referencedRelation: "usuarios"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "cruce_causas_causa_fkey"
      columns: ["causa"]
isOneToOne: false
      referencedRelation: "causas_cruce"
      referencedColumns: ["codigo"]
    },{
      foreignKeyName: "cruce_causas_cuenta_id_fkey"
      columns: ["cuenta_id"]
isOneToOne: false
      referencedRelation: "cuentas"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "cruce_causas_medicion"
      columns: ["medicion_id","cuenta_id"]
isOneToOne: false
      referencedRelation: "cruce_mediciones"
      referencedColumns: ["id","cuenta_id"]
    },{
      foreignKeyName: "cruce_causas_reemplaza"
      columns: ["reemplaza_id","cuenta_id","dia","guia","concepto","situacion"]
isOneToOne: false
      referencedRelation: "cruce_causas"
      referencedColumns: ["id","cuenta_id","dia","guia","concepto","situacion"]
    }
                  ]
                },"cruce_diferencias": {
                  Row: {
                    "concepto": string,"cuenta_id": string,"dia": string,"envio_id": string | null,"guia": string,"id": string,"medicion_id": string,"situacion": string,"valor_archivo": Json | null,"valor_plataforma": Json | null,"valor_propio": Json | null
                  }
                  ComputedFields: never
                  Insert: {
                    "concepto": string,"cuenta_id": string,"dia": string,"envio_id"?: string | null,"guia": string,"id"?: string,"medicion_id": string,"situacion": string,"valor_archivo"?: Json | null,"valor_plataforma"?: Json | null,"valor_propio"?: Json | null
                  }
                  Update: {
                    "concepto"?: string,"cuenta_id"?: string,"dia"?: string,"envio_id"?: string | null,"guia"?: string,"id"?: string,"medicion_id"?: string,"situacion"?: string,"valor_archivo"?: Json | null,"valor_plataforma"?: Json | null,"valor_propio"?: Json | null
                  }
                  Relationships: [
                    {
      foreignKeyName: "cruce_diferencias_cuenta_id_fkey"
      columns: ["cuenta_id"]
isOneToOne: false
      referencedRelation: "cuentas"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "cruce_diferencias_envio_id_fkey"
      columns: ["envio_id"]
isOneToOne: false
      referencedRelation: "envios"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "cruce_diferencias_medicion"
      columns: ["medicion_id","cuenta_id"]
isOneToOne: false
      referencedRelation: "cruce_mediciones"
      referencedColumns: ["id","cuenta_id"]
    }
                  ]
                },"cruce_errores_corregidos": {
                  Row: {
                    "actor_id": string,"corregido_en": string,"cuenta_id": string,"dia": string,"id": string,"nota": string
                  }
                  ComputedFields: never
                  Insert: {
                    "actor_id": string,"corregido_en"?: string,"cuenta_id": string,"dia": string,"id"?: string,"nota": string
                  }
                  Update: {
                    "actor_id"?: string,"corregido_en"?: string,"cuenta_id"?: string,"dia"?: string,"id"?: string,"nota"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "cruce_errores_corregidos_actor_id_fkey"
      columns: ["actor_id"]
isOneToOne: false
      referencedRelation: "usuarios"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "cruce_errores_corregidos_cuenta_id_fkey"
      columns: ["cuenta_id"]
isOneToOne: false
      referencedRelation: "cuentas"
      referencedColumns: ["id"]
    }
                  ]
                },"cruce_hechos": {
                  Row: {
                    "archivo_id": string,"cuenta_id": string,"dia": string,"guia": string,"hora": string,"id": string,"tipo": string
                  }
                  ComputedFields: never
                  Insert: {
                    "archivo_id": string,"cuenta_id": string,"dia": string,"guia": string,"hora": string,"id"?: string,"tipo": string
                  }
                  Update: {
                    "archivo_id"?: string,"cuenta_id"?: string,"dia"?: string,"guia"?: string,"hora"?: string,"id"?: string,"tipo"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "cruce_hechos_archivo"
      columns: ["archivo_id","cuenta_id"]
isOneToOne: false
      referencedRelation: "cruce_archivos"
      referencedColumns: ["id","cuenta_id"]
    },{
      foreignKeyName: "cruce_hechos_cuenta_id_fkey"
      columns: ["cuenta_id"]
isOneToOne: false
      referencedRelation: "cuentas"
      referencedColumns: ["id"]
    }
                  ]
                },"cruce_inicios": {
                  Row: {
                    "actor_id": string,"cuenta_id": string,"dia": string,"id": string,"motivo": string | null,"registrado_en": string
                  }
                  ComputedFields: never
                  Insert: {
                    "actor_id": string,"cuenta_id": string,"dia": string,"id"?: string,"motivo"?: string | null,"registrado_en"?: string
                  }
                  Update: {
                    "actor_id"?: string,"cuenta_id"?: string,"dia"?: string,"id"?: string,"motivo"?: string | null,"registrado_en"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "cruce_inicios_actor_id_fkey"
      columns: ["actor_id"]
isOneToOne: false
      referencedRelation: "usuarios"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "cruce_inicios_cuenta_id_fkey"
      columns: ["cuenta_id"]
isOneToOne: false
      referencedRelation: "cuentas"
      referencedColumns: ["id"]
    }
                  ]
                },"cruce_logros": {
                  Row: {
                    "completado_el": string,"cuenta_id": string,"id": string,"inicio": string,"registrado_en": string
                  }
                  ComputedFields: never
                  Insert: {
                    "completado_el": string,"cuenta_id": string,"id"?: string,"inicio": string,"registrado_en"?: string
                  }
                  Update: {
                    "completado_el"?: string,"cuenta_id"?: string,"id"?: string,"inicio"?: string,"registrado_en"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "cruce_logros_cuenta_id_fkey"
      columns: ["cuenta_id"]
isOneToOne: true
      referencedRelation: "cuentas"
      referencedColumns: ["id"]
    }
                  ]
                },"cruce_mediciones": {
                  Row: {
                    "contenido": NonNullable<Json>,"cuenta_id": string,"dia": string,"diferencias": number,"huella": string,"id": string,"medido_en": string,"motivo": string,"numero": number,"resultado": string
                  }
                  ComputedFields: never
                  Insert: {
                    "contenido": NonNullable<Json>,"cuenta_id": string,"dia": string,"diferencias": number,"huella": string,"id"?: string,"medido_en"?: string,"motivo": string,"numero": number,"resultado": string
                  }
                  Update: {
                    "contenido"?: NonNullable<Json>,"cuenta_id"?: string,"dia"?: string,"diferencias"?: number,"huella"?: string,"id"?: string,"medido_en"?: string,"motivo"?: string,"numero"?: number,"resultado"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "cruce_mediciones_cuenta_id_fkey"
      columns: ["cuenta_id"]
isOneToOne: false
      referencedRelation: "cuentas"
      referencedColumns: ["id"]
    }
                  ]
                },"cruce_revisiones": {
                  Row: {
                    "cuenta_id": string,"dia": string,"id": string,"marca": string | null,"revisado_en": string
                  }
                  ComputedFields: never
                  Insert: {
                    "cuenta_id": string,"dia": string,"id"?: string,"marca"?: string | null,"revisado_en"?: string
                  }
                  Update: {
                    "cuenta_id"?: string,"dia"?: string,"id"?: string,"marca"?: string | null,"revisado_en"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "cruce_revisiones_cuenta_id_fkey"
      columns: ["cuenta_id"]
isOneToOne: false
      referencedRelation: "cuentas"
      referencedColumns: ["id"]
    }
                  ]
                },"cuentas": {
                  Row: {
                    "actualizado_en": string,"clausula_transmision": Json | null,"contacto": NonNullable<Json>,"correos_notificacion": (string)[],"creado_en": string,"estado": string,"id": string,"nit": string | null,"nombre": string,"tipo": Database["app"]['Enums']["tipo_cuenta"]
                  }
                  ComputedFields: never
                  Insert: {
                    "actualizado_en"?: string,"clausula_transmision"?: Json | null,"contacto"?: NonNullable<Json>,"correos_notificacion"?: (string)[],"creado_en"?: string,"estado"?: string,"id"?: string,"nit"?: string | null,"nombre": string,"tipo": Database["app"]['Enums']["tipo_cuenta"]
                  }
                  Update: {
                    "actualizado_en"?: string,"clausula_transmision"?: Json | null,"contacto"?: NonNullable<Json>,"correos_notificacion"?: (string)[],"creado_en"?: string,"estado"?: string,"id"?: string,"nit"?: string | null,"nombre"?: string,"tipo"?: Database["app"]['Enums']["tipo_cuenta"]
                  }
                  Relationships: [
                    
                  ]
                },"devoluciones": {
                  Row: {
                    "actualizado_en": string,"cancelado_en": string | null,"cancelado_por": string | null,"causa_codigo": string | null,"creado_en": string,"cuenta_id": string,"decidido_en": string,"decidido_por": string,"envio_id": string,"estado": string,"id": string,"lote_id": string | null,"motivo_cancelacion": string | null,"motivo_codigo": string | null,"motivo_origen": string,"observacion": string | null
                  }
                  ComputedFields: never
                  Insert: {
                    "actualizado_en"?: string,"cancelado_en"?: string | null,"cancelado_por"?: string | null,"causa_codigo"?: string | null,"creado_en"?: string,"cuenta_id": string,"decidido_en"?: string,"decidido_por": string,"envio_id": string,"estado"?: string,"id"?: string,"lote_id"?: string | null,"motivo_cancelacion"?: string | null,"motivo_codigo"?: string | null,"motivo_origen": string,"observacion"?: string | null
                  }
                  Update: {
                    "actualizado_en"?: string,"cancelado_en"?: string | null,"cancelado_por"?: string | null,"causa_codigo"?: string | null,"creado_en"?: string,"cuenta_id"?: string,"decidido_en"?: string,"decidido_por"?: string,"envio_id"?: string,"estado"?: string,"id"?: string,"lote_id"?: string | null,"motivo_cancelacion"?: string | null,"motivo_codigo"?: string | null,"motivo_origen"?: string,"observacion"?: string | null
                  }
                  Relationships: [
                    {
      foreignKeyName: "devoluciones_causa_codigo_fkey"
      columns: ["causa_codigo"]
isOneToOne: false
      referencedRelation: "causas_novedad"
      referencedColumns: ["codigo"]
    },{
      foreignKeyName: "devoluciones_cuenta_id_fkey"
      columns: ["cuenta_id"]
isOneToOne: false
      referencedRelation: "cuentas"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "devoluciones_envio_id_fkey"
      columns: ["envio_id"]
isOneToOne: false
      referencedRelation: "envios"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "devoluciones_lote_id_fkey"
      columns: ["lote_id"]
isOneToOne: false
      referencedRelation: "lotes_devolucion"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "devoluciones_motivo_codigo_fkey"
      columns: ["motivo_codigo"]
isOneToOne: false
      referencedRelation: "motivos_devolucion"
      referencedColumns: ["codigo"]
    }
                  ]
                },"dispositivos_repartidor": {
                  Row: {
                    "almacenamiento_persistente": boolean | null,"dispositivo_id": string,"estado": string,"id": string,"instalada": boolean,"modelo": string | null,"motivo_revocacion": string | null,"navegador": string | null,"pendientes_reportados": number | null,"registrado_en": string,"revocado_en": string | null,"revocado_por": string | null,"sesion_id": string,"sistema": string | null,"ultima_sincronizacion_en": string | null,"usuario_id": string
                  }
                  ComputedFields: never
                  Insert: {
                    "almacenamiento_persistente"?: boolean | null,"dispositivo_id": string,"estado"?: string,"id"?: string,"instalada"?: boolean,"modelo"?: string | null,"motivo_revocacion"?: string | null,"navegador"?: string | null,"pendientes_reportados"?: number | null,"registrado_en"?: string,"revocado_en"?: string | null,"revocado_por"?: string | null,"sesion_id": string,"sistema"?: string | null,"ultima_sincronizacion_en"?: string | null,"usuario_id": string
                  }
                  Update: {
                    "almacenamiento_persistente"?: boolean | null,"dispositivo_id"?: string,"estado"?: string,"id"?: string,"instalada"?: boolean,"modelo"?: string | null,"motivo_revocacion"?: string | null,"navegador"?: string | null,"pendientes_reportados"?: number | null,"registrado_en"?: string,"revocado_en"?: string | null,"revocado_por"?: string | null,"sesion_id"?: string,"sistema"?: string | null,"ultima_sincronizacion_en"?: string | null,"usuario_id"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "dispositivos_repartidor_revocado_por_fkey"
      columns: ["revocado_por"]
isOneToOne: false
      referencedRelation: "usuarios"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "dispositivos_repartidor_usuario_id_fkey"
      columns: ["usuario_id"]
isOneToOne: false
      referencedRelation: "usuarios"
      referencedColumns: ["id"]
    }
                  ]
                },"envios": {
                  Row: {
                    "actualizado_en": string,"creado_en": string,"cuenta_id": string,"custodia_id": string | null,"custodia_tipo": Database["app"]['Enums']["tipo_custodia"],"datos_incompletos": boolean,"destinatario": NonNullable<Json>,"direccion": string | null,"estado_facturacion": Database["app"]['Enums']["estado_facturacion"],"estado_operativo": Database["app"]['Enums']["estado_operativo"],"estado_recaudo": Database["app"]['Enums']["estado_recaudo"],"fecha_limite": string | null,"guia_lucg": string,"id": string,"marcas": (string)[],"monto_recaudo": number | null,"municipio_codigo": string | null,"peso_kg": number | null,"remitente": NonNullable<Json>,"servicio": string | null,"valor_declarado": number | null,"zona_id": string | null
                  }
                  ComputedFields: never
                  Insert: {
                    "actualizado_en"?: string,"creado_en"?: string,"cuenta_id": string,"custodia_id"?: string | null,"custodia_tipo"?: Database["app"]['Enums']["tipo_custodia"],"datos_incompletos"?: boolean,"destinatario"?: NonNullable<Json>,"direccion"?: string | null,"estado_facturacion"?: Database["app"]['Enums']["estado_facturacion"],"estado_operativo"?: Database["app"]['Enums']["estado_operativo"],"estado_recaudo"?: Database["app"]['Enums']["estado_recaudo"],"fecha_limite"?: string | null,"guia_lucg"?: string,"id"?: string,"marcas"?: (string)[],"monto_recaudo"?: number | null,"municipio_codigo"?: string | null,"peso_kg"?: number | null,"remitente"?: NonNullable<Json>,"servicio"?: string | null,"valor_declarado"?: number | null,"zona_id"?: string | null
                  }
                  Update: {
                    "actualizado_en"?: string,"creado_en"?: string,"cuenta_id"?: string,"custodia_id"?: string | null,"custodia_tipo"?: Database["app"]['Enums']["tipo_custodia"],"datos_incompletos"?: boolean,"destinatario"?: NonNullable<Json>,"direccion"?: string | null,"estado_facturacion"?: Database["app"]['Enums']["estado_facturacion"],"estado_operativo"?: Database["app"]['Enums']["estado_operativo"],"estado_recaudo"?: Database["app"]['Enums']["estado_recaudo"],"fecha_limite"?: string | null,"guia_lucg"?: string,"id"?: string,"marcas"?: (string)[],"monto_recaudo"?: number | null,"municipio_codigo"?: string | null,"peso_kg"?: number | null,"remitente"?: NonNullable<Json>,"servicio"?: string | null,"valor_declarado"?: number | null,"zona_id"?: string | null
                  }
                  Relationships: [
                    {
      foreignKeyName: "envios_cuenta_id_fkey"
      columns: ["cuenta_id"]
isOneToOne: false
      referencedRelation: "cuentas"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "envios_municipio_codigo_fkey"
      columns: ["municipio_codigo"]
isOneToOne: false
      referencedRelation: "municipios"
      referencedColumns: ["codigo"]
    },{
      foreignKeyName: "envios_servicio_fk"
      columns: ["servicio"]
isOneToOne: false
      referencedRelation: "servicios"
      referencedColumns: ["codigo"]
    },{
      foreignKeyName: "envios_zona_id_fkey"
      columns: ["zona_id"]
isOneToOne: false
      referencedRelation: "zonas"
      referencedColumns: ["id"]
    }
                  ]
                },"equivalencias_repartidor": {
                  Row: {
                    "actualizado_en": string,"confirmado": boolean,"confirmado_en": string | null,"confirmado_por": string | null,"creado_en": string,"cuenta_id": string,"distancia": number | null,"id": string,"motivo": string | null,"nombre_externo_normalizado": string,"repartidor_id": string | null,"sugerido_repartidor_id": string | null
                  }
                  ComputedFields: never
                  Insert: {
                    "actualizado_en"?: string,"confirmado"?: boolean,"confirmado_en"?: string | null,"confirmado_por"?: string | null,"creado_en"?: string,"cuenta_id": string,"distancia"?: number | null,"id"?: string,"motivo"?: string | null,"nombre_externo_normalizado": string,"repartidor_id"?: string | null,"sugerido_repartidor_id"?: string | null
                  }
                  Update: {
                    "actualizado_en"?: string,"confirmado"?: boolean,"confirmado_en"?: string | null,"confirmado_por"?: string | null,"creado_en"?: string,"cuenta_id"?: string,"distancia"?: number | null,"id"?: string,"motivo"?: string | null,"nombre_externo_normalizado"?: string,"repartidor_id"?: string | null,"sugerido_repartidor_id"?: string | null
                  }
                  Relationships: [
                    {
      foreignKeyName: "equivalencias_repartidor_cuenta_id_fkey"
      columns: ["cuenta_id"]
isOneToOne: false
      referencedRelation: "cuentas"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "equivalencias_repartidor_repartidor_id_fkey"
      columns: ["repartidor_id"]
isOneToOne: false
      referencedRelation: "repartidores"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "equivalencias_repartidor_sugerido_repartidor_id_fkey"
      columns: ["sugerido_repartidor_id"]
isOneToOne: false
      referencedRelation: "repartidores"
      referencedColumns: ["id"]
    }
                  ]
                },"eventos": {
                  Row: {
                    "actor_id": string | null,"actor_tipo": Database["app"]['Enums']["actor_tipo"],"bulto_id": string | null,"coordenadas": unknown,"corrige_evento_id": string | null,"cuenta_id": string,"dispositivo_id": string | null,"envio_id": string,"evidencia_pendiente": boolean,"hora_dispositivo": string | null,"hora_servidor": string,"id": string,"payload": NonNullable<Json>,"tipo": Database["app"]['Enums']["tipo_evento"],"ubicacion_id": string | null,"hora_efectiva": string | null
                  }
                  ComputedFields: "hora_efectiva"
                  Insert: {
                    "actor_id"?: string | null,"actor_tipo": Database["app"]['Enums']["actor_tipo"],"bulto_id"?: string | null,"coordenadas"?: unknown,"corrige_evento_id"?: string | null,"cuenta_id": string,"dispositivo_id"?: string | null,"envio_id": string,"evidencia_pendiente"?: boolean,"hora_dispositivo"?: string | null,"hora_servidor"?: string,"id": string,"payload"?: NonNullable<Json>,"tipo": Database["app"]['Enums']["tipo_evento"],"ubicacion_id"?: string | null
                  }
                  Update: {
                    "actor_id"?: string | null,"actor_tipo"?: Database["app"]['Enums']["actor_tipo"],"bulto_id"?: string | null,"coordenadas"?: unknown,"corrige_evento_id"?: string | null,"cuenta_id"?: string,"dispositivo_id"?: string | null,"envio_id"?: string,"evidencia_pendiente"?: boolean,"hora_dispositivo"?: string | null,"hora_servidor"?: string,"id"?: string,"payload"?: NonNullable<Json>,"tipo"?: Database["app"]['Enums']["tipo_evento"],"ubicacion_id"?: string | null
                  }
                  Relationships: [
                    {
      foreignKeyName: "eventos_bulto_id_fkey"
      columns: ["bulto_id"]
isOneToOne: false
      referencedRelation: "bultos"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "eventos_corrige_evento_id_fkey"
      columns: ["corrige_evento_id"]
isOneToOne: false
      referencedRelation: "eventos"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "eventos_cuenta_id_fkey"
      columns: ["cuenta_id"]
isOneToOne: false
      referencedRelation: "cuentas"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "eventos_envio_id_fkey"
      columns: ["envio_id"]
isOneToOne: false
      referencedRelation: "envios"
      referencedColumns: ["id"]
    }
                  ]
                },"evidencias_entrega": {
                  Row: {
                    "bytes": number,"clase": string,"conflicto_id": string | null,"cuenta_id": string,"declarada_en": string,"declarada_por": string,"entrega_id": string,"envio_id": string,"evento_id": string | null,"id": string,"sha256": string,"subida_en": string | null,"subida_por": string | null
                  }
                  ComputedFields: never
                  Insert: {
                    "bytes": number,"clase": string,"conflicto_id"?: string | null,"cuenta_id": string,"declarada_en"?: string,"declarada_por": string,"entrega_id": string,"envio_id": string,"evento_id"?: string | null,"id": string,"sha256": string,"subida_en"?: string | null,"subida_por"?: string | null
                  }
                  Update: {
                    "bytes"?: number,"clase"?: string,"conflicto_id"?: string | null,"cuenta_id"?: string,"declarada_en"?: string,"declarada_por"?: string,"entrega_id"?: string,"envio_id"?: string,"evento_id"?: string | null,"id"?: string,"sha256"?: string,"subida_en"?: string | null,"subida_por"?: string | null
                  }
                  Relationships: [
                    {
      foreignKeyName: "evidencias_entrega_conflicto_id_fkey"
      columns: ["conflicto_id"]
isOneToOne: false
      referencedRelation: "conflictos_sync"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "evidencias_entrega_cuenta_id_fkey"
      columns: ["cuenta_id"]
isOneToOne: false
      referencedRelation: "cuentas"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "evidencias_entrega_declarada_por_fkey"
      columns: ["declarada_por"]
isOneToOne: false
      referencedRelation: "usuarios"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "evidencias_entrega_envio_id_fkey"
      columns: ["envio_id"]
isOneToOne: false
      referencedRelation: "envios"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "evidencias_entrega_evento_id_fkey"
      columns: ["evento_id"]
isOneToOne: false
      referencedRelation: "eventos"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "evidencias_entrega_subida_por_fkey"
      columns: ["subida_por"]
isOneToOne: false
      referencedRelation: "usuarios"
      referencedColumns: ["id"]
    }
                  ]
                },"hallazgos_calidad": {
                  Row: {
                    "calculado_en": string,"control": string,"cuenta_id": string,"da_normalizado": string | null,"detalle": NonNullable<Json>,"dia": string,"envio_id": string,"evento_id": string,"id": number
                  }
                  ComputedFields: never
                  Insert: {
                    "calculado_en"?: string,"control": string,"cuenta_id": string,"da_normalizado"?: string | null,"detalle"?: NonNullable<Json>,"dia": string,"envio_id": string,"evento_id": string,"id"?: number
                  }
                  Update: {
                    "calculado_en"?: string,"control"?: string,"cuenta_id"?: string,"da_normalizado"?: string | null,"detalle"?: NonNullable<Json>,"dia"?: string,"envio_id"?: string,"evento_id"?: string,"id"?: number
                  }
                  Relationships: [
                    {
      foreignKeyName: "hallazgos_calidad_control_fkey"
      columns: ["control"]
isOneToOne: false
      referencedRelation: "controles_calidad"
      referencedColumns: ["codigo"]
    },{
      foreignKeyName: "hallazgos_calidad_cuenta_id_fkey"
      columns: ["cuenta_id"]
isOneToOne: false
      referencedRelation: "cuentas"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "hallazgos_calidad_envio_id_fkey"
      columns: ["envio_id"]
isOneToOne: false
      referencedRelation: "envios"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "hallazgos_calidad_evento_id_fkey"
      columns: ["evento_id"]
isOneToOne: false
      referencedRelation: "eventos"
      referencedColumns: ["id"]
    }
                  ]
                },"hojas_ruta": {
                  Row: {
                    "creada_por": string,"creado_en": string,"estado": string,"fecha": string,"id": string,"numero": number,"regreso_en": string | null,"regreso_hora_dispositivo": string | null,"regreso_km": number | null,"regreso_recibido_por": string | null,"repartidor_id": string,"salida_autorizada_por": string | null,"salida_en": string | null,"salida_hora_dispositivo": string | null,"salida_km": number | null,"vehiculo_id": string
                  }
                  ComputedFields: never
                  Insert: {
                    "creada_por": string,"creado_en"?: string,"estado"?: string,"fecha": string,"id"?: string,"numero"?: never,"regreso_en"?: string | null,"regreso_hora_dispositivo"?: string | null,"regreso_km"?: number | null,"regreso_recibido_por"?: string | null,"repartidor_id": string,"salida_autorizada_por"?: string | null,"salida_en"?: string | null,"salida_hora_dispositivo"?: string | null,"salida_km"?: number | null,"vehiculo_id": string
                  }
                  Update: {
                    "creada_por"?: string,"creado_en"?: string,"estado"?: string,"fecha"?: string,"id"?: string,"numero"?: never,"regreso_en"?: string | null,"regreso_hora_dispositivo"?: string | null,"regreso_km"?: number | null,"regreso_recibido_por"?: string | null,"repartidor_id"?: string,"salida_autorizada_por"?: string | null,"salida_en"?: string | null,"salida_hora_dispositivo"?: string | null,"salida_km"?: number | null,"vehiculo_id"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "hojas_ruta_repartidor_id_fkey"
      columns: ["repartidor_id"]
isOneToOne: false
      referencedRelation: "repartidores"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "hojas_ruta_vehiculo_id_fkey"
      columns: ["vehiculo_id"]
isOneToOne: false
      referencedRelation: "vehiculos"
      referencedColumns: ["id"]
    }
                  ]
                },"idempotencia": {
                  Row: {
                    "clave": string,"cuenta_id": string | null,"expira_en": string,"hash_cuerpo": string,"respuesta": Json | null
                  }
                  ComputedFields: never
                  Insert: {
                    "clave": string,"cuenta_id"?: string | null,"expira_en": string,"hash_cuerpo": string,"respuesta"?: Json | null
                  }
                  Update: {
                    "clave"?: string,"cuenta_id"?: string | null,"expira_en"?: string,"hash_cuerpo"?: string,"respuesta"?: Json | null
                  }
                  Relationships: [
                    {
      foreignKeyName: "idempotencia_cuenta_id_fkey"
      columns: ["cuenta_id"]
isOneToOne: false
      referencedRelation: "cuentas"
      referencedColumns: ["id"]
    }
                  ]
                },"importacion_filas": {
                  Row: {
                    "creado_en": string,"cuenta_id": string,"diferencias": (string)[],"envio_id": string | null,"evento_id": string | null,"fila": number,"guia": string | null,"id": number,"importacion_id": string,"marcas": (string)[],"motivo": string | null,"resultado": string
                  }
                  ComputedFields: never
                  Insert: {
                    "creado_en"?: string,"cuenta_id": string,"diferencias"?: (string)[],"envio_id"?: string | null,"evento_id"?: string | null,"fila": number,"guia"?: string | null,"id"?: number,"importacion_id": string,"marcas"?: (string)[],"motivo"?: string | null,"resultado": string
                  }
                  Update: {
                    "creado_en"?: string,"cuenta_id"?: string,"diferencias"?: (string)[],"envio_id"?: string | null,"evento_id"?: string | null,"fila"?: number,"guia"?: string | null,"id"?: number,"importacion_id"?: string,"marcas"?: (string)[],"motivo"?: string | null,"resultado"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "importacion_filas_cuenta_id_fkey"
      columns: ["cuenta_id"]
isOneToOne: false
      referencedRelation: "cuentas"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "importacion_filas_envio_id_fkey"
      columns: ["envio_id"]
isOneToOne: false
      referencedRelation: "envios"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "importacion_filas_evento_id_fkey"
      columns: ["evento_id"]
isOneToOne: false
      referencedRelation: "eventos"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "importacion_filas_importacion_id_fkey"
      columns: ["importacion_id"]
isOneToOne: false
      referencedRelation: "importaciones"
      referencedColumns: ["id"]
    }
                  ]
                },"importaciones": {
                  Row: {
                    "actualizado_en": string,"aplicadas": number,"conector": string,"conflictos": number,"creadas": number,"creado_en": string,"cuenta_id": string,"error": string | null,"errores": number,"estado": string,"filas_total": number | null,"fuera_cobertura": number,"id": string,"iniciado_en": string | null,"nombre_archivo": string | null,"origen": string,"repetidas": number,"ruta_storage": string,"sha256": string,"sin_llegada_registrada": number,"terminado_en": string | null,"tipo": string,"usuario_id": string | null
                  }
                  ComputedFields: never
                  Insert: {
                    "actualizado_en"?: string,"aplicadas"?: number,"conector"?: string,"conflictos"?: number,"creadas"?: number,"creado_en"?: string,"cuenta_id": string,"error"?: string | null,"errores"?: number,"estado"?: string,"filas_total"?: number | null,"fuera_cobertura"?: number,"id"?: string,"iniciado_en"?: string | null,"nombre_archivo"?: string | null,"origen": string,"repetidas"?: number,"ruta_storage": string,"sha256": string,"sin_llegada_registrada"?: number,"terminado_en"?: string | null,"tipo": string,"usuario_id"?: string | null
                  }
                  Update: {
                    "actualizado_en"?: string,"aplicadas"?: number,"conector"?: string,"conflictos"?: number,"creadas"?: number,"creado_en"?: string,"cuenta_id"?: string,"error"?: string | null,"errores"?: number,"estado"?: string,"filas_total"?: number | null,"fuera_cobertura"?: number,"id"?: string,"iniciado_en"?: string | null,"nombre_archivo"?: string | null,"origen"?: string,"repetidas"?: number,"ruta_storage"?: string,"sha256"?: string,"sin_llegada_registrada"?: number,"terminado_en"?: string | null,"tipo"?: string,"usuario_id"?: string | null
                  }
                  Relationships: [
                    {
      foreignKeyName: "importaciones_cuenta_id_fkey"
      columns: ["cuenta_id"]
isOneToOne: false
      referencedRelation: "cuentas"
      referencedColumns: ["id"]
    }
                  ]
                },"impresiones_etiqueta": {
                  Row: {
                    "bulto_ids": (string)[],"cuenta_id": string,"envio_id": string,"id": string,"impreso_en": string,"impreso_por": string,"lote": string,"motivo": string
                  }
                  ComputedFields: never
                  Insert: {
                    "bulto_ids": (string)[],"cuenta_id": string,"envio_id": string,"id"?: string,"impreso_en"?: string,"impreso_por": string,"lote": string,"motivo": string
                  }
                  Update: {
                    "bulto_ids"?: (string)[],"cuenta_id"?: string,"envio_id"?: string,"id"?: string,"impreso_en"?: string,"impreso_por"?: string,"lote"?: string,"motivo"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "impresiones_etiqueta_cuenta_id_fkey"
      columns: ["cuenta_id"]
isOneToOne: false
      referencedRelation: "cuentas"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "impresiones_etiqueta_envio_id_fkey"
      columns: ["envio_id"]
isOneToOne: false
      referencedRelation: "envios"
      referencedColumns: ["id"]
    }
                  ]
                },"lista_facturable_envios": {
                  Row: {
                    "clase": string,"cobrado": boolean,"cuenta_id": string,"envio_id": string,"hecho_en": string,"id": string,"lista_id": string,"valor": number | null
                  }
                  ComputedFields: never
                  Insert: {
                    "clase": string,"cobrado"?: never,"cuenta_id": string,"envio_id": string,"hecho_en": string,"id"?: string,"lista_id": string,"valor"?: number | null
                  }
                  Update: {
                    "clase"?: string,"cobrado"?: never,"cuenta_id"?: string,"envio_id"?: string,"hecho_en"?: string,"id"?: string,"lista_id"?: string,"valor"?: number | null
                  }
                  Relationships: [
                    {
      foreignKeyName: "lista_facturable_envios_cuenta_id_fkey"
      columns: ["cuenta_id"]
isOneToOne: false
      referencedRelation: "cuentas"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "lista_facturable_envios_envio_id_fkey"
      columns: ["envio_id"]
isOneToOne: false
      referencedRelation: "envios"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "lista_facturable_envios_lista"
      columns: ["lista_id","cuenta_id"]
isOneToOne: false
      referencedRelation: "listas_facturables"
      referencedColumns: ["id","cuenta_id"]
    }
                  ]
                },"listas_facturables": {
                  Row: {
                    "confirmada_en": string,"confirmada_por": string,"contenido": NonNullable<Json>,"cuenta_id": string,"evento_facturable": string,"huella": string,"id": string,"periodo": string
                  }
                  ComputedFields: never
                  Insert: {
                    "confirmada_en"?: string,"confirmada_por": string,"contenido": NonNullable<Json>,"cuenta_id": string,"evento_facturable": string,"huella": string,"id"?: string,"periodo": string
                  }
                  Update: {
                    "confirmada_en"?: string,"confirmada_por"?: string,"contenido"?: NonNullable<Json>,"cuenta_id"?: string,"evento_facturable"?: string,"huella"?: string,"id"?: string,"periodo"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "listas_facturables_confirmada_por_fkey"
      columns: ["confirmada_por"]
isOneToOne: false
      referencedRelation: "usuarios"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "listas_facturables_cuenta_id_fkey"
      columns: ["cuenta_id"]
isOneToOne: false
      referencedRelation: "cuentas"
      referencedColumns: ["id"]
    }
                  ]
                },"lote_devolucion_bultos": {
                  Row: {
                    "bulto_id": string,"cuenta_id": string,"devolucion_id": string,"envio_id": string,"hora_dispositivo": string | null,"id": string,"leido_en": string,"leido_por": string,"lote_id": string
                  }
                  ComputedFields: never
                  Insert: {
                    "bulto_id": string,"cuenta_id": string,"devolucion_id": string,"envio_id": string,"hora_dispositivo"?: string | null,"id"?: string,"leido_en"?: string,"leido_por": string,"lote_id": string
                  }
                  Update: {
                    "bulto_id"?: string,"cuenta_id"?: string,"devolucion_id"?: string,"envio_id"?: string,"hora_dispositivo"?: string | null,"id"?: string,"leido_en"?: string,"leido_por"?: string,"lote_id"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "lote_devolucion_bultos_bulto_id_fkey"
      columns: ["bulto_id"]
isOneToOne: false
      referencedRelation: "bultos"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "lote_devolucion_bultos_cuenta_id_fkey"
      columns: ["cuenta_id"]
isOneToOne: false
      referencedRelation: "cuentas"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "lote_devolucion_bultos_devolucion_id_fkey"
      columns: ["devolucion_id"]
isOneToOne: false
      referencedRelation: "devoluciones"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "lote_devolucion_bultos_envio_id_fkey"
      columns: ["envio_id"]
isOneToOne: false
      referencedRelation: "envios"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "lote_devolucion_bultos_lote_id_fkey"
      columns: ["lote_id"]
isOneToOne: false
      referencedRelation: "lotes_devolucion"
      referencedColumns: ["id"]
    }
                  ]
                },"lotes_devolucion": {
                  Row: {
                    "abierto_en": string,"abierto_por": string,"actualizado_en": string,"anulado_en": string | null,"anulado_por": string | null,"cerrado_en": string | null,"cerrado_por": string | null,"contenido": Json | null,"creado_en": string,"cuenta_id": string,"estado": string,"guia_transportador": string | null,"huella": string | null,"id": string,"listo_en": string | null,"modalidad": string | null,"motivo_anulacion": string | null,"numero": number,"pdf_ruta": string | null,"pdf_sha256": string | null,"placa": string | null,"referencia_aliado": string | null,"salida_en": string | null,"salida_registrada_por": string | null,"transportador": string | null
                  }
                  ComputedFields: never
                  Insert: {
                    "abierto_en"?: string,"abierto_por": string,"actualizado_en"?: string,"anulado_en"?: string | null,"anulado_por"?: string | null,"cerrado_en"?: string | null,"cerrado_por"?: string | null,"contenido"?: Json | null,"creado_en"?: string,"cuenta_id": string,"estado"?: string,"guia_transportador"?: string | null,"huella"?: string | null,"id"?: string,"listo_en"?: string | null,"modalidad"?: string | null,"motivo_anulacion"?: string | null,"numero"?: never,"pdf_ruta"?: string | null,"pdf_sha256"?: string | null,"placa"?: string | null,"referencia_aliado"?: string | null,"salida_en"?: string | null,"salida_registrada_por"?: string | null,"transportador"?: string | null
                  }
                  Update: {
                    "abierto_en"?: string,"abierto_por"?: string,"actualizado_en"?: string,"anulado_en"?: string | null,"anulado_por"?: string | null,"cerrado_en"?: string | null,"cerrado_por"?: string | null,"contenido"?: Json | null,"creado_en"?: string,"cuenta_id"?: string,"estado"?: string,"guia_transportador"?: string | null,"huella"?: string | null,"id"?: string,"listo_en"?: string | null,"modalidad"?: string | null,"motivo_anulacion"?: string | null,"numero"?: never,"pdf_ruta"?: string | null,"pdf_sha256"?: string | null,"placa"?: string | null,"referencia_aliado"?: string | null,"salida_en"?: string | null,"salida_registrada_por"?: string | null,"transportador"?: string | null
                  }
                  Relationships: [
                    {
      foreignKeyName: "lotes_devolucion_cuenta_id_fkey"
      columns: ["cuenta_id"]
isOneToOne: false
      referencedRelation: "cuentas"
      referencedColumns: ["id"]
    }
                  ]
                },"motivos_bloqueo": {
                  Row: {
                    "activo": boolean,"codigo": string,"nombre": string
                  }
                  ComputedFields: never
                  Insert: {
                    "activo"?: boolean,"codigo": string,"nombre": string
                  }
                  Update: {
                    "activo"?: boolean,"codigo"?: string,"nombre"?: string
                  }
                  Relationships: [
                    
                  ]
                },"motivos_devolucion": {
                  Row: {
                    "activo": boolean,"codigo": string,"exige_observacion": boolean,"nombre": string
                  }
                  ComputedFields: never
                  Insert: {
                    "activo"?: boolean,"codigo": string,"exige_observacion"?: boolean,"nombre": string
                  }
                  Update: {
                    "activo"?: boolean,"codigo"?: string,"exige_observacion"?: boolean,"nombre"?: string
                  }
                  Relationships: [
                    
                  ]
                },"municipios": {
                  Row: {
                    "activo": boolean,"alias": (string)[],"codigo": string,"departamento": string,"nombre": string
                  }
                  ComputedFields: never
                  Insert: {
                    "activo"?: boolean,"alias"?: (string)[],"codigo": string,"departamento"?: string,"nombre": string
                  }
                  Update: {
                    "activo"?: boolean,"alias"?: (string)[],"codigo"?: string,"departamento"?: string,"nombre"?: string
                  }
                  Relationships: [
                    
                  ]
                },"notificaciones": {
                  Row: {
                    "acta_id": string | null,"actualizado_en": string,"canal": string,"codigo_error": string | null,"creado_en": string,"cuenta_id": string,"destinatarios": (string)[],"enviada_en": string | null,"estado": string,"id": string,"intentos": number,"lote_devolucion_id": string | null,"primer_intento_en": string | null,"proveedor_id": string | null,"reporte_diario_id": string | null,"siguiente_intento_en": string | null
                  }
                  ComputedFields: never
                  Insert: {
                    "acta_id"?: string | null,"actualizado_en"?: string,"canal"?: string,"codigo_error"?: string | null,"creado_en"?: string,"cuenta_id": string,"destinatarios"?: (string)[],"enviada_en"?: string | null,"estado"?: string,"id"?: string,"intentos"?: number,"lote_devolucion_id"?: string | null,"primer_intento_en"?: string | null,"proveedor_id"?: string | null,"reporte_diario_id"?: string | null,"siguiente_intento_en"?: string | null
                  }
                  Update: {
                    "acta_id"?: string | null,"actualizado_en"?: string,"canal"?: string,"codigo_error"?: string | null,"creado_en"?: string,"cuenta_id"?: string,"destinatarios"?: (string)[],"enviada_en"?: string | null,"estado"?: string,"id"?: string,"intentos"?: number,"lote_devolucion_id"?: string | null,"primer_intento_en"?: string | null,"proveedor_id"?: string | null,"reporte_diario_id"?: string | null,"siguiente_intento_en"?: string | null
                  }
                  Relationships: [
                    {
      foreignKeyName: "notificaciones_acta_id_fkey"
      columns: ["acta_id"]
isOneToOne: false
      referencedRelation: "actas_recepcion"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "notificaciones_cuenta_id_fkey"
      columns: ["cuenta_id"]
isOneToOne: false
      referencedRelation: "cuentas"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "notificaciones_lote_devolucion_id_fkey"
      columns: ["lote_devolucion_id"]
isOneToOne: false
      referencedRelation: "lotes_devolucion"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "notificaciones_reporte_diario_id_fkey"
      columns: ["reporte_diario_id"]
isOneToOne: false
      referencedRelation: "reportes_diarios"
      referencedColumns: ["id"]
    }
                  ]
                },"parametros": {
                  Row: {
                    "actualizado_en": string,"clave": string,"descripcion": string,"valor": Json | null
                  }
                  ComputedFields: never
                  Insert: {
                    "actualizado_en"?: string,"clave": string,"descripcion": string,"valor"?: Json | null
                  }
                  Update: {
                    "actualizado_en"?: string,"clave"?: string,"descripcion"?: string,"valor"?: Json | null
                  }
                  Relationships: [
                    
                  ]
                },"periodos_liquidacion": {
                  Row: {
                    "actualizado_en": string,"cerrado_en": string | null,"cerrado_por": string | null,"creado_en": string,"estado": string,"huella": string | null,"periodo": string,"totales": Json | null
                  }
                  ComputedFields: never
                  Insert: {
                    "actualizado_en"?: string,"cerrado_en"?: string | null,"cerrado_por"?: string | null,"creado_en"?: string,"estado"?: string,"huella"?: string | null,"periodo": string,"totales"?: Json | null
                  }
                  Update: {
                    "actualizado_en"?: string,"cerrado_en"?: string | null,"cerrado_por"?: string | null,"creado_en"?: string,"estado"?: string,"huella"?: string | null,"periodo"?: string,"totales"?: Json | null
                  }
                  Relationships: [
                    
                  ]
                },"pesos_envio": {
                  Row: {
                    "actor_id": string | null,"anterior": number | null,"creado_en": string,"cuenta_id": string,"envio_id": string,"id": string,"nuevo": number,"origen": string
                  }
                  ComputedFields: never
                  Insert: {
                    "actor_id"?: string | null,"anterior"?: number | null,"creado_en"?: string,"cuenta_id": string,"envio_id": string,"id"?: string,"nuevo": number,"origen": string
                  }
                  Update: {
                    "actor_id"?: string | null,"anterior"?: number | null,"creado_en"?: string,"cuenta_id"?: string,"envio_id"?: string,"id"?: string,"nuevo"?: number,"origen"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "pesos_envio_cuenta_id_fkey"
      columns: ["cuenta_id"]
isOneToOne: false
      referencedRelation: "cuentas"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "pesos_envio_envio_id_fkey"
      columns: ["envio_id"]
isOneToOne: false
      referencedRelation: "envios"
      referencedColumns: ["id"]
    }
                  ]
                },"pqr": {
                  Row: {
                    "actualizado_en": string,"canal": string,"cerrada_en": string | null,"clase": string,"correo": string | null,"creado_en": string,"cuenta_id": string | null,"descripcion": string,"envio_id": string | null,"estado": string,"id": string,"inicio_plazo": string,"motivo_reclamo": string | null,"nombre": string,"numero": number,"plazo_habiles": number,"recibida_en": string,"registrado_por": string,"relacion": string,"responsable_id": string | null,"telefono": string | null,"valor_declarado": number | null,"vence_en": string,"version": number
                  }
                  ComputedFields: never
                  Insert: {
                    "actualizado_en"?: string,"canal": string,"cerrada_en"?: string | null,"clase": string,"correo"?: string | null,"creado_en"?: string,"cuenta_id"?: string | null,"descripcion": string,"envio_id"?: string | null,"estado"?: string,"id"?: string,"inicio_plazo": string,"motivo_reclamo"?: string | null,"nombre": string,"numero"?: never,"plazo_habiles": number,"recibida_en": string,"registrado_por": string,"relacion": string,"responsable_id"?: string | null,"telefono"?: string | null,"valor_declarado"?: number | null,"vence_en": string,"version"?: number
                  }
                  Update: {
                    "actualizado_en"?: string,"canal"?: string,"cerrada_en"?: string | null,"clase"?: string,"correo"?: string | null,"creado_en"?: string,"cuenta_id"?: string | null,"descripcion"?: string,"envio_id"?: string | null,"estado"?: string,"id"?: string,"inicio_plazo"?: string,"motivo_reclamo"?: string | null,"nombre"?: string,"numero"?: never,"plazo_habiles"?: number,"recibida_en"?: string,"registrado_por"?: string,"relacion"?: string,"responsable_id"?: string | null,"telefono"?: string | null,"valor_declarado"?: number | null,"vence_en"?: string,"version"?: number
                  }
                  Relationships: [
                    {
      foreignKeyName: "pqr_cuenta_id_fkey"
      columns: ["cuenta_id"]
isOneToOne: false
      referencedRelation: "cuentas"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "pqr_envio_id_fkey"
      columns: ["envio_id"]
isOneToOne: false
      referencedRelation: "envios"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "pqr_registrado_por_fkey"
      columns: ["registrado_por"]
isOneToOne: false
      referencedRelation: "usuarios"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "pqr_responsable_id_fkey"
      columns: ["responsable_id"]
isOneToOne: false
      referencedRelation: "usuarios"
      referencedColumns: ["id"]
    }
                  ]
                },"pqr_movimientos": {
                  Row: {
                    "actor_id": string,"antes": Json | null,"archivo_mime": string | null,"archivo_ruta": string | null,"archivo_sha256": string | null,"canal": string | null,"cuenta_id": string | null,"despues": Json | null,"fecha": string | null,"id": string,"motivo": string | null,"pqr_id": string,"registrado_en": string,"texto": string | null,"tipo": string,"vence_en": string | null
                  }
                  ComputedFields: never
                  Insert: {
                    "actor_id": string,"antes"?: Json | null,"archivo_mime"?: string | null,"archivo_ruta"?: string | null,"archivo_sha256"?: string | null,"canal"?: string | null,"cuenta_id"?: string | null,"despues"?: Json | null,"fecha"?: string | null,"id"?: string,"motivo"?: string | null,"pqr_id": string,"registrado_en"?: string,"texto"?: string | null,"tipo": string,"vence_en"?: string | null
                  }
                  Update: {
                    "actor_id"?: string,"antes"?: Json | null,"archivo_mime"?: string | null,"archivo_ruta"?: string | null,"archivo_sha256"?: string | null,"canal"?: string | null,"cuenta_id"?: string | null,"despues"?: Json | null,"fecha"?: string | null,"id"?: string,"motivo"?: string | null,"pqr_id"?: string,"registrado_en"?: string,"texto"?: string | null,"tipo"?: string,"vence_en"?: string | null
                  }
                  Relationships: [
                    {
      foreignKeyName: "pqr_movimientos_actor_id_fkey"
      columns: ["actor_id"]
isOneToOne: false
      referencedRelation: "usuarios"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "pqr_movimientos_cuenta_id_fkey"
      columns: ["cuenta_id"]
isOneToOne: false
      referencedRelation: "cuentas"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "pqr_movimientos_pqr_id_fkey"
      columns: ["pqr_id"]
isOneToOne: false
      referencedRelation: "pqr"
      referencedColumns: ["id"]
    }
                  ]
                },"precios_envio": {
                  Row: {
                    "asignada_a_mano": boolean,"base": number | null,"bulto_adicional": number | null,"bultos": number | null,"bultos_adicionales": number | null,"calculado_en": string,"cuenta_id": string,"devolucion": number | null,"envio_id": string,"fecha_aceptacion": string | null,"fecha_provisional": boolean,"kilo_adicional": number | null,"kilos_adicionales": number | null,"kilos_incluidos": number | null,"motivo": string | null,"peso_kg": number | null,"sin_peso": boolean,"situacion_precio": string,"tarifa_id": string | null,"total": number | null,"valores_id": string | null
                  }
                  ComputedFields: never
                  Insert: {
                    "asignada_a_mano"?: boolean,"base"?: number | null,"bulto_adicional"?: number | null,"bultos"?: number | null,"bultos_adicionales"?: number | null,"calculado_en"?: string,"cuenta_id": string,"devolucion"?: number | null,"envio_id": string,"fecha_aceptacion"?: string | null,"fecha_provisional"?: boolean,"kilo_adicional"?: number | null,"kilos_adicionales"?: number | null,"kilos_incluidos"?: number | null,"motivo"?: string | null,"peso_kg"?: number | null,"sin_peso"?: boolean,"situacion_precio": string,"tarifa_id"?: string | null,"total"?: number | null,"valores_id"?: string | null
                  }
                  Update: {
                    "asignada_a_mano"?: boolean,"base"?: number | null,"bulto_adicional"?: number | null,"bultos"?: number | null,"bultos_adicionales"?: number | null,"calculado_en"?: string,"cuenta_id"?: string,"devolucion"?: number | null,"envio_id"?: string,"fecha_aceptacion"?: string | null,"fecha_provisional"?: boolean,"kilo_adicional"?: number | null,"kilos_adicionales"?: number | null,"kilos_incluidos"?: number | null,"motivo"?: string | null,"peso_kg"?: number | null,"sin_peso"?: boolean,"situacion_precio"?: string,"tarifa_id"?: string | null,"total"?: number | null,"valores_id"?: string | null
                  }
                  Relationships: [
                    {
      foreignKeyName: "precios_envio_cuenta_id_fkey"
      columns: ["cuenta_id"]
isOneToOne: false
      referencedRelation: "cuentas"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "precios_envio_envio_id_fkey"
      columns: ["envio_id"]
isOneToOne: true
      referencedRelation: "envios"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "precios_envio_tarifa_id_fkey"
      columns: ["tarifa_id"]
isOneToOne: false
      referencedRelation: "tarifas_cuenta"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "precios_envio_valores_id_fkey"
      columns: ["valores_id"]
isOneToOne: false
      referencedRelation: "tarifa_valores"
      referencedColumns: ["id"]
    }
                  ]
                },"precios_envio_historial": {
                  Row: {
                    "actor_id": string | null,"antes": Json | null,"causa": string,"creado_en": string,"cuenta_id": string,"despues": NonNullable<Json>,"envio_id": string,"id": string,"motivo": string | null,"revision_id": string | null
                  }
                  ComputedFields: never
                  Insert: {
                    "actor_id"?: string | null,"antes"?: Json | null,"causa": string,"creado_en"?: string,"cuenta_id": string,"despues": NonNullable<Json>,"envio_id": string,"id"?: string,"motivo"?: string | null,"revision_id"?: string | null
                  }
                  Update: {
                    "actor_id"?: string | null,"antes"?: Json | null,"causa"?: string,"creado_en"?: string,"cuenta_id"?: string,"despues"?: NonNullable<Json>,"envio_id"?: string,"id"?: string,"motivo"?: string | null,"revision_id"?: string | null
                  }
                  Relationships: [
                    {
      foreignKeyName: "precios_envio_historial_precio"
      columns: ["envio_id","cuenta_id"]
isOneToOne: false
      referencedRelation: "precios_envio"
      referencedColumns: ["envio_id","cuenta_id"]
    },{
      foreignKeyName: "precios_envio_historial_revision_id_fkey"
      columns: ["revision_id"]
isOneToOne: false
      referencedRelation: "tarifa_revisiones"
      referencedColumns: ["id"]
    }
                  ]
                },"prueba_campo_eventos": {
                  Row: {
                    "bulto_ref": string | null,"cuenta_id": string,"dispositivo_id": string,"envio_ref": string,"hora_dispositivo": string,"hora_servidor": string,"id": string,"lote_id": string,"payload": NonNullable<Json>,"tipo": string,"usuario_id": string
                  }
                  ComputedFields: never
                  Insert: {
                    "bulto_ref"?: string | null,"cuenta_id": string,"dispositivo_id": string,"envio_ref": string,"hora_dispositivo": string,"hora_servidor"?: string,"id": string,"lote_id": string,"payload"?: NonNullable<Json>,"tipo": string,"usuario_id": string
                  }
                  Update: {
                    "bulto_ref"?: string | null,"cuenta_id"?: string,"dispositivo_id"?: string,"envio_ref"?: string,"hora_dispositivo"?: string,"hora_servidor"?: string,"id"?: string,"lote_id"?: string,"payload"?: NonNullable<Json>,"tipo"?: string,"usuario_id"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "prueba_campo_eventos_cuenta_id_fkey"
      columns: ["cuenta_id"]
isOneToOne: false
      referencedRelation: "cuentas"
      referencedColumns: ["id"]
    }
                  ]
                },"prueba_campo_fotos": {
                  Row: {
                    "bytes": number | null,"confirmada_en": string | null,"creado_en": string,"cuenta_id": string,"estado": string,"evento_id": string,"id": string,"ruta": string
                  }
                  ComputedFields: never
                  Insert: {
                    "bytes"?: number | null,"confirmada_en"?: string | null,"creado_en"?: string,"cuenta_id": string,"estado"?: string,"evento_id": string,"id": string,"ruta": string
                  }
                  Update: {
                    "bytes"?: number | null,"confirmada_en"?: string | null,"creado_en"?: string,"cuenta_id"?: string,"estado"?: string,"evento_id"?: string,"id"?: string,"ruta"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "prueba_campo_fotos_cuenta_id_fkey"
      columns: ["cuenta_id"]
isOneToOne: false
      referencedRelation: "cuentas"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "prueba_campo_fotos_evento_id_fkey"
      columns: ["evento_id"]
isOneToOne: false
      referencedRelation: "prueba_campo_eventos"
      referencedColumns: ["id"]
    }
                  ]
                },"recepcion_novedades": {
                  Row: {
                    "acta_id": string | null,"codigo_leido": string,"creado_en": string,"cuenta_id": string,"envio_id": string | null,"foto_sha256": string | null,"id": string,"observacion": string | null,"registrado_en": string,"registrado_por": string,"relacion_id": string,"tipo": string
                  }
                  ComputedFields: never
                  Insert: {
                    "acta_id"?: string | null,"codigo_leido": string,"creado_en"?: string,"cuenta_id": string,"envio_id"?: string | null,"foto_sha256"?: string | null,"id"?: string,"observacion"?: string | null,"registrado_en": string,"registrado_por": string,"relacion_id": string,"tipo": string
                  }
                  Update: {
                    "acta_id"?: string | null,"codigo_leido"?: string,"creado_en"?: string,"cuenta_id"?: string,"envio_id"?: string | null,"foto_sha256"?: string | null,"id"?: string,"observacion"?: string | null,"registrado_en"?: string,"registrado_por"?: string,"relacion_id"?: string,"tipo"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "recepcion_novedades_acta_id_fkey"
      columns: ["acta_id"]
isOneToOne: false
      referencedRelation: "actas_recepcion"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "recepcion_novedades_cuenta_id_fkey"
      columns: ["cuenta_id"]
isOneToOne: false
      referencedRelation: "cuentas"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "recepcion_novedades_envio_id_fkey"
      columns: ["envio_id"]
isOneToOne: false
      referencedRelation: "envios"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "recepcion_novedades_relacion_id_fkey"
      columns: ["relacion_id"]
isOneToOne: false
      referencedRelation: "relaciones"
      referencedColumns: ["id"]
    }
                  ]
                },"recibo_devolucion_bultos": {
                  Row: {
                    "bulto_id": string,"cuenta_id": string,"id": string,"lote_id": string,"recibo_id": string
                  }
                  ComputedFields: never
                  Insert: {
                    "bulto_id": string,"cuenta_id": string,"id"?: string,"lote_id": string,"recibo_id": string
                  }
                  Update: {
                    "bulto_id"?: string,"cuenta_id"?: string,"id"?: string,"lote_id"?: string,"recibo_id"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "recibo_devolucion_bultos_bulto_id_fkey"
      columns: ["bulto_id"]
isOneToOne: false
      referencedRelation: "bultos"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "recibo_devolucion_bultos_cuenta_id_fkey"
      columns: ["cuenta_id"]
isOneToOne: false
      referencedRelation: "cuentas"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "recibo_devolucion_bultos_lote_id_fkey"
      columns: ["lote_id"]
isOneToOne: false
      referencedRelation: "lotes_devolucion"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "recibo_devolucion_bultos_recibo_id_fkey"
      columns: ["recibo_id"]
isOneToOne: false
      referencedRelation: "recibos_devolucion"
      referencedColumns: ["id"]
    }
                  ]
                },"recibos_devolucion": {
                  Row: {
                    "archivo_mime": string,"archivo_ruta": string,"archivo_sha256": string,"cuenta_id": string,"fecha_recibo": string,"id": string,"lote_id": string,"recibio_nombre": string,"registrado_en": string,"registrado_por": string
                  }
                  ComputedFields: never
                  Insert: {
                    "archivo_mime": string,"archivo_ruta": string,"archivo_sha256": string,"cuenta_id": string,"fecha_recibo": string,"id"?: string,"lote_id": string,"recibio_nombre": string,"registrado_en"?: string,"registrado_por": string
                  }
                  Update: {
                    "archivo_mime"?: string,"archivo_ruta"?: string,"archivo_sha256"?: string,"cuenta_id"?: string,"fecha_recibo"?: string,"id"?: string,"lote_id"?: string,"recibio_nombre"?: string,"registrado_en"?: string,"registrado_por"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "recibos_devolucion_cuenta_id_fkey"
      columns: ["cuenta_id"]
isOneToOne: false
      referencedRelation: "cuentas"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "recibos_devolucion_lote_id_fkey"
      columns: ["lote_id"]
isOneToOne: false
      referencedRelation: "lotes_devolucion"
      referencedColumns: ["id"]
    }
                  ]
                },"referencias_externas": {
                  Row: {
                    "cuenta_id": string,"envio_id": string,"id": string,"tipo": string,"valor": string
                  }
                  ComputedFields: never
                  Insert: {
                    "cuenta_id": string,"envio_id": string,"id"?: string,"tipo": string,"valor": string
                  }
                  Update: {
                    "cuenta_id"?: string,"envio_id"?: string,"id"?: string,"tipo"?: string,"valor"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "referencias_externas_cuenta_id_fkey"
      columns: ["cuenta_id"]
isOneToOne: false
      referencedRelation: "cuentas"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "referencias_externas_envio_id_fkey"
      columns: ["envio_id"]
isOneToOne: false
      referencedRelation: "envios"
      referencedColumns: ["id"]
    }
                  ]
                },"relacion_bultos": {
                  Row: {
                    "anunciado": boolean,"bulto_id": string,"codigo_propio": boolean,"cuenta_id": string,"envio_id": string,"posicion": number,"relacion_id": string
                  }
                  ComputedFields: never
                  Insert: {
                    "anunciado"?: boolean,"bulto_id": string,"codigo_propio": boolean,"cuenta_id": string,"envio_id": string,"posicion": number,"relacion_id": string
                  }
                  Update: {
                    "anunciado"?: boolean,"bulto_id"?: string,"codigo_propio"?: boolean,"cuenta_id"?: string,"envio_id"?: string,"posicion"?: number,"relacion_id"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "relacion_bultos_bulto_id_fkey"
      columns: ["bulto_id"]
isOneToOne: true
      referencedRelation: "bultos"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "relacion_bultos_cuenta_id_fkey"
      columns: ["cuenta_id"]
isOneToOne: false
      referencedRelation: "cuentas"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "relacion_bultos_envio_id_fkey"
      columns: ["envio_id"]
isOneToOne: false
      referencedRelation: "envios"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "relacion_bultos_relacion_id_fkey"
      columns: ["relacion_id"]
isOneToOne: false
      referencedRelation: "relaciones"
      referencedColumns: ["id"]
    }
                  ]
                },"relacion_filas": {
                  Row: {
                    "creado_en": string,"cuenta_id": string,"envio_id": string | null,"fila": number,"id": string,"motivo": string | null,"referencia": string | null,"relacion_id": string,"resultado": string
                  }
                  ComputedFields: never
                  Insert: {
                    "creado_en"?: string,"cuenta_id": string,"envio_id"?: string | null,"fila": number,"id"?: string,"motivo"?: string | null,"referencia"?: string | null,"relacion_id": string,"resultado": string
                  }
                  Update: {
                    "creado_en"?: string,"cuenta_id"?: string,"envio_id"?: string | null,"fila"?: number,"id"?: string,"motivo"?: string | null,"referencia"?: string | null,"relacion_id"?: string,"resultado"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "relacion_filas_cuenta_id_fkey"
      columns: ["cuenta_id"]
isOneToOne: false
      referencedRelation: "cuentas"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "relacion_filas_envio_id_fkey"
      columns: ["envio_id"]
isOneToOne: false
      referencedRelation: "envios"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "relacion_filas_relacion_id_fkey"
      columns: ["relacion_id"]
isOneToOne: false
      referencedRelation: "relaciones"
      referencedColumns: ["id"]
    }
                  ]
                },"relaciones": {
                  Row: {
                    "actualizado_en": string,"cerrada_en": string | null,"cerrada_por": string | null,"codigo_error": string | null,"creado_en": string,"creado_por": string,"cuenta_id": string,"envios_creados": number,"estado": string,"fecha_anunciada": string,"filas_error": number,"filas_repetidas": number,"filas_total": number | null,"formato": string | null,"id": string,"motivo_cierre": string | null,"nombre_archivo": string | null,"origen": string,"ruta_original": string | null,"sha256": string | null
                  }
                  ComputedFields: never
                  Insert: {
                    "actualizado_en"?: string,"cerrada_en"?: string | null,"cerrada_por"?: string | null,"codigo_error"?: string | null,"creado_en"?: string,"creado_por": string,"cuenta_id": string,"envios_creados"?: number,"estado"?: string,"fecha_anunciada": string,"filas_error"?: number,"filas_repetidas"?: number,"filas_total"?: number | null,"formato"?: string | null,"id"?: string,"motivo_cierre"?: string | null,"nombre_archivo"?: string | null,"origen"?: string,"ruta_original"?: string | null,"sha256"?: string | null
                  }
                  Update: {
                    "actualizado_en"?: string,"cerrada_en"?: string | null,"cerrada_por"?: string | null,"codigo_error"?: string | null,"creado_en"?: string,"creado_por"?: string,"cuenta_id"?: string,"envios_creados"?: number,"estado"?: string,"fecha_anunciada"?: string,"filas_error"?: number,"filas_repetidas"?: number,"filas_total"?: number | null,"formato"?: string | null,"id"?: string,"motivo_cierre"?: string | null,"nombre_archivo"?: string | null,"origen"?: string,"ruta_original"?: string | null,"sha256"?: string | null
                  }
                  Relationships: [
                    {
      foreignKeyName: "relaciones_cuenta_id_fkey"
      columns: ["cuenta_id"]
isOneToOne: false
      referencedRelation: "cuentas"
      referencedColumns: ["id"]
    }
                  ]
                },"repartidores": {
                  Row: {
                    "activo": boolean,"actualizado_en": string,"creado_en": string,"documento": string | null,"documentos": NonNullable<Json>,"id": string,"municipios": (string)[],"nombre": string,"nombre_normalizado": string | null,"tipo_documento": string | null,"usuario_id": string | null,"vinculacion": string
                  }
                  ComputedFields: never
                  Insert: {
                    "activo"?: boolean,"actualizado_en"?: string,"creado_en"?: string,"documento"?: string | null,"documentos"?: NonNullable<Json>,"id"?: string,"municipios"?: (string)[],"nombre": string,"nombre_normalizado"?: string | null,"tipo_documento"?: string | null,"usuario_id"?: string | null,"vinculacion"?: string
                  }
                  Update: {
                    "activo"?: boolean,"actualizado_en"?: string,"creado_en"?: string,"documento"?: string | null,"documentos"?: NonNullable<Json>,"id"?: string,"municipios"?: (string)[],"nombre"?: string,"nombre_normalizado"?: string | null,"tipo_documento"?: string | null,"usuario_id"?: string | null,"vinculacion"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "repartidores_usuario_id_fkey"
      columns: ["usuario_id"]
isOneToOne: false
      referencedRelation: "usuarios"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "repartidores_vinculacion_fk"
      columns: ["vinculacion"]
isOneToOne: false
      referencedRelation: "vinculaciones"
      referencedColumns: ["codigo"]
    }
                  ]
                },"reporte_diario_eventos": {
                  Row: {
                    "cuenta_id": string,"evento_id": string,"reporte_id": string
                  }
                  ComputedFields: never
                  Insert: {
                    "cuenta_id": string,"evento_id": string,"reporte_id": string
                  }
                  Update: {
                    "cuenta_id"?: string,"evento_id"?: string,"reporte_id"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "reporte_diario_eventos_cuenta_id_fkey"
      columns: ["cuenta_id"]
isOneToOne: false
      referencedRelation: "cuentas"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "reporte_diario_eventos_evento_id_fkey"
      columns: ["evento_id"]
isOneToOne: true
      referencedRelation: "eventos"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "reporte_diario_eventos_reporte"
      columns: ["reporte_id","cuenta_id"]
isOneToOne: false
      referencedRelation: "reportes_diarios"
      referencedColumns: ["id","cuenta_id"]
    }
                  ]
                },"reportes_cierre_imile": {
                  Row: {
                    "cerrado_en": string,"cerrado_por": string,"corte": string,"creado_en": string,"cuenta_id": string,"huella": string,"id": string,"periodo": string,"reporte": NonNullable<Json>
                  }
                  ComputedFields: never
                  Insert: {
                    "cerrado_en": string,"cerrado_por": string,"corte": string,"creado_en"?: string,"cuenta_id": string,"huella": string,"id"?: string,"periodo": string,"reporte": NonNullable<Json>
                  }
                  Update: {
                    "cerrado_en"?: string,"cerrado_por"?: string,"corte"?: string,"creado_en"?: string,"cuenta_id"?: string,"huella"?: string,"id"?: string,"periodo"?: string,"reporte"?: NonNullable<Json>
                  }
                  Relationships: [
                    {
      foreignKeyName: "reportes_cierre_imile_cuenta_id_fkey"
      columns: ["cuenta_id"]
isOneToOne: false
      referencedRelation: "cuentas"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "reportes_cierre_imile_periodo_fkey"
      columns: ["periodo"]
isOneToOne: false
      referencedRelation: "periodos_liquidacion"
      referencedColumns: ["periodo"]
    }
                  ]
                },"reportes_diarios": {
                  Row: {
                    "actualizado_en": string,"con_contenido": boolean,"contenido": NonNullable<Json>,"creado_en": string,"cuenta_id": string,"datos_hasta": string,"datos_incompletos": boolean,"dia": string,"emitido_en": string,"huella": string,"id": string,"reconteo": Json | null,"reconteo_en": string | null,"totales": NonNullable<Json>,"xlsx_ruta": string | null,"xlsx_sha256": string | null
                  }
                  ComputedFields: never
                  Insert: {
                    "actualizado_en"?: string,"con_contenido": boolean,"contenido": NonNullable<Json>,"creado_en"?: string,"cuenta_id": string,"datos_hasta": string,"datos_incompletos": boolean,"dia": string,"emitido_en"?: string,"huella": string,"id"?: string,"reconteo"?: Json | null,"reconteo_en"?: string | null,"totales": NonNullable<Json>,"xlsx_ruta"?: string | null,"xlsx_sha256"?: string | null
                  }
                  Update: {
                    "actualizado_en"?: string,"con_contenido"?: boolean,"contenido"?: NonNullable<Json>,"creado_en"?: string,"cuenta_id"?: string,"datos_hasta"?: string,"datos_incompletos"?: boolean,"dia"?: string,"emitido_en"?: string,"huella"?: string,"id"?: string,"reconteo"?: Json | null,"reconteo_en"?: string | null,"totales"?: NonNullable<Json>,"xlsx_ruta"?: string | null,"xlsx_sha256"?: string | null
                  }
                  Relationships: [
                    {
      foreignKeyName: "reportes_diarios_cuenta_id_fkey"
      columns: ["cuenta_id"]
isOneToOne: false
      referencedRelation: "cuentas"
      referencedColumns: ["id"]
    }
                  ]
                },"roles": {
                  Row: {
                    "activo": boolean,"ambito": string,"codigo": string,"nombre": string
                  }
                  ComputedFields: never
                  Insert: {
                    "activo"?: boolean,"ambito": string,"codigo": string,"nombre": string
                  }
                  Update: {
                    "activo"?: boolean,"ambito"?: string,"codigo"?: string,"nombre"?: string
                  }
                  Relationships: [
                    
                  ]
                },"servicios": {
                  Row: {
                    "activo": boolean,"codigo": string,"nombre": string
                  }
                  ComputedFields: never
                  Insert: {
                    "activo"?: boolean,"codigo": string,"nombre": string
                  }
                  Update: {
                    "activo"?: boolean,"codigo"?: string,"nombre"?: string
                  }
                  Relationships: [
                    
                  ]
                },"tarifa_revisiones": {
                  Row: {
                    "creado_en": string,"creado_por": string,"cuenta_id": string | null,"envios_cambiados": number,"id": string,"motivo": string | null,"numero": number,"tarifa_id": string,"tipo": string
                  }
                  ComputedFields: never
                  Insert: {
                    "creado_en"?: string,"creado_por": string,"cuenta_id"?: string | null,"envios_cambiados"?: number,"id"?: string,"motivo"?: string | null,"numero": number,"tarifa_id": string,"tipo": string
                  }
                  Update: {
                    "creado_en"?: string,"creado_por"?: string,"cuenta_id"?: string | null,"envios_cambiados"?: number,"id"?: string,"motivo"?: string | null,"numero"?: number,"tarifa_id"?: string,"tipo"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "tarifa_revisiones_creado_por_fkey"
      columns: ["creado_por"]
isOneToOne: false
      referencedRelation: "usuarios"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "tarifa_revisiones_cuenta_id_fkey"
      columns: ["cuenta_id"]
isOneToOne: false
      referencedRelation: "cuentas"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "tarifa_revisiones_tarifa_id_fkey"
      columns: ["tarifa_id"]
isOneToOne: false
      referencedRelation: "tarifas_cuenta"
      referencedColumns: ["id"]
    }
                  ]
                },"tarifa_valores": {
                  Row: {
                    "base": number,"bulto_adicional": number,"cuenta_id": string | null,"devolucion": number | null,"id": string,"kilo_adicional": number,"kilos_incluidos": number | null,"municipio_codigo": string | null,"revision_id": string,"zona_id": string | null
                  }
                  ComputedFields: never
                  Insert: {
                    "base": number,"bulto_adicional"?: number,"cuenta_id"?: string | null,"devolucion"?: number | null,"id"?: string,"kilo_adicional"?: number,"kilos_incluidos"?: number | null,"municipio_codigo"?: string | null,"revision_id": string,"zona_id"?: string | null
                  }
                  Update: {
                    "base"?: number,"bulto_adicional"?: number,"cuenta_id"?: string | null,"devolucion"?: number | null,"id"?: string,"kilo_adicional"?: number,"kilos_incluidos"?: number | null,"municipio_codigo"?: string | null,"revision_id"?: string,"zona_id"?: string | null
                  }
                  Relationships: [
                    {
      foreignKeyName: "tarifa_valores_cuenta_id_fkey"
      columns: ["cuenta_id"]
isOneToOne: false
      referencedRelation: "cuentas"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "tarifa_valores_municipio_codigo_fkey"
      columns: ["municipio_codigo"]
isOneToOne: false
      referencedRelation: "municipios"
      referencedColumns: ["codigo"]
    },{
      foreignKeyName: "tarifa_valores_revision_id_fkey"
      columns: ["revision_id"]
isOneToOne: false
      referencedRelation: "tarifa_revisiones"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "tarifa_valores_zona_id_fkey"
      columns: ["zona_id"]
isOneToOne: false
      referencedRelation: "zonas"
      referencedColumns: ["id"]
    }
                  ]
                },"tarifas_cuenta": {
                  Row: {
                    "creado_en": string,"creado_por": string,"cuenta_id": string | null,"id": string,"revision_actual": number,"servicio": string,"vigente_desde": string,"vigente_hasta": string | null
                  }
                  ComputedFields: never
                  Insert: {
                    "creado_en"?: string,"creado_por": string,"cuenta_id"?: string | null,"id"?: string,"revision_actual"?: number,"servicio"?: string,"vigente_desde": string,"vigente_hasta"?: string | null
                  }
                  Update: {
                    "creado_en"?: string,"creado_por"?: string,"cuenta_id"?: string | null,"id"?: string,"revision_actual"?: number,"servicio"?: string,"vigente_desde"?: string,"vigente_hasta"?: string | null
                  }
                  Relationships: [
                    {
      foreignKeyName: "tarifas_cuenta_creado_por_fkey"
      columns: ["creado_por"]
isOneToOne: false
      referencedRelation: "usuarios"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "tarifas_cuenta_cuenta_id_fkey"
      columns: ["cuenta_id"]
isOneToOne: false
      referencedRelation: "cuentas"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "tarifas_cuenta_servicio_fkey"
      columns: ["servicio"]
isOneToOne: false
      referencedRelation: "servicios"
      referencedColumns: ["codigo"]
    }
                  ]
                },"tarifas_repartidor": {
                  Row: {
                    "actualizado_en": string,"creado_en": string,"id": string,"municipio_codigo": string | null,"repartidor_id": string,"valor": number,"vigente_desde": string,"vigente_hasta": string | null
                  }
                  ComputedFields: never
                  Insert: {
                    "actualizado_en"?: string,"creado_en"?: string,"id"?: string,"municipio_codigo"?: string | null,"repartidor_id": string,"valor": number,"vigente_desde": string,"vigente_hasta"?: string | null
                  }
                  Update: {
                    "actualizado_en"?: string,"creado_en"?: string,"id"?: string,"municipio_codigo"?: string | null,"repartidor_id"?: string,"valor"?: number,"vigente_desde"?: string,"vigente_hasta"?: string | null
                  }
                  Relationships: [
                    {
      foreignKeyName: "tarifas_repartidor_municipio_codigo_fkey"
      columns: ["municipio_codigo"]
isOneToOne: false
      referencedRelation: "municipios"
      referencedColumns: ["codigo"]
    },{
      foreignKeyName: "tarifas_repartidor_repartidor_id_fkey"
      columns: ["repartidor_id"]
isOneToOne: false
      referencedRelation: "repartidores"
      referencedColumns: ["id"]
    }
                  ]
                },"textos_legales": {
                  Row: {
                    "codigo": string,"hash_texto": string,"publicado_en": string,"version": string
                  }
                  ComputedFields: never
                  Insert: {
                    "codigo": string,"hash_texto": string,"publicado_en"?: string,"version": string
                  }
                  Update: {
                    "codigo"?: string,"hash_texto"?: string,"publicado_en"?: string,"version"?: string
                  }
                  Relationships: [
                    
                  ]
                },"tipos_documento_repartidor": {
                  Row: {
                    "activo": boolean,"codigo": string,"nombre": string,"vence": boolean
                  }
                  ComputedFields: never
                  Insert: {
                    "activo"?: boolean,"codigo": string,"nombre": string,"vence": boolean
                  }
                  Update: {
                    "activo"?: boolean,"codigo"?: string,"nombre"?: string,"vence"?: boolean
                  }
                  Relationships: [
                    
                  ]
                },"tipos_receptor": {
                  Row: {
                    "activo": boolean,"alias": (string)[],"codigo": string,"nombre": string
                  }
                  ComputedFields: never
                  Insert: {
                    "activo"?: boolean,"alias"?: (string)[],"codigo": string,"nombre": string
                  }
                  Update: {
                    "activo"?: boolean,"alias"?: (string)[],"codigo"?: string,"nombre"?: string
                  }
                  Relationships: [
                    
                  ]
                },"tipos_vehiculo": {
                  Row: {
                    "activo": boolean,"codigo": string,"nombre": string
                  }
                  ComputedFields: never
                  Insert: {
                    "activo"?: boolean,"codigo": string,"nombre": string
                  }
                  Update: {
                    "activo"?: boolean,"codigo"?: string,"nombre"?: string
                  }
                  Relationships: [
                    
                  ]
                },"usuarios": {
                  Row: {
                    "actualizado_en": string,"creado_en": string,"cuenta_id": string | null,"dispositivo_id": string | null,"estado": string,"id": string,"nombre": string,"org_tipo": string,"roles": (string)[]
                  }
                  ComputedFields: never
                  Insert: {
                    "actualizado_en"?: string,"creado_en"?: string,"cuenta_id"?: string | null,"dispositivo_id"?: string | null,"estado"?: string,"id": string,"nombre": string,"org_tipo": string,"roles"?: (string)[]
                  }
                  Update: {
                    "actualizado_en"?: string,"creado_en"?: string,"cuenta_id"?: string | null,"dispositivo_id"?: string | null,"estado"?: string,"id"?: string,"nombre"?: string,"org_tipo"?: string,"roles"?: (string)[]
                  }
                  Relationships: [
                    {
      foreignKeyName: "usuarios_cuenta_id_fkey"
      columns: ["cuenta_id"]
isOneToOne: false
      referencedRelation: "cuentas"
      referencedColumns: ["id"]
    }
                  ]
                },"vehiculo_conductores": {
                  Row: {
                    "por_defecto": boolean,"repartidor_id": string,"vehiculo_id": string
                  }
                  ComputedFields: never
                  Insert: {
                    "por_defecto"?: boolean,"repartidor_id": string,"vehiculo_id": string
                  }
                  Update: {
                    "por_defecto"?: boolean,"repartidor_id"?: string,"vehiculo_id"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "vehiculo_conductores_repartidor_id_fkey"
      columns: ["repartidor_id"]
isOneToOne: false
      referencedRelation: "repartidores"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "vehiculo_conductores_vehiculo_id_fkey"
      columns: ["vehiculo_id"]
isOneToOne: false
      referencedRelation: "vehiculos"
      referencedColumns: ["id"]
    }
                  ]
                },"vehiculos": {
                  Row: {
                    "activo": boolean,"actualizado_en": string,"capacidad": number,"categoria_licencia_requerida": string,"creado_en": string,"creado_por": string | null,"id": string,"placa": string,"propietario_nombre": string | null,"propietario_repartidor_id": string | null,"propietario_tipo": string,"rtm_vence": string | null,"soat_vence": string | null,"tipo": string
                  }
                  ComputedFields: never
                  Insert: {
                    "activo"?: boolean,"actualizado_en"?: string,"capacidad": number,"categoria_licencia_requerida": string,"creado_en"?: string,"creado_por"?: string | null,"id"?: string,"placa": string,"propietario_nombre"?: string | null,"propietario_repartidor_id"?: string | null,"propietario_tipo": string,"rtm_vence"?: string | null,"soat_vence"?: string | null,"tipo": string
                  }
                  Update: {
                    "activo"?: boolean,"actualizado_en"?: string,"capacidad"?: number,"categoria_licencia_requerida"?: string,"creado_en"?: string,"creado_por"?: string | null,"id"?: string,"placa"?: string,"propietario_nombre"?: string | null,"propietario_repartidor_id"?: string | null,"propietario_tipo"?: string,"rtm_vence"?: string | null,"soat_vence"?: string | null,"tipo"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "vehiculos_categoria_licencia_requerida_fkey"
      columns: ["categoria_licencia_requerida"]
isOneToOne: false
      referencedRelation: "categorias_licencia"
      referencedColumns: ["codigo"]
    },{
      foreignKeyName: "vehiculos_propietario_repartidor_id_fkey"
      columns: ["propietario_repartidor_id"]
isOneToOne: false
      referencedRelation: "repartidores"
      referencedColumns: ["id"]
    },{
      foreignKeyName: "vehiculos_tipo_fkey"
      columns: ["tipo"]
isOneToOne: false
      referencedRelation: "tipos_vehiculo"
      referencedColumns: ["codigo"]
    }
                  ]
                },"vinculaciones": {
                  Row: {
                    "activo": boolean,"codigo": string,"nombre": string
                  }
                  ComputedFields: never
                  Insert: {
                    "activo"?: boolean,"codigo": string,"nombre": string
                  }
                  Update: {
                    "activo"?: boolean,"codigo"?: string,"nombre"?: string
                  }
                  Relationships: [
                    
                  ]
                },"zonas": {
                  Row: {
                    "activo": boolean,"codigo": string,"id": string,"municipio_codigo": string,"nombre": string
                  }
                  ComputedFields: never
                  Insert: {
                    "activo"?: boolean,"codigo": string,"id"?: string,"municipio_codigo": string,"nombre": string
                  }
                  Update: {
                    "activo"?: boolean,"codigo"?: string,"id"?: string,"municipio_codigo"?: string,"nombre"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "zonas_municipio_codigo_fkey"
      columns: ["municipio_codigo"]
isOneToOne: false
      referencedRelation: "municipios"
      referencedColumns: ["codigo"]
    }
                  ]
                }
          }
          Views: {
            [_ in never]: never
          }
          Functions: {
            "correos_administradores":
{ Args: { "p_cuenta": string }; Returns: string[]
                           },
"es_interno":
{ Args: Record<PropertyKey, never>; Returns: boolean
                           },
"evento_en_curso_es_ultimo":
{ Args: { "p_envio": string }; Returns: boolean
                           },
"hora_efectiva":
{ Args: { "ev": Omit<Database["app"]['Tables']["eventos"]['Row'], Database["app"]['Tables']["eventos"]['ComputedFields']> }; Returns: string
                           },
"id_auth_por_correo":
{ Args: { "p_correo": string }; Returns: string
                           },
"org_id":
{ Args: Record<PropertyKey, never>; Returns: string
                           },
"org_tipo":
{ Args: Record<PropertyKey, never>; Returns: string
                           },
"set_contexto":
{ Args: { "p_org_id": string,"p_org_tipo": string,"p_roles": (string)[],"p_usuario_id"?: string }; Returns: undefined
                           },
"tiene_rol":
{ Args: { "r": string }; Returns: boolean
                           },
"usuario_id":
{ Args: Record<PropertyKey, never>; Returns: string
                           },
"usuario_sesion":
{ Args: { "p_id": string }; Returns: {
              "cuenta_id": string,"estado": string,"estado_cuenta": string,"org_tipo": string,"roles": (string)[]
            }[]
                           }
          }
          Enums: {
            "actor_tipo": "USUARIO"|"CONECTOR"|"SISTEMA","estado_facturacion": "NO_FACTURABLE"|"FACTURABLE"|"PREFACTURADO"|"FACTURADO","estado_operativo": "GUIA_CREADA"|"PENDIENTE_RECOGIDA"|"EN_TRANSITO_A_LUCG"|"RECIBIDO_BODEGA"|"CON_DIFERENCIA_RECEPCION"|"DISPONIBLE_ASIGNACION"|"BLOQUEADO_BODEGA"|"ASIGNADO"|"EN_PODER_REPARTIDOR"|"EN_RUTA"|"ENTREGADO"|"ENTREGADO_PARCIAL"|"CON_NOVEDAD"|"REPROGRAMADO"|"DEVUELTO_BODEGA"|"FALTANTE"|"EN_DEVOLUCION"|"DEVUELTO_REMITENTE"|"ENTREGADO_TRANSPORTADOR_TERCERO"|"SINIESTRADO"|"ANULADO","estado_recaudo": "NO_APLICA"|"PENDIENTE"|"COBRADO"|"LEGALIZADO"|"GIRADO","tipo_cuenta": "ALIADO"|"DIRECTO"|"OCASIONAL"|"TIENDA","tipo_custodia": "ALIADO"|"VEHICULO_TRONCAL"|"BODEGA"|"REPARTIDOR"|"DESTINATARIO"|"REMITENTE"|"TRANSPORTADOR_TERCERO"|"NINGUNA","tipo_evento": "ENVIO_CREADO"|"RELACION_IMPORTADA"|"RECEPCION_ESCANEO"|"RECEPCION_CERRADA"|"DIFERENCIA_RECEPCION"|"CLASIFICADO"|"BLOQUEADO"|"DESBLOQUEADO"|"ASIGNADO"|"DESASIGNADO"|"CUSTODIA_REPARTIDOR"|"RUTA_INICIADA"|"INTENTO_EXITOSO"|"INTENTO_PARCIAL"|"INTENTO_FALLIDO"|"NOVEDAD_DECISION"|"REPROGRAMADO"|"TRANSFERENCIA"|"RETORNO_BODEGA"|"FALTANTE"|"LOTE_DEVOLUCION"|"DEVUELTO"|"ENTREGA_TRANSPORTADOR_TERCERO"|"SINIESTRO"|"ANULADO"|"RECAUDO_COBRADO"|"RECAUDO_LEGALIZADO"|"RECAUDO_GIRADO"|"CARGO_GENERADO"|"IMILE_LLEGADA"|"IMILE_ENTREGA"|"CORRECCION"
          }
          CompositeTypes: {
            [_ in never]: never
          }
        }
}

type DatabaseWithoutInternals = Omit<Database, '__InternalSupabase'>

type DefaultSchema = DatabaseWithoutInternals[Extract<keyof Database, "app">]

export type Tables<
  DefaultSchemaTableNameOrOptions extends
    | keyof (DefaultSchema["Tables"] & DefaultSchema["Views"])
    | { schema: keyof DatabaseWithoutInternals },
  TableName extends DefaultSchemaTableNameOrOptions extends {
    schema: keyof DatabaseWithoutInternals
  }
    ? keyof (DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Tables"] &
        DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Views"])
    : never = never
> = DefaultSchemaTableNameOrOptions extends { schema: keyof DatabaseWithoutInternals }
  ? (DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Tables"] &
      DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Views"])[TableName] extends {
      Row: infer R
    }
    ? R
    : never
  : DefaultSchemaTableNameOrOptions extends keyof (DefaultSchema["Tables"] & DefaultSchema["Views"])
  ? (DefaultSchema["Tables"] & DefaultSchema["Views"])[DefaultSchemaTableNameOrOptions] extends {
      Row: infer R
    }
    ? R
    : never
  : never

export type TablesInsert<
  DefaultSchemaTableNameOrOptions extends
    | keyof DefaultSchema["Tables"]
    | { schema: keyof DatabaseWithoutInternals },
  TableName extends DefaultSchemaTableNameOrOptions extends {
    schema: keyof DatabaseWithoutInternals
  }
    ? keyof DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Tables"]
    : never = never
> = DefaultSchemaTableNameOrOptions extends { schema: keyof DatabaseWithoutInternals }
  ? DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Tables"][TableName] extends {
      Insert: infer I
    }
    ? I
    : never
  : DefaultSchemaTableNameOrOptions extends keyof DefaultSchema["Tables"]
  ? DefaultSchema["Tables"][DefaultSchemaTableNameOrOptions] extends {
      Insert: infer I
    }
    ? I
    : never
  : never

export type TablesUpdate<
  DefaultSchemaTableNameOrOptions extends
    | keyof DefaultSchema["Tables"]
    | { schema: keyof DatabaseWithoutInternals },
  TableName extends DefaultSchemaTableNameOrOptions extends {
    schema: keyof DatabaseWithoutInternals
  }
    ? keyof DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Tables"]
    : never = never
> = DefaultSchemaTableNameOrOptions extends { schema: keyof DatabaseWithoutInternals }
  ? DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Tables"][TableName] extends {
      Update: infer U
    }
    ? U
    : never
  : DefaultSchemaTableNameOrOptions extends keyof DefaultSchema["Tables"]
  ? DefaultSchema["Tables"][DefaultSchemaTableNameOrOptions] extends {
      Update: infer U
    }
    ? U
    : never
  : never

export type Enums<
  DefaultSchemaEnumNameOrOptions extends
    | keyof DefaultSchema["Enums"]
    | { schema: keyof DatabaseWithoutInternals },
  EnumName extends DefaultSchemaEnumNameOrOptions extends {
    schema: keyof DatabaseWithoutInternals
  }
    ? keyof DatabaseWithoutInternals[DefaultSchemaEnumNameOrOptions["schema"]]["Enums"]
    : never = never
> = DefaultSchemaEnumNameOrOptions extends { schema: keyof DatabaseWithoutInternals }
  ? DatabaseWithoutInternals[DefaultSchemaEnumNameOrOptions["schema"]]["Enums"][EnumName]
  : DefaultSchemaEnumNameOrOptions extends keyof DefaultSchema["Enums"]
  ? DefaultSchema["Enums"][DefaultSchemaEnumNameOrOptions]
  : never

export type CompositeTypes<
  PublicCompositeTypeNameOrOptions extends
    | keyof DefaultSchema["CompositeTypes"]
    | { schema: keyof DatabaseWithoutInternals },
  CompositeTypeName extends PublicCompositeTypeNameOrOptions extends {
    schema: keyof DatabaseWithoutInternals
  }
    ? keyof DatabaseWithoutInternals[PublicCompositeTypeNameOrOptions["schema"]]["CompositeTypes"]
    : never = never
> = PublicCompositeTypeNameOrOptions extends { schema: keyof DatabaseWithoutInternals }
  ? DatabaseWithoutInternals[PublicCompositeTypeNameOrOptions["schema"]]["CompositeTypes"][CompositeTypeName]
  : PublicCompositeTypeNameOrOptions extends keyof DefaultSchema["CompositeTypes"]
  ? DefaultSchema["CompositeTypes"][PublicCompositeTypeNameOrOptions]
  : never

export const Constants = {
  "app": {
          Enums: {
            "actor_tipo": ["USUARIO", "CONECTOR", "SISTEMA"],"estado_facturacion": ["NO_FACTURABLE", "FACTURABLE", "PREFACTURADO", "FACTURADO"],"estado_operativo": ["GUIA_CREADA", "PENDIENTE_RECOGIDA", "EN_TRANSITO_A_LUCG", "RECIBIDO_BODEGA", "CON_DIFERENCIA_RECEPCION", "DISPONIBLE_ASIGNACION", "BLOQUEADO_BODEGA", "ASIGNADO", "EN_PODER_REPARTIDOR", "EN_RUTA", "ENTREGADO", "ENTREGADO_PARCIAL", "CON_NOVEDAD", "REPROGRAMADO", "DEVUELTO_BODEGA", "FALTANTE", "EN_DEVOLUCION", "DEVUELTO_REMITENTE", "ENTREGADO_TRANSPORTADOR_TERCERO", "SINIESTRADO", "ANULADO"],"estado_recaudo": ["NO_APLICA", "PENDIENTE", "COBRADO", "LEGALIZADO", "GIRADO"],"tipo_cuenta": ["ALIADO", "DIRECTO", "OCASIONAL", "TIENDA"],"tipo_custodia": ["ALIADO", "VEHICULO_TRONCAL", "BODEGA", "REPARTIDOR", "DESTINATARIO", "REMITENTE", "TRANSPORTADOR_TERCERO", "NINGUNA"],"tipo_evento": ["ENVIO_CREADO", "RELACION_IMPORTADA", "RECEPCION_ESCANEO", "RECEPCION_CERRADA", "DIFERENCIA_RECEPCION", "CLASIFICADO", "BLOQUEADO", "DESBLOQUEADO", "ASIGNADO", "DESASIGNADO", "CUSTODIA_REPARTIDOR", "RUTA_INICIADA", "INTENTO_EXITOSO", "INTENTO_PARCIAL", "INTENTO_FALLIDO", "NOVEDAD_DECISION", "REPROGRAMADO", "TRANSFERENCIA", "RETORNO_BODEGA", "FALTANTE", "LOTE_DEVOLUCION", "DEVUELTO", "ENTREGA_TRANSPORTADOR_TERCERO", "SINIESTRO", "ANULADO", "RECAUDO_COBRADO", "RECAUDO_LEGALIZADO", "RECAUDO_GIRADO", "CARGO_GENERADO", "IMILE_LLEGADA", "IMILE_ENTREGA", "CORRECCION"]
          }
        }
} as const
