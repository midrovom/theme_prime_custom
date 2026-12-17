> Desde R1.25, las validaciones individuales permiten procesar el resto del lote. Consulte [Generación por documento](R1_25_GENERACION_POR_DOCUMENTO.md) para actualizar y reintentar salidas.

# R1.24 · Guías numeradas en Odoo 18

**Odoo asigna el número definitivo de cada guía.** RADIS informa el último número usado en la serie. La copia local queda pendiente de registro en el ERP y de autorización electrónica.

## Preparar RADIS

Conserve el servicio actual `GET getlocalidades/{empresa}` y el mismo formato de respuesta. Agregue `ultimo_secuencial` a cada localidad cuya serie haya quedado reservada para esta base de Odoo. Use el último número utilizado, aunque corresponda a una guía anulada. Si es una serie nueva, indique explícitamente `"000000000"`.

```json
{
  "success": true,
  "carga_completa": true,
  "total_registros": 1,
  "data": [
    {
      "codigo": "CBA",
      "nombre": "001-001 Transcash Av. Machala",
      "direccion": "Av. Machala y Clemente Ballen",
      "establecimiento": "001",
      "punto_emision": "001",
      "ambiente": "2",
      "ultimo_secuencial": "000012580",
      "activo": true
    }
  ]
}
```

El ejemplo usa el ambiente de producción que informó CBA. Para pruebas utilice otra serie y el ambiente de pruebas. El catálogo siempre debe ser completo. Si existen más localidades, inclúyalas y ajuste `total_registros`. Una localidad omitida en una carga completa se archiva.

- Envíe preferiblemente nueve dígitos en texto. También se admite un entero, texto de 1 a 9 dígitos o el número completo de la misma serie, como `001-001-000012580`.
- Se reconocen los nombres alternativos `ultimo_numero_guia`, `ultima_guia` y `ultimo_secuencial_guia`. Basta con enviar un campo.
- El RUC de 13 dígitos y la razón social provienen de la compañía de Odoo. El identificador de empresa para el GET sigue siendo `company_registry`.
- La serie se identifica por RUC, ambiente, establecimiento y punto de emisión. Si varios códigos representan la misma serie, deben informar el mismo último número.
- El GET es de lectura. Consultar la localidad no consume números ni actualiza un contador en RADIS. El número queda guardado en Odoo.

## Actualizar y utilizar

1. Respalde la base y el módulo actual. Sustituya la carpeta `radis_warehouse_dispatch` completa, reinicie Odoo y actualice el módulo desde Aplicaciones o con `-u radis_warehouse_dispatch`. La versión del manifiesto es `18.0.1.24.0`. El módulo crea los campos, el contador y el control de unicidad durante la actualización.
2. En la compañía activa, verifique el RUC y el identificador ERP. En **Despachos → Configuración → Conexión ERP** ejecute **Sincronizar localidades** y compruebe el último secuencial en **Ver localidades**. Los POST pueden permanecer deshabilitados.
3. En **Salidas por confirmar**, abra **Programar / generar guía**. Para varias salidas, selecciónelas en la lista y elija **Acción → Generar lote de guías**. Use una salida por documento y bodega dentro del lote, hasta 100 del mismo galpón.
4. Seleccione el transporte, el chofer, el vehículo y la localidad. Verifique origen, fecha y motivo. El número estimado puede cambiar si otro supervisor genera una guía mientras el formulario está abierto.
5. Para otro día use **Guardar programación**. El día de salida use **Generar guía en Odoo**. El asistente valida lo preparado y vuelve a consultar RADIS justo antes de tomar la numeración. **Consultar última guía** es opcional.
6. El número se ve en la salida, en su tarjeta y en el lote. El filtro **Guías por enviar** agrupa las guías locales. Puede descargar **PDF de guía local** o **PDF de guías locales**. La copia señala que falta el registro y la autorización.
7. Para corregir una guía local antes del envío, el supervisor puede ir a **Auditoría → Descartar guía local**. Se cancela la salida y, si procede de una orden por sectores, las cantidades se restituyen a la consolidación. El número queda en el historial. Durante el envío o si el resultado es incierto se bloquea el descarte.

## Cómo se decide el siguiente número

Odoo toma el mayor entre el último valor del GET y el máximo ya asignado a la serie en la base, incluidas guías descartadas y reservas históricas identificables. Suma uno por cada salida en orden de identificador de salida. La asignación del rango y todas las guías del lote pertenecen a una sola transacción.

| Último de RADIS | Último de Odoo | Salidas | Guías asignadas |
| --- | --- | --- | --- |
| 000012580 | Ninguno | 2 | 001-001-000012581 y 001-001-000012582 |
| 000012580 | 000012582 | 1 | 001-001-000012583 |
| 000012590 | 000012583 | 1 | 001-001-000012591 |

Si falla el GET, faltan datos, se agotó la serie o la localidad está inactiva, se detiene la generación. Si el lote falla antes de guardarse, la transacción revierte todos sus cambios. Al repetir la generación de una salida ya numerada se abre la existente. El sistema conserva los saldos y las series de producto comprometidos en la salida por confirmar.

**Una sola base debe emitir cada serie.** Desactive la emisión de esa serie en RADIS y en copias de la base. Resuelva los lotes antiguos pendientes de reserva antes del corte. Si se restaura una copia de seguridad, reconcilie el último número realmente utilizado antes de emitir de nuevo. El mecanismo protege solicitudes simultáneas dentro de la misma base de Odoo.

## Enviar a RADIS cuando el servicio esté listo

La generación local utiliza el saldo de documentos de la última sincronización. El registro final valida el detalle y las series en vivo. La publicación en Logística sigue condicionada a la confirmación del ERP y a la configuración de origen. Una guía numerada por sí sola no acredita el registro del despacho ni la autorización electrónica.

El envío es manual desde **Enviar a RADIS** o **Enviar pendientes a RADIS** y requiere la configuración POST. Habilitar la conexión no envía automáticamente las guías locales. Antes de usar esta opción, adapte el contrato de confirmación en RADIS y pruébelo fuera de producción.

- Para nuevas guías Odoo omite `guias/ultima` y `guias/reservar`. Las operaciones históricas en curso mantienen su flujo anterior.
- En `despachos/confirmar`, `guia_remision.numeracion` vale `"odoo"`. La solicitud incluye `secuencial`, `numero`, `clave_acceso`, fecha original y el detalle del despacho. Se omite `reserva`. El usuario generador consta en `generado_por` y el que solicita el envío en `confirmado_por`.
- RADIS debe registrar el mismo número y la misma clave, validar que no estén asignados a otra operación y tratar los reintentos del mismo identificador de forma idempotente. Si actualiza su propio máximo, debe conservar el mayor aunque reciba las guías fuera de orden. No genere un segundo consecutivo.
- La respuesta confirmada debe incluir `idempotencia`, `estado` igual a `confirmed`, `despacho_erp` y la misma `clave_acceso`. Si incluye `numero_guia`, `numero` o `secuencial`, deben coincidir con la guía original. Mantenga las referencias externas y de líneas del contrato de Logística cuando correspondan.
- Un resultado incierto se concilia mediante `despachos/estado`. Para una guía sin reserva de ERP, el rechazo definitivo exige `definitivo=true` y `sin_registro=true`. Para las reservas antiguas se mantiene además `reserva_retirada=true`.

## Comprobación antes de producción

Pruebe una serie separada con dos sesiones en Odoo 18. Genere dos salidas al mismo tiempo, repita el clic, verifique los PDF y compruebe el saldo reservado. Pruebe una respuesta sin secuencial y una localidad inactiva. Compruebe que un descarte no recicle el número. Luego ensaye la confirmación POST con una guía de prueba y el mismo identificador repetido.

Las pruebas del paquete usan datos simulados y SQLite para el contador. La verificación de instalación, concurrencia PostgreSQL, PDF y conexión con el servicio real corresponde al entorno de prueba de Odoo.
