# R1.27 · Documentos pendientes

- La lista y las tarjetas muestran **Preparado en bodega**, con cantidades realmente recogidas separadas por unidad (m², cajas, unidades, etc.). No incorpora lo solamente asignado ni las cantidades de salidas confirmadas. No equivale a «listo para despachar».
- Al tocar **Seleccionar** en una tarjeta no se abre el documento. Marque varios, pulse **Enviar a preparar** y elija fecha y prioridad en el asistente habitual. Solo se programa saldo disponible; ERP y preparación se vuelven a comprobar al confirmar.
- La selección muestra el total marcado y puede limpiarse; si cambia de página o filtro dentro de la vista de tarjetas conserva sus selecciones hasta limpiar o cerrar el asistente.
- El cambio se limita a **Documentos pendientes**. Las vistas de **Preparaciones en curso** y **Mesa de despacho**, y la impresión de guías de R1.26, se mantienen.
- Actualización Odoo 18: reemplace el módulo y actualice `radis_warehouse_dispatch` de forma habitual. No necesita cambio de API ni SQL manual. En una base de pruebas, compruebe la vista de tarjetas y el asistente antes de actualizar producción.
