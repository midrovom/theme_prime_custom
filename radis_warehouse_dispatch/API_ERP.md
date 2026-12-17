# R1.24 · Numeración exclusiva de Odoo

Para nuevas guías aplique [el contrato de R1.24](R1_24_GUIAS_ODOO.md). Odoo obtiene `ultimo_secuencial` de `GET getlocalidades/{empresa}`, asigna y conserva los números por serie. Omite la reserva ERP y envía `guia_remision.numeracion` igual a `"odoo"` en lugar del campo `reserva`. El ejemplo de las secciones 5 a 7 corresponde al contrato histórico. Los servicios de detalle, series, confirmación y consulta conservan las demás comprobaciones.

# Contrato propuesto ERP ↔ RADIS Despachos R1.2

**No son servicios existentes verificados del ERP Transcash.** Son los servicios propuestos para el addon. La integración reutiliza `api.administrator` tal como lo hace `transcash_guias_api`: selección por `name`, `type`, `status='A'` y `company_id`, y llamada a `call_api` con `method` y `company_id`. Las URL, autenticación y transporte se configuran allí, no en Despachos. Los nombres son configurables y las rutas HTTP que aparecen abajo son sugerencias para el servidor ERP. Se conserva el contrato POST JSON de R1.0; no se reutiliza `getguiaslogistica` para operaciones de escritura.

| Servicio | Nombre por defecto en API Administrator |
|---|---|
| `ping` | `radis_dispatch_ping` |
| `facturas/pendientes` | `radis_dispatch_facturas_pendientes` |
| `facturas/detalle` | `radis_dispatch_facturas_detalle` |
| `series/validar` | `radis_dispatch_series_validar` |
| `localidades` (POST anterior, no obligatorio desde R1.23) | `radis_dispatch_localidades` |
| `guias/ultima` | `radis_dispatch_guias_ultima` |
| `guias/reservar` | `radis_dispatch_guias_reservar` |
| `despachos/confirmar` | `radis_dispatch_confirmar` |
| `despachos/estado` | `radis_dispatch_estado` |
| `guias/estado` | `radis_dispatch_guias_estado` |

**R1.23:** la consulta de localidades se realiza por el GET independiente `getlocalidades/{empresa}`. Consulte `R1_23_LOCALIDADES_GET.md` para el nuevo contrato. La reserva y confirmación definitivas conservan el contrato POST.

**Firma POST por verificar:** los fuentes entregados muestran `call_api('getguiaslogistica', method='get', company_id=...)`; no incluyen la implementación de `api.administrator` ni ejemplos POST. El administrador debe informar el parámetro exacto para el cuerpo JSON. Despachos pasa un diccionario con `empresa` incluido, comprueba la firma con `inspect.signature` antes de ejecutar y nunca prueba firmas alternativas después de una llamada. No se habilita la cola mientras no se marque Habilitar operación ERP. Se aceptan objetos JSON directos o envueltos en `{"success":true,"data":{...}}` (si `success` está presente, debe ser `true`). Una respuesta fallida, ambigua o no interpretable no confirma un registro.

No usar números JSON para códigos, claves, identificaciones ni secuenciales: conservar ceros como cadenas. Cantidades no negativas: enteros para unidad/caja/pallet; hasta tres decimales para m2/metro/kg. Los códigos de unidad son explícitos, sin inferencia por descripción. Un rechazo lógico definitivo se expresa dentro de un objeto de resultado válido con las garantías descritas abajo, no mediante timeout/error HTTP. Mantener la idempotencia incluso ante reintento o cambio de conexión. Antes de habilitar, comprobar que los nueve servicios POST vigentes (sin el listado anterior de localidades) apuntan a POST activos de la empresa, probar ping y probar operaciones reales en ambiente de pruebas.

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
  "cliente":{"nombre":"Cliente de prueba","identificacion":"0990000000001","codigo":"CLI001","destino_codigo":"GYE","direccion":"Dirección de entrega de prueba","ciudad":"Guayaquil"},
  "productos":[
    {"linea_id":"1","sku":"SKU001","descripcion":"Teléfono","cantidad_facturada":3,"cantidad_despachada":1,"cantidad_pendiente":2,"requiere_serie":true,"unidad":"unidad"},
    {"linea_id":"2","sku":"SKU002","descripcion":"Accesorio","cantidad_facturada":1,"cantidad_despachada":0,"cantidad_pendiente":1,"requiere_serie":false,"unidad":"unidad"}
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

Listado anterior (POST) sustituido por `GET getlocalidades/{empresa}` en R1.23. La localidad seleccionada no reserva secuencial. La consulta POST de esta sección corresponde al flujo anterior a R1.24.

`POST /guias/ultima` solicitud `{"empresa":"TRANSCASH","localidad":"L001"}` → objeto directo:

```json
{"empresa":"TRANSCASH","codigo":"L001","nombre":"Guayaquil","ruc":"0990000000001","razon_social":"Transcash (ejemplo)","establecimiento":"001","punto_emision":"005","ambiente":"1","direccion":"Dirección establecimiento","ultimo_secuencial":"000012580"}
```

Ambiente `1` pruebas, `2` producción. Si no hay guía previa, `000000000`. La consulta no reserva nada. El ERP centraliza el contador real por emisor/ambiente/establecimiento/punto de emisión (y tipo documento 06), incluso si varias localidades comparten serie. No utilizar `MAX()+1` sin bloqueo.

## 6. Reserva idempotente de guía para lotes históricos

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
  "productos":[{"linea_id":"1","sku":"SKU001","cantidad":1,"unidad":"unidad","series":["DEMO0001"]},{"linea_id":"2","sku":"SKU002","cantidad":1,"unidad":"unidad","series":[]}],
  "guia_remision":{
    "localidad":{"empresa":"TRANSCASH","codigo":"L001","nombre":"Guayaquil","ruc":"0990000000001","razon_social":"Transcash (ejemplo)","establecimiento":"001","punto_emision":"005","ambiente":"1","direccion":"Dirección establecimiento","ultimo_secuencial":"000012580"},
    "transportista":{"nombre":"Transportes de prueba","identificacion":"0990000000001"},
    "chofer":{"nombre":"Chofer de prueba","identificacion":"0900000000"},"vehiculo":{"placa":"GXX0001"},
    "direccion_origen":"Dirección origen","direccion_destino":"Dirección de entrega de prueba","fecha_emision":"2026-12-10","fecha_inicio":"2026-12-10","fecha_fin":"2026-12-11","motivo":"Venta de mercadería","ruta":"Guayaquil",
    "destino_codigo":"GYE",
    "destinatario":{"nombre":"Cliente de prueba","identificacion":"0990000000001","codigo":"CLI001"},
    "documento_sustento":{"tipo":"01","numero":"001-001-000025410","fecha":"2026-12-10","clave_acceso":"1012202601099000000000110010010000254101234567814"},
    "secuencial":"000012581","numero":"001-005-000012581","clave_acceso":"CLAVE_DE_49_DIGITOS_GENERADA_POR_ODOO","codigo_numerico":"12345678","tipo_emision":"1","reserva":"RES-12581"
  }
}
```

Respuesta confirmada:

```json
{"idempotencia":"11111111-1111-4111-8111-111111111111","estado":"confirmed","despacho_erp":"DS-00000025","guia_id_externo":"ID-GUIA-ERP-000125","clave_acceso":"MISMA_CLAVE_DE_49_DIGITOS_RECIBIDA","lineas_guia":[{"linea_id_factura":"1","linea_id_guia":"GUIA-L1"},{"linea_id_factura":"2","linea_id_guia":"GUIA-L2"}]}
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

Estados exactos: `pending`, `authorized`, `rejected`, `cancelled`. Fecha de autorización obligatoria solo para `authorized`. El servidor electrónico existente es responsable de XML, firma, envío y autorización; la clave generada por Odoo no debe modificarse. La descarga de guías desde Odoo es representación provisional hasta recibir autorización, con plantilla R1.2 pendiente de cotejo con formato real.

## 10. Publicación directa en Logística (R1.2)

Al elegir **Origen de nuevas guías logísticas → Despachos Odoo**, el contenido de la guía se toma exclusivamente del despacho y del lote congelado en Odoo. No se importa `getguiaslogistica` de esa compañía, ni se crean nuevos `tc.guide`, `tc.guide.line` o `tc.product` para estos despachos. El ERP conserva la responsabilidad de registrar inventario, numeración y autorización electrónica.

Campos de detalle obligatorios en este modo:
- `cliente.codigo`: código ERP estable (cadena); `cliente.identificacion`: cédula/RUC o identificación fiscal; `cliente.destino_codigo` (o `destino_codigo` en cabecera): código real de ruta ERP; `cliente.direccion`: dirección exacta de entrega, distinta del código; `cliente.ciudad`.
- `productos[].unidad`: `unidad`, `m2`, `metro`, `kg`, `caja`, `pallet`. Productos serializados únicamente `unidad`. `sku` debe corresponder a `product.product.default_code` de forma exacta y única en compañía/compartidos. No crear productos nuevos desde una factura.
- La confirmación y la consulta de estado deben devolver `guia_id_externo` real y `lineas_guia` como lista completa de correspondencias `linea_id_factura` → `linea_id_guia`. Si en el ERP ambos identificadores son iguales, enviar ambos con ese valor real. No asumir ni fabricar esa equivalencia. Se necesitan para roturas y notas de crédito. El contenido de la guía no se devuelve nuevamente; solo referencias de registro. No confundir `despacho_erp` con `guia_id_externo`.

Una confirmación correcta sin las referencias completas conserva el despacho confirmado, libera el bloqueo operativo de preparación y deja la publicación local en revisión; no reenvía la confirmación. El supervisor dispone de **Conciliar referencias ERP**, consulta exclusivamente `despachos/estado`, verifica UUID/clave/ID de despacho y recupera las referencias, sin generar otra guía. El reintento de publicación local no consulta ERP. Si un número o ID ya existe en el histórico, no se crea ni fusiona otro registro automáticamente.

La dirección permanece congelada en el despacho y en la guía, aunque el contacto cambie su dirección. El cliente se homologa con el algoritmo de identificación fiscal/ref de `transcash_guias_api`, enlazado a `res.partner`; nunca se crean cuentas ni contraseñas nuevas automáticamente. Los perfiles Portal se habilitan por los mecanismos existentes; para cuentas existentes elegibles se preparan solicitudes administrativas inactivas. El RUC de la compañía Odoo debe coincidir con la localidad de emisión. El destino se homologa por código con el catálogo `transcash.destino` existente.

El indicador de pendiente del listado puede ser referencial si la factura contiene distintas unidades. El detalle y los resúmenes de picking/manifiesto se presentan por unidad, sin mezclar m², kg y unidades. El peso, pallets y cajas se registran como magnitud conocida cuando coinciden con la unidad despachada; conversiones de embalaje, marca/proveedor del producto, precio de referencia y detalles comerciales adicionales requieren definir el origen real en el maestro de productos/devoluciones. No se infieren conversiones físicas ni precios. La fecha prevista inicial se toma de la fecha fin de traslado; Logística puede planificar la fecha de llegada según su proceso.

Para compañías que aún operan en modo histórico ERP se conserva R1.1. No cambiar de origen con operaciones abiertas ni guías de despachos anteriores sin publicación. Antes del corte complete una última importación de las guías históricas. No reactivar importación ERP tras operar en origen local sin una conciliación técnica. La API GET puede mantenerse configurada para otras compañías, pero el flujo local no la ejecuta.
