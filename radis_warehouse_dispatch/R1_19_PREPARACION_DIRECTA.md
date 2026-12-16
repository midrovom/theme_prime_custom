# RADIS Warehouse Dispatch — R1.19 (Odoo 18)

Versión del módulo: 18.0.1.19.0. Base R1.18 Desglose Claro.

## Flujo normal
1. Despachos → **Documentos pendientes**. Lista por defecto, con selección múltiple, antigüedad, bodega, líneas por enviar y situación de preparación. El kanban sigue disponible.
2. Para enviar varios documentos completos, marcar las filas y pulsar **Enviar seleccionados a preparar**. Elegir fecha (hoy por defecto, Ecuador) y prioridad (normal por defecto), y confirmar en el mismo diálogo.
3. Para un envío parcial, pulsar **Preparar cantidades** en el documento. En el mismo diálogo se muestran los productos, saldo por enviar, cantidades por pallet/caja/placa/suelta, total calculado y saldo restante. Se precarga la distribución completa de lo disponible; si hay más de un producto disponible, se marca explícitamente cuáles se enviarán, o Seleccionar todos. Si solo hay un producto disponible, queda seleccionado de inicio. No se necesitan órdenes en borrador ni otro botón para publicar.
4. El sistema crea/publica las tareas, con fecha y prioridad individual; usa el primer sector elegible del SKU y su responsable autorizado. Los preparadores ven sus tareas en Mis pendientes. La preparación futura puede adelantarse.
5. **Preparaciones en curso** es el menú de seguimiento y consolidación, generación de salidas y excepciones. Las operaciones avanzadas de dividir/reasignar una tarea publicada permanecen allí. Los operadores conservan el circuito de recogida, parcial, series y mapa.

## Reglas de cantidades
- Saldo para enviar = pendiente ERP actualizado menos cantidades ya comprometidas localmente (se descuenta del compromiso lo ya confirmado ERP, lo aplazado sin recoger y lo sin responsable reutilizable).
- Las tareas publicadas con responsable mantienen fecha/cantidad. Repetir una selección masiva no duplica tareas. Otras cantidades se registran como nuevas tareas con la nueva fecha.
- Si se finalizó una tarea con faltante, puede volver a programarse desde el documento. Primero se reutilizan las cantidades no recogidas aplazadas o sin responsable. Esto no hace crecer el plan; solo lo que aún no estaba asignado aumenta la cantidad planificada. Si no existe sector/responsable elegible para una tarea reutilizable se conserva su estado sin duplicarla.
- Las tareas anteriores **en borrador (sin publicar, sin movimientos físicos)** se sustituyen por las cantidades/fecha de la nueva selección. Se registra un evento de liberación; no se borran los registros de auditoría. Si un borrador tiene movimientos físicos, se exige revisión.
- La validación se realiza bajo el bloqueo existente de compañía/orden, usando saldo local sincronizado vigente, identidad, unidad, factores y series. No se llaman servicios POST del ERP al programar.
- Cada documento del lote se procesa transaccionalmente. Los documentos con incidencias no afectan los válidos. El diálogo muestra omitidos, incidencias y tareas que requieren responsables. Si un producto no tiene sector/responsable elegible, se conserva la excepción visible al jefe.
- Los productos nuevos o cambiados en un documento ya abierto se revisan antes de programar, sin adivinar homologaciones.
- La fecha de preparación es independiente de la fecha de salida; las validaciones de confirmación y guías permanecen intactas.

## Consolidación
En Configuración → Permisos por bodega se agregó **Zona de consolidación habitual**. El flujo utiliza la posición ya configurada en la orden existente o la posición habitual de la bodega; si está vacía se usa el texto genérico «Área de consolidación». Debe configurarse la ubicación real antes de operar si hay más de un área física. No se crean ubicaciones de inventario automáticamente.

## Actualización
Respaldar base y código, reemplazar la carpeta radis_warehouse_dispatch, reiniciar Odoo y actualizar el módulo existente (no desinstalar). Recargar el navegador. No se requiere SQL manual. Los permisos existentes no se amplían; los nuevos transitorios son exclusivos del supervisor.

## Validación
267 pruebas aisladas ejecutadas y comprobación estática de Python/XML, referencias, botones y ACL. No sustituye una instalación en Odoo 18. Validar en una copia de la base:
- Seleccionar varios documentos, elegir una fecha futura y confirmar. Verificar fechas y responsables en Mis pendientes.
- Repetir la selección: no debe duplicar tareas.
- Elegir dos productos en un documento de tres, editar embalajes, enviar. Después enviar el saldo en otra fecha.
- Finalizar parcialmente una recogida y reprogramar solo su saldo. Verificar cantidad total acumulada.
- Probar producto sin responsable y borrador anterior con tareas, además de documentos ya confirmados cuyo GET requiera refrescarse.
- Probar varios usuarios concurrentes y un lote grande en la base real.
- Revisar visualmente horizontal/vertical en tablet. La tabla nativa desplaza horizontalmente en pantallas muy pequeñas; no abre una segunda ficha por producto.
