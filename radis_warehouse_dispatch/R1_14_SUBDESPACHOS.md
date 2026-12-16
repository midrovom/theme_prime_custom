# R1.14 — Recogida con faltantes y subdespachos

Versión Odoo: 18.0.1.14.0. Base: R1.13. Actualizar únicamente `radis_warehouse_dispatch` (no desinstalar). Hacer respaldo antes de actualizar. Reiniciar Odoo, actualizar el módulo, recargar recursos web y sincronizar el GET de pendientes. No ejecutar SQL manual.

## Preparador

1. Mis pendientes → Mapa de recogida → Registrar cantidad realmente recogida. La propuesta de embalajes y la precisión de seis decimales se conservan.
2. Si no puede completar el saldo, tocar **Finalizar con faltante** y confirmar. También se puede finalizar con cero recogido.
3. La tarea original queda finalizada por lo realmente recogido; el faltante crea una tarea aplazada vinculada dentro de la misma línea y orden. Conserva las series, cantidades ya recogidas, consolidaciones, responsables, fechas e historial. No se vuelve a asignar automáticamente el faltante ni se descuenta del ERP.
4. Siguiente tarea. Solo el jefe de bodega puede reactivar o redistribuir el saldo (para dividir una tarea aplazada, primero reactivarla). No volver a recoger mercadería ya registrada.

## Jefe de bodega

- Planificar pedidos → orden → Tareas y recogida: verificar cantidades y consolidar lo disponible. Los saldos faltantes aparecen también en Control despachos → saldos aplazados.
- Crear salida / dividir despacho: elegir cantidades consolidadas para esta salida. Cada subdespacho tiene identidad, cantidades, transporte, fecha y futura guía independientes. Se permiten varias salidas locales por confirmar simultáneamente para el mismo documento y bodega; pueden programarse en diferentes días.
- Saldo y subdespachos: por SKU y unidad, distingue planificado, confirmado en ERP en este plan, reservado en salidas sin confirmar, saldo plan por confirmar, por recoger, pendiente por faltante y saldo del documento según la última carga del ERP. No sumar unidades heterogéneas. Las confirmaciones no se descuentan dos veces del saldo de la nueva carga.
- Subdespachos: historial de salidas, abrir cada una, guardar transporte y confirmar cuando estén disponibles los POST. Puede restituirse una salida local sin integración iniciada, o cancelada de manera definitiva, sin afectar las otras. Los saldos vuelven a consolidación. Productos serializados mantienen el requisito de escoger la tarea completa para liberar series.
- Solo una salida por documento/bodega puede estar en trámite ERP; se admite un lote con distintos documentos. No crear ni confirmar una segunda salida ERP mientras exista resultado incierto/rechazo pendiente de resolución. La validación final en vivo y la transacción atómica de registro en ERP son obligatorias.
- Cerrar la orden como completada solo cuando todas las cantidades del plan estén confirmadas, no haya salidas pendientes y la sincronización posterior a las confirmaciones no reporte saldo del documento. Archivar un plan es una operación diferente y no cierra la factura en el ERP.

## Ejemplo de verificación

Planificar 100 unidades. Registrar 60, finalizar con faltante: tarea original 60; nueva tarea aplazada 40. Consolidar 60, crear subdespacho A. Reactivar 40, recoger/consolidar 30, finalizar con faltante: nueva tarea aplazada 10. Crear B con 30. Reactivar 10 y crear C con 10. Antes de confirmar: reservadas 100, confirmadas 0; no existe saldo libre para una cuarta salida. Tras confirmar A y sincronizar, confirmadas 60 y reservadas 40. Confirmar B y C sucesivamente. Tras la última sincronización sin pendientes se puede cerrar la orden.

## Alcance técnico y pruebas

- Actualización automática del índice de exclusividad de salidas: permite varios registros `ready` de picking por sectores y conserva la exclusión de múltiples trámites ERP simultáneos para un documento y bodega. Bloqueo transaccional existente por compañía para asignaciones, preparación y nuevas salidas; la entrada a la cola ERP usa el mismo bloqueo.
- Las reservas se calculan desde las asignaciones de salida no restituidas. Se consideran todas las salidas locales listas, no solo la última. La marca de la carga GET se toma al comienzo de la consulta para exigir una carga posterior a la confirmación.
- 219 pruebas aisladas/estáticas ejecutadas; incluyen simulación de métodos reales con objetos falsos y prueba de la condición de índice en SQLite. Comprobaciones de sintaxis Python, XML, referencias y JavaScript. No se ha ejecutado el módulo en una instancia real de Odoo 18 ni probado concurrencia real PostgreSQL o la confirmación ERP. Probar en base de ensayo antes de producción. Los POST de registro definitivo continúan pendientes de integrar; el ERP debe validar saldo y registrar salida/guía en una transacción atómica. No autorizar salida física basándose únicamente en reservas locales.
