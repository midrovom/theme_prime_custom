# R1.25 · Generación de guías por documento

## Uso diario

En **Salidas por confirmar**, seleccione las salidas y elija **Generar lote de guías**. Revise el transporte y la localidad y pulse **Generar guía en Odoo**.

Al terminar, si hay novedades verá **Resultado de la generación**. El resumen muestra cuántas salidas seleccionó, cuántas guías se generaron, cuáles siguen sin guía y cuáles ya tenían una. Cada novedad identifica el número del documento, el cliente, la bodega y la salida, con su motivo. Si todas se generaron, se abre directamente la salida o el lote.

- **Ver guías generadas** abre las guías nuevas para revisión e impresión.
- **Reintentar pendientes** vuelve al formulario con los datos del transporte y únicamente las salidas que aún puedan procesarse. Revise los datos y confirme la generación.
- Si cerró el resumen, vaya a **Salidas por confirmar** y aplique **Guías sin generar**. Cada salida conserva el último motivo y el registro de auditoría. Puede volver a seleccionar el conjunto inicial. Las guías existentes conservan su número.

## Cuando falta saldo

La última sincronización no encontró líneas pendientes para ese documento ERP y esa bodega. Puede tratarse de una salida despachada, de una carga pendiente de actualizar o de una diferencia en la referencia del documento. Revise el documento en RADIS y sincronice **Documentos pendientes**. Si sigue sin saldo, revise la salida antes de intentar generar otra guía. El reintento no modifica los saldos de RADIS ni fuerza el despacho.

## Controles

- Una validación de saldo, cantidades, productos, destino, series de producto o preparación afecta únicamente a la salida correspondiente. La salida queda sin numerar y se revisa al final. Si ninguna es válida, no se crea un lote vacío.
- Se admite una salida por documento y bodega en cada lote. Si se eligen varias, se toma la primera válida por identificador de salida y se indican las restantes para procesarlas aparte.
- La localidad se consulta una sola vez si hay candidatos. La numeración, el transporte y el guardado de cada guía se protegen juntos. Una salida omitida no consume secuencial. Las guías previamente guardadas o descartadas conservan sus números.
- Los permisos, la compañía, el galpón, el transporte, la fecha y la serie de emisión son comunes al lote. Un fallo de esos controles o un error técnico inesperado detiene la operación completa. Se mantienen las reglas de envío al ERP y autorización electrónica de R1.24.

## Actualización y prueba

Respalde su base y el módulo actual. Sustituya la carpeta completa `radis_warehouse_dispatch`, reinicie Odoo 18 y actualice el módulo desde Aplicaciones o con `-u radis_warehouse_dispatch`. Verifique la versión `18.0.1.25.0`. Esta actualización no cambia el contrato del GET de localidades ni requiere SQL manual.

En una base de pruebas con serie exclusiva, seleccione tres salidas de documentos distintos. Retire la segunda de la carga de pendientes de prueba y sincronice. Compruebe que se generen la primera y la tercera con números consecutivos, que el resumen identifique la segunda y que el PDF solo incluya las guías generadas. Restablezca el saldo de prueba, sincronice y vuelva a seleccionar las tres. Compruebe que solo se cree la guía faltante.

Las pruebas automáticas del paquete usan datos simulados y SQLite para probar la numeración. La instalación, los permisos reales y la interfaz deben comprobarse en Odoo 18 con PostgreSQL.
