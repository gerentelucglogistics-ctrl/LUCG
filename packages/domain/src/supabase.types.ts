
export type Json = string | number | boolean | null | { [key: string]: Json | undefined } | Json[]

export type Database = {
  
  "app": {
          Tables: {
            "auditoria": {
                  Row: {
                    "accion": string,"actor_id": string | null,"hora": string,"id": number,"motivo": string | null,"objeto": string,"objeto_id": string | null,"valor_anterior": Json | null,"valor_nuevo": Json | null
                  }
                  ComputedFields: never
                  Insert: {
                    "accion": string,"actor_id"?: string | null,"hora"?: string,"id"?: number,"motivo"?: string | null,"objeto": string,"objeto_id"?: string | null,"valor_anterior"?: Json | null,"valor_nuevo"?: Json | null
                  }
                  Update: {
                    "accion"?: string,"actor_id"?: string | null,"hora"?: string,"id"?: number,"motivo"?: string | null,"objeto"?: string,"objeto_id"?: string | null,"valor_anterior"?: Json | null,"valor_nuevo"?: Json | null
                  }
                  Relationships: [
                    
                  ]
                },"bultos": {
                  Row: {
                    "codigo": string,"cuenta_id": string,"custodia_id": string | null,"custodia_tipo": Database["app"]['Enums']["tipo_custodia"],"dimensiones": Json | null,"envio_id": string,"estado": Database["app"]['Enums']["estado_operativo"],"id": string,"peso": number | null
                  }
                  ComputedFields: never
                  Insert: {
                    "codigo": string,"cuenta_id": string,"custodia_id"?: string | null,"custodia_tipo"?: Database["app"]['Enums']["tipo_custodia"],"dimensiones"?: Json | null,"envio_id": string,"estado"?: Database["app"]['Enums']["estado_operativo"],"id"?: string,"peso"?: number | null
                  }
                  Update: {
                    "codigo"?: string,"cuenta_id"?: string,"custodia_id"?: string | null,"custodia_tipo"?: Database["app"]['Enums']["tipo_custodia"],"dimensiones"?: Json | null,"envio_id"?: string,"estado"?: Database["app"]['Enums']["estado_operativo"],"id"?: string,"peso"?: number | null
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
                },"causas_novedad": {
                  Row: {
                    "activo": boolean,"alias": (string)[],"categoria": string,"codigo": string,"nombre": string,"origen": string
                  }
                  ComputedFields: never
                  Insert: {
                    "activo"?: boolean,"alias"?: (string)[],"categoria": string,"codigo": string,"nombre": string,"origen": string
                  }
                  Update: {
                    "activo"?: boolean,"alias"?: (string)[],"categoria"?: string,"codigo"?: string,"nombre"?: string,"origen"?: string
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
                },"cuentas": {
                  Row: {
                    "actualizado_en": string,"contacto": NonNullable<Json>,"creado_en": string,"estado": string,"id": string,"nit": string | null,"nombre": string,"tipo": Database["app"]['Enums']["tipo_cuenta"]
                  }
                  ComputedFields: never
                  Insert: {
                    "actualizado_en"?: string,"contacto"?: NonNullable<Json>,"creado_en"?: string,"estado"?: string,"id"?: string,"nit"?: string | null,"nombre": string,"tipo": Database["app"]['Enums']["tipo_cuenta"]
                  }
                  Update: {
                    "actualizado_en"?: string,"contacto"?: NonNullable<Json>,"creado_en"?: string,"estado"?: string,"id"?: string,"nit"?: string | null,"nombre"?: string,"tipo"?: Database["app"]['Enums']["tipo_cuenta"]
                  }
                  Relationships: [
                    
                  ]
                },"envios": {
                  Row: {
                    "actualizado_en": string,"creado_en": string,"cuenta_id": string,"custodia_id": string | null,"custodia_tipo": Database["app"]['Enums']["tipo_custodia"],"datos_incompletos": boolean,"destinatario": NonNullable<Json>,"direccion": string | null,"estado_facturacion": Database["app"]['Enums']["estado_facturacion"],"estado_operativo": Database["app"]['Enums']["estado_operativo"],"estado_recaudo": Database["app"]['Enums']["estado_recaudo"],"fecha_limite": string | null,"guia_lucg": string,"id": string,"marcas": (string)[],"monto_recaudo": number | null,"municipio_codigo": string | null,"remitente": NonNullable<Json>,"servicio": string | null,"valor_declarado": number | null,"zona_id": string | null
                  }
                  ComputedFields: never
                  Insert: {
                    "actualizado_en"?: string,"creado_en"?: string,"cuenta_id": string,"custodia_id"?: string | null,"custodia_tipo"?: Database["app"]['Enums']["tipo_custodia"],"datos_incompletos"?: boolean,"destinatario"?: NonNullable<Json>,"direccion"?: string | null,"estado_facturacion"?: Database["app"]['Enums']["estado_facturacion"],"estado_operativo"?: Database["app"]['Enums']["estado_operativo"],"estado_recaudo"?: Database["app"]['Enums']["estado_recaudo"],"fecha_limite"?: string | null,"guia_lucg"?: string,"id"?: string,"marcas"?: (string)[],"monto_recaudo"?: number | null,"municipio_codigo"?: string | null,"remitente"?: NonNullable<Json>,"servicio"?: string | null,"valor_declarado"?: number | null,"zona_id"?: string | null
                  }
                  Update: {
                    "actualizado_en"?: string,"creado_en"?: string,"cuenta_id"?: string,"custodia_id"?: string | null,"custodia_tipo"?: Database["app"]['Enums']["tipo_custodia"],"datos_incompletos"?: boolean,"destinatario"?: NonNullable<Json>,"direccion"?: string | null,"estado_facturacion"?: Database["app"]['Enums']["estado_facturacion"],"estado_operativo"?: Database["app"]['Enums']["estado_operativo"],"estado_recaudo"?: Database["app"]['Enums']["estado_recaudo"],"fecha_limite"?: string | null,"guia_lucg"?: string,"id"?: string,"marcas"?: (string)[],"monto_recaudo"?: number | null,"municipio_codigo"?: string | null,"remitente"?: NonNullable<Json>,"servicio"?: string | null,"valor_declarado"?: number | null,"zona_id"?: string | null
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
      foreignKeyName: "envios_zona_id_fkey"
      columns: ["zona_id"]
isOneToOne: false
      referencedRelation: "zonas"
      referencedColumns: ["id"]
    }
                  ]
                },"equivalencias_repartidor": {
                  Row: {
                    "confirmado": boolean,"creado_en": string,"cuenta_id": string,"id": string,"nombre_externo_normalizado": string,"repartidor_id": string | null
                  }
                  ComputedFields: never
                  Insert: {
                    "confirmado"?: boolean,"creado_en"?: string,"cuenta_id": string,"id"?: string,"nombre_externo_normalizado": string,"repartidor_id"?: string | null
                  }
                  Update: {
                    "confirmado"?: boolean,"creado_en"?: string,"cuenta_id"?: string,"id"?: string,"nombre_externo_normalizado"?: string,"repartidor_id"?: string | null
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
    }
                  ]
                },"eventos": {
                  Row: {
                    "actor_id": string | null,"actor_tipo": Database["app"]['Enums']["actor_tipo"],"bulto_id": string | null,"coordenadas": unknown,"corrige_evento_id": string | null,"cuenta_id": string,"dispositivo_id": string | null,"envio_id": string,"evidencia_pendiente": boolean,"hora_dispositivo": string | null,"hora_servidor": string,"id": string,"payload": NonNullable<Json>,"tipo": Database["app"]['Enums']["tipo_evento"],"ubicacion_id": string | null
                  }
                  ComputedFields: never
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
                },"idempotencia": {
                  Row: {
                    "clave": string,"expira_en": string,"hash_cuerpo": string,"respuesta": Json | null
                  }
                  ComputedFields: never
                  Insert: {
                    "clave": string,"expira_en": string,"hash_cuerpo": string,"respuesta"?: Json | null
                  }
                  Update: {
                    "clave"?: string,"expira_en"?: string,"hash_cuerpo"?: string,"respuesta"?: Json | null
                  }
                  Relationships: [
                    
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
                },"repartidores": {
                  Row: {
                    "activo": boolean,"actualizado_en": string,"creado_en": string,"documento": string | null,"documentos": NonNullable<Json>,"id": string,"municipios": (string)[],"nombre": string,"tarifa_por_entrega": number | null,"usuario_id": string | null,"vinculacion": string
                  }
                  ComputedFields: never
                  Insert: {
                    "activo"?: boolean,"actualizado_en"?: string,"creado_en"?: string,"documento"?: string | null,"documentos"?: NonNullable<Json>,"id"?: string,"municipios"?: (string)[],"nombre": string,"tarifa_por_entrega"?: number | null,"usuario_id"?: string | null,"vinculacion"?: string
                  }
                  Update: {
                    "activo"?: boolean,"actualizado_en"?: string,"creado_en"?: string,"documento"?: string | null,"documentos"?: NonNullable<Json>,"id"?: string,"municipios"?: (string)[],"nombre"?: string,"tarifa_por_entrega"?: number | null,"usuario_id"?: string | null,"vinculacion"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "repartidores_usuario_id_fkey"
      columns: ["usuario_id"]
isOneToOne: false
      referencedRelation: "usuarios"
      referencedColumns: ["id"]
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
            "es_interno":
{ Args: Record<PropertyKey, never>; Returns: boolean
                           },
"evento_en_curso_es_ultimo":
{ Args: { "p_envio": string }; Returns: boolean
                           },
"org_id":
{ Args: Record<PropertyKey, never>; Returns: string
                           },
"org_tipo":
{ Args: Record<PropertyKey, never>; Returns: string
                           },
"set_contexto":
{ Args: { "p_org_id": string,"p_org_tipo": string,"p_roles": (string)[] }; Returns: undefined
                           },
"tiene_rol":
{ Args: { "r": string }; Returns: boolean
                           }
          }
          Enums: {
            "actor_tipo": "USUARIO"|"CONECTOR"|"SISTEMA","estado_facturacion": "NO_FACTURABLE"|"FACTURABLE"|"PREFACTURADO"|"FACTURADO","estado_operativo": "GUIA_CREADA"|"PENDIENTE_RECOGIDA"|"EN_TRANSITO_A_LUCG"|"RECIBIDO_BODEGA"|"CON_DIFERENCIA_RECEPCION"|"DISPONIBLE_ASIGNACION"|"BLOQUEADO_BODEGA"|"ASIGNADO"|"EN_PODER_REPARTIDOR"|"EN_RUTA"|"ENTREGADO"|"ENTREGADO_PARCIAL"|"CON_NOVEDAD"|"REPROGRAMADO"|"DEVUELTO_BODEGA"|"FALTANTE"|"EN_DEVOLUCION"|"DEVUELTO_REMITENTE"|"ENTREGADO_TRANSPORTADOR_TERCERO"|"SINIESTRADO"|"ANULADO","estado_recaudo": "NO_APLICA"|"PENDIENTE"|"COBRADO"|"LEGALIZADO"|"GIRADO","tipo_cuenta": "ALIADO"|"DIRECTO"|"OCASIONAL"|"TIENDA","tipo_custodia": "ALIADO"|"VEHICULO_TRONCAL"|"BODEGA"|"REPARTIDOR"|"DESTINATARIO"|"REMITENTE"|"TRANSPORTADOR_TERCERO"|"NINGUNA","tipo_evento": "ENVIO_CREADO"|"RELACION_IMPORTADA"|"RECEPCION_ESCANEO"|"RECEPCION_CERRADA"|"DIFERENCIA_RECEPCION"|"CLASIFICADO"|"BLOQUEADO"|"DESBLOQUEADO"|"ASIGNADO"|"DESASIGNADO"|"CUSTODIA_REPARTIDOR"|"RUTA_INICIADA"|"INTENTO_EXITOSO"|"INTENTO_PARCIAL"|"INTENTO_FALLIDO"|"NOVEDAD_DECISION"|"REPROGRAMADO"|"TRANSFERENCIA"|"RETORNO_BODEGA"|"FALTANTE"|"LOTE_DEVOLUCION"|"DEVUELTO"|"ENTREGA_TRANSPORTADOR_TERCERO"|"SINIESTRO"|"ANULADO"|"RECAUDO_COBRADO"|"RECAUDO_LEGALIZADO"|"RECAUDO_GIRADO"|"CARGO_GENERADO"|"IMILE_LLEGADA"|"IMILE_ENTREGA"|"CORRECCION"
          }
          CompositeTypes: {
            [_ in never]: never
          }
        },"public": {
          Tables: {
            "procrastinate_events": {
                  Row: {
                    "at": string | null,"id": number,"job_id": number,"type": Database["public"]['Enums']["procrastinate_job_event_type"] | null
                  }
                  ComputedFields: never
                  Insert: {
                    "at"?: string | null,"id"?: number,"job_id": number,"type"?: Database["public"]['Enums']["procrastinate_job_event_type"] | null
                  }
                  Update: {
                    "at"?: string | null,"id"?: number,"job_id"?: number,"type"?: Database["public"]['Enums']["procrastinate_job_event_type"] | null
                  }
                  Relationships: [
                    {
      foreignKeyName: "procrastinate_events_job_id_fkey"
      columns: ["job_id"]
isOneToOne: false
      referencedRelation: "procrastinate_jobs"
      referencedColumns: ["id"]
    }
                  ]
                },"procrastinate_jobs": {
                  Row: {
                    "abort_requested": boolean,"args": NonNullable<Json>,"attempts": number,"id": number,"lock": string | null,"lock_mode": Database["public"]['Enums']["procrastinate_lock_mode"],"priority": number,"queue_name": string,"queueing_lock": string | null,"scheduled_at": string | null,"status": Database["public"]['Enums']["procrastinate_job_status"],"task_name": string,"worker_id": number | null
                  }
                  ComputedFields: never
                  Insert: {
                    "abort_requested"?: boolean,"args"?: NonNullable<Json>,"attempts"?: number,"id"?: number,"lock"?: string | null,"lock_mode"?: Database["public"]['Enums']["procrastinate_lock_mode"],"priority"?: number,"queue_name": string,"queueing_lock"?: string | null,"scheduled_at"?: string | null,"status"?: Database["public"]['Enums']["procrastinate_job_status"],"task_name": string,"worker_id"?: number | null
                  }
                  Update: {
                    "abort_requested"?: boolean,"args"?: NonNullable<Json>,"attempts"?: number,"id"?: number,"lock"?: string | null,"lock_mode"?: Database["public"]['Enums']["procrastinate_lock_mode"],"priority"?: number,"queue_name"?: string,"queueing_lock"?: string | null,"scheduled_at"?: string | null,"status"?: Database["public"]['Enums']["procrastinate_job_status"],"task_name"?: string,"worker_id"?: number | null
                  }
                  Relationships: [
                    {
      foreignKeyName: "procrastinate_jobs_worker_id_fkey"
      columns: ["worker_id"]
isOneToOne: false
      referencedRelation: "procrastinate_workers"
      referencedColumns: ["id"]
    }
                  ]
                },"procrastinate_periodic_defers": {
                  Row: {
                    "defer_timestamp": number | null,"id": number,"job_id": number | null,"periodic_id": string,"task_name": string
                  }
                  ComputedFields: never
                  Insert: {
                    "defer_timestamp"?: number | null,"id"?: number,"job_id"?: number | null,"periodic_id"?: string,"task_name": string
                  }
                  Update: {
                    "defer_timestamp"?: number | null,"id"?: number,"job_id"?: number | null,"periodic_id"?: string,"task_name"?: string
                  }
                  Relationships: [
                    {
      foreignKeyName: "procrastinate_periodic_defers_job_id_fkey"
      columns: ["job_id"]
isOneToOne: false
      referencedRelation: "procrastinate_jobs"
      referencedColumns: ["id"]
    }
                  ]
                },"procrastinate_workers": {
                  Row: {
                    "id": number,"last_heartbeat": string
                  }
                  ComputedFields: never
                  Insert: {
                    "id"?: never,"last_heartbeat"?: string
                  }
                  Update: {
                    "id"?: never,"last_heartbeat"?: string
                  }
                  Relationships: [
                    
                  ]
                }
          }
          Views: {
            [_ in never]: never
          }
          Functions: {
            "procrastinate_cancel_job_v1":
{ Args: { "abort": boolean,"delete_job": boolean,"job_id": number }; Returns: number
                           },
"procrastinate_defer_jobs_v2":
{ Args: { "jobs": (Database["public"]['CompositeTypes']["procrastinate_job_to_defer_v2"])[] }; Returns: (number)[]
                           },
"procrastinate_defer_periodic_job_v3":
{ Args: { "_args": Json,"_defer_timestamp": number,"_lock": string,"_lock_mode": Database["public"]['Enums']["procrastinate_lock_mode"],"_periodic_id": string,"_priority": number,"_queue_name": string,"_queueing_lock": string,"_task_name": string }; Returns: number
                           },
"procrastinate_fetch_job_v2":
{ Args: { "p_worker_id": number,"target_queue_names": (string)[] }; Returns: {
              "abort_requested": boolean,
"args": NonNullable<Json>,
"attempts": number,
"id": number,
"lock": string | null,
"lock_mode": Database["public"]['Enums']["procrastinate_lock_mode"],
"priority": number,
"queue_name": string,
"queueing_lock": string | null,
"scheduled_at": string | null,
"status": Database["public"]['Enums']["procrastinate_job_status"],
"task_name": string,
"worker_id": number | null
            }
                          SetofOptions: {
        from: "*"
        to: "procrastinate_jobs"
        isOneToOne: true
        isSetofReturn: false
      } },
"procrastinate_finish_job_v1":
{ Args: { "delete_job": boolean,"end_status": Database["public"]['Enums']["procrastinate_job_status"],"job_id": number }; Returns: undefined
                           },
"procrastinate_prune_stalled_workers_v1":
{ Args: { "seconds_since_heartbeat": number }; Returns: {
              "worker_id": number
            }[]
                           },
"procrastinate_register_worker_v1":
{ Args: Record<PropertyKey, never>; Returns: {
              "worker_id": number
            }[]
                           },
"procrastinate_retry_job_v1":
{ Args: { "job_id": number,"new_lock": string,"new_priority": number,"new_queue_name": string,"retry_at": string }; Returns: undefined
                           },
"procrastinate_retry_job_v2":
{ Args: { "job_id": number,"new_lock": string,"new_priority": number,"new_queue_name": string,"retry_at": string }; Returns: undefined
                           },
"procrastinate_unregister_worker_v1":
{ Args: { "worker_id": number }; Returns: undefined
                           },
"procrastinate_update_heartbeat_v1":
{ Args: { "worker_id": number }; Returns: undefined
                           },
"show_limit":
{ Args: Record<PropertyKey, never>; Returns: number
                           },
"show_trgm":
{ Args: { "": string }; Returns: (string)[]
                           }
          }
          Enums: {
            "procrastinate_job_event_type": "deferred"|"started"|"deferred_for_retry"|"failed"|"succeeded"|"cancelled"|"abort_requested"|"aborted"|"scheduled"|"retried","procrastinate_job_status": "todo"|"doing"|"succeeded"|"failed"|"cancelled"|"aborting"|"aborted","procrastinate_lock_mode": "ordered"|"mutex"
          }
          CompositeTypes: {
            "procrastinate_job_to_defer_v2": {
                        "queue_name": string | null,"task_name": string | null,"priority": number | null,"lock": string | null,"queueing_lock": string | null,"args": Json | null,"scheduled_at": string | null,"lock_mode": Database["public"]['Enums']["procrastinate_lock_mode"] | null
                      }
          }
        }
}

type DatabaseWithoutInternals = Omit<Database, '__InternalSupabase'>

type DefaultSchema = DatabaseWithoutInternals[Extract<keyof Database, "public">]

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
        },"public": {
          Enums: {
            "procrastinate_job_event_type": ["deferred", "started", "deferred_for_retry", "failed", "succeeded", "cancelled", "abort_requested", "aborted", "scheduled", "retried"],"procrastinate_job_status": ["todo", "doing", "succeeded", "failed", "cancelled", "aborting", "aborted"],"procrastinate_lock_mode": ["ordered", "mutex"]
          }
        }
} as const
