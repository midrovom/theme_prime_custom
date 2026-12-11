# Contrato propuesto ERP ↔ RADIS Despachos R1.0

**No son rutas existentes verificadas del ERP Transcash.** Este es el contrato que implementa el addon; se puede publicar un adaptador sobre las tablas/procedimientos del ERP y mantener el núcleo actual. Todos los servicios usan `POST` JSON, URL base HTTPS configurada + sufijo, `Authorization: Bearer TOKEN`, HTTP 200 y objeto JSON. La capa cliente agrega `empresa` (código ERP de la empresa Odoo) a cada solicitud. No usar números JSON para códigos, claves, identificaciones ni secuenciales: conservar ceros como cadenas. Cantidades enteras no negativas. Un rechazo lógico definitivo del registro se expresa en JSON HTTP 200, no como timeout/error HTTP. Cualquier otro error de red, código HTTP, o respuesta no interpretable se trata como no confirmado.

## 1. Ping

`POST /ping`

Solicitud `{"empresa":"TRANSCASH"}` → `{"ok":true}`.

## 2. Facturas pendientes paginadas

`POST /facturas/pendientes`

```json
{"empresa":"TRANSCASH","bodega":"ABS","tipo_documento":"FA","buscar":"","desde":null,"hasta":null,"pagina":1,"limite":100}
```

```json
{"facturas":[{"empresa":"TRANSCASH","bodega":"ABS","tipo_documento":"FA","documento_id":"25410","numero_factura":"001-001-000025410","cliente":"Cliente de prueba","cantidad_pendiente":3}],"hay_mas":false}
```

Debe filtrar facturas válidas, vigentes, con cantidades pendientes de esa bodega, y aplicar fechas/cliente/número de factura. Documento ID estable dentro de empresa, bodega y tipo. Paginación estable; no más de 100 registros por página.

## 3. Detalle actualizado

`POST /facturas/detalle`

```json
{"empresa":"TRANSCASH","bodega":"ABS","tipo_documento":"FA","documento_id":"25410"}
```

```json
{
  "empresa":"TRANSCASH","bodega":"ABS","tipo_documento":"FA",
  "documento_id":"25410","numero_factura":"001-001-000025410","fecha":"2026-12-10",
  "clave_factura":"1012202601099000000000110010010000254101234567814",
  "cliente":{"nombre":"Cliente de prueba","identificacion":"0990000000001","direccion":"Dirección de entrega de prueba","ciudad":"Guayaquil"},
  "productos":[
    {"linea_id":"1","sku":"SKU001","descripcion":"Teléfono","cantidad_facturada":3,"cantidad_despachada":1,"cantidad_pendiente":2,"requiere_serie":true},
    {"linea_id":"2","sku":"SKU002","descripcion":"Accesorio","cantidad_facturada":1,"cantidad_despachada":0,"cantidad_pendiente":1,"requiere_serie":false}
  ]
}
```

Ejemplo ficticio; la clave de factura debe reemplazarse con la clave real del sustento (49 dígitos). La validación local comprueba formato, no autorización de factura. `linea_id` debe ser único y estable; un mismo SKU puede aparecer en más de una línea. `requiere_serie` es booleano, no `0`, `1` o `"S"`. `cantidad_pendiente <= cantidad_facturada - cantidad_despachada`; ERP incorpora devoluciones/anulaciones y otras restricciones conforme a su propia regla. Si documento no válido, no devolverlo como válido con saldo. Odoo solo utiliza líneas con pendiente inicial; cambios posteriores pueden requerir nueva preparación.

## 4. Series / IMEI

`POST /series/validar`

```json
{"empresa":"TRANSCASH","bodega":"ABS","tipo_documento":"FA","documento_id":"25410","linea_id":"1","sku":"SKU001","serie":"DEMO0001"}
```

```json
{"valida":true,"serie":"DEMO0001","sku":"SKU001","bodega":"ABS"}
```

Verificar pertenencia, estado físico y disponibilidad para despacho de esa factura/bodega. Si no válida, `valida:false`. Nunca registrar salida en este servicio. Usar canonicalización consistente de series en el ERP; el addon compara exactamente el texto recibido después de quitar espacios exteriores y evita duplicados locales por empresa/serie activa.

## 5. Localidades y último secuencial

`POST /localidades` → `{"localidades":[ ... ]}`. Cada objeto tiene la misma estructura que `/guias/ultima`.

`POST /guias/ultima` solicitud `{"empresa":"TRANSCASH","localidad":"L001"}` → objeto directo:

```json
{"empresa":"TRANSCASH","codigo":"L001","nombre":"Guayaquil","ruc":"0990000000001","razon_social":"Transcash (ejemplo)","establecimiento":"001","punto_emision":"005","ambiente":"1","direccion":"Dirección establecimiento","ultimo_secuencial":"000012580"}
```

Ambiente `1` pruebas, `2` producción. Si no hay guía previa, `000000000`. La consulta no reserva nada. El ERP centraliza el contador real por emisor/ambiente/establecimiento/punto de emisión (y tipo documento 06), incluso si varias localidades comparten serie. No utilizar `MAX()+1` sin bloqueo.

## 6. Reserva idempotente de guía (obligatoria)

`POST /guias/reservar`

```json
{"empresa":"TRANSCASH","localidad":"L001","idempotencia":"11111111-1111-4111-8111-111111111111","cantidad":1,"fecha_emision":"2026-12-10","establecimiento":"001","punto_emision":"005","ambiente":"1","ruc":"0990000000001"}
```

```json
{"idempotencia":"11111111-1111-4111-8111-111111111111","localidad":"L001","establecimiento":"001","punto_emision":"005","ambiente":"1","ruc":"0990000000001","secuencial":"000012581","reserva":"RES-12581"}
```

En una transacción ERP: validar que la configuración coincide con la consultada, bloquear contador, asignar siguiente, guardar relación `(empresa, UUID)` ↔ número y token de reserva, confirmar. Repetir idéntica solicitud con mismo UUID devuelve **exactamente la misma reserva y número**, incluso después de reinicio/timeout. Si los parámetros difieren, no asignar nuevo número. Proteger también otros programas (Visual FoxPro, etc.) con el mismo mecanismo de asignación. No reutilizar una reserva retirada. La fecha de emisión se congela al crear lote; validar vigencia antes de registrar. El addon genera un código numérico de ocho dígitos determinista a partir del UUID y la clave de 49 dígitos tipo 06 con módulo 11. No autoriza SRI.

## 7. Registro definitivo: despacho + guía en una sola transacción

`POST /despachos/confirmar` — ejemplo del payload (claves de ejemplo deben ser reemplazadas por las reales generadas):

```json
{
  "empresa":"TRANSCASH","bodega":"ABS","tipo_documento":"FA","documento_id":"25410",
  "idempotencia":"11111111-1111-4111-8111-111111111111","despacho":"DSP-0000001","usuario":"bodeguero","confirmado_por":"supervisor",
  "productos":[{"linea_id":"1","sku":"SKU001","cantidad":1,"series":["DEMO0001"]},{"linea_id":"2","sku":"SKU002","cantidad":1,"series":[]}],
  "guia_remision":{
    "localidad":{"empresa":"TRANSCASH","codigo":"L001","nombre":"Guayaquil","ruc":"0990000000001","razon_social":"Transcash (ejemplo)","establecimiento":"001","punto_emision":"005","ambiente":"1","direccion":"Dirección establecimiento","ultimo_secuencial":"000012580"},
    "transportista":{"nombre":"Transportes de prueba","identificacion":"0990000000001"},
    "chofer":{"nombre":"Chofer de prueba","identificacion":"0900000000"},"vehiculo":{"placa":"GXX0001"},
    "direccion_origen":"Dirección origen","direccion_destino":"Dirección de entrega de prueba","fecha_emision":"2026-12-10","fecha_inicio":"2026-12-10","fecha_fin":"2026-12-11","motivo":"Venta de mercadería","ruta":"Guayaquil",
    "destinatario":{"nombre":"Cliente de prueba","identificacion":"0990000000001"},
    "documento_sustento":{"tipo":"01","numero":"001-001-000025410","fecha":"2026-12-10","clave_acceso":"1012202601099000000000110010010000254101234567814"},
    "secuencial":"000012581","numero":"001-005-000012581","clave_acceso":"CLAVE_DE_49_DIGITOS_GENERADA_POR_ODOO","codigo_numerico":"12345678","tipo_emision":"1","reserva":"RES-12581"
  }
}
```

Respuesta confirmada:

```json
{"idempotencia":"11111111-1111-4111-8111-111111111111","estado":"confirmed","despacho_erp":"DS-00000025","clave_acceso":"MISMA_CLAVE_DE_49_DIGITOS_RECIBIDA"}
```

Rechazo definitivo solo si es seguro cerrar el despacho y liberar bloqueo:

```json
{"idempotencia":"11111111-1111-4111-8111-111111111111","estado":"rejected","definitivo":true,"sin_registro":true,"reserva_retirada":true,"mensaje":"Saldo insuficiente"}
```

**Garantías ERP obligatorias:**

1. Buscar UUID existente con bloqueo, devolver respuesta durable previa si payload es igual (comparar huella de los datos). Si es distinto, bloquear; jamás registrar otro despacho con el mismo UUID. Estado y consulta deben usar la misma autoridad transaccional.
2. Bloquear documento/líneas/saldos y series relevantes, validar pendientes en ese instante y existencias, documento y bodega, pertenencia de series, no duplicadas ni ya despachadas, cantidades positivas y exactamente una serie por unidad serializada. Validar reserva, empresa/localidad, fecha, numeración, clave, destinatario y factura sustento. El mismo control aplica a VFP y cualquier otro canal.
3. Insertar cabecera/detalle del despacho, registrar series, descontar pendientes según reglas ERP, registrar guía y dejar trabajo electrónico para el servidor existente. Confirmar todo de manera atómica. Si cualquier paso falla, no dejar registro parcial ni descontar inventario. Guardar respuesta idempotente junto con la transacción. Solo devolver `confirmed` después del commit.
4. Si se rechaza definitivamente y no hubo registro, marcar reserva retirada de forma irrevocable, guardar resultado durable; entonces devolver los tres indicadores booleanos de rechazo. Si hay dudas, retornar `pending` o error, nunca `rejected` definitivo. No aceptar posteriormente una solicitud ya rechazada de manera definitiva.
5. `guias/reservar` y `despachos/confirmar` deben conservar idempotencia durante toda la vida del registro. El ERP debe permitir recuperación ante timeout aunque Odoo repita la llamada con el mismo UUID y payload.

## 8. Consulta de resultado de despacho

`POST /despachos/estado` solicitud `{"empresa":"TRANSCASH","idempotencia":"11111111-1111-4111-8111-111111111111"}`.

Devuelve exactamente la respuesta `confirmed` o `rejected` anterior, o `{"idempotencia":"...","estado":"pending"}` si en proceso, o `{"idempotencia":"...","estado":"not_found"}` si no hay registro definitivo y es seguro reenviar el mismo UUID. El addon jamás usa otro UUID para reintentar una operación incierta.

## 9. Estado electrónico

`POST /guias/estado` solicitud `{"empresa":"TRANSCASH","clave_acceso":"CLAVE_REAL"}`.

```json
{"clave_acceso":"CLAVE_REAL","estado":"authorized","fecha_autorizacion":"2026-12-10T16:30:00-05:00"}
```

Estados exactos: `pending`, `authorized`, `rejected`, `cancelled`. Fecha de autorización obligatoria solo para `authorized`. El servidor electrónico existente es responsable de XML, firma, envío y autorización; la clave generada por Odoo no debe modificarse. La descarga de guías desde Odoo es representación provisional hasta recibir autorización, con plantilla R1.0 pendiente de cotejo con formato real.
