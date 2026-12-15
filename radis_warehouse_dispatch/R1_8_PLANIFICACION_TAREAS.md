# R1.8 — Planificación por tarea y cola de preparación

Actualiza únicamente `radis_warehouse_dispatch` desde R1.7.1. Mantiene el nombre Control despachos, la sincronización GET, seis decimales, responsables por sector, mapa, transporte individual y masivo, y confirmación ERP final. No requiere nuevas dependencias ni cambios en Smart Warehouse.

## Supervisor

1. Documentos pendientes ERP → abrir/planificar documento. En Planificación indique cuánto desea programar, por ejemplo 300.
2. En la línea del SKU pulse **Agregar tarea / dividir**. Indique 100, fecha, prioridad y, si desea, sector y responsable elegibles. Pulse Guardar y agregar otra; repita con 120 y 80. Si no distribuye toda la cantidad del borrador, al publicar se asignará automáticamente la diferencia.
3. En **Avance por sector** consulte las tareas antes o después de publicar. **Dividir / programar** permite reprogramar todo el saldo sin recoger, crear una nueva tarea con parte de ese saldo (incluso en otro sector elegible) o liberar saldo para planificación posterior. En una orden activa puede volver a agregar tareas a una línea si queda saldo libre ERP. No se modifica lo recogido ni las series.
4. Publicar tareas. El calendario **Agenda de tareas por responsable** muestra fechas individuales. Para cambiar varias, selecciónelas en lista → Acción → Programar tareas seleccionadas. La fecha general de la orden solo afecta las tareas que no tienen fecha individual.
5. Verifique físicamente, consolide y use **Elegir tareas para esta salida** si hay preparaciones adelantadas que deben viajar en otro envío. La selección incluye el saldo consolidado completo de cada tarea elegida. O bien genere salida con todo lo consolidado. Una salida activa por documento/bodega; resuelva la anterior antes de generar otra.
6. Asigne transporte y fecha de salida. El registro final sigue requiriendo el ERP. Adelantar la recogida no cambia la fecha prevista de salida ni autoriza despachar antes.

## Preparador

Entre a **Mis pendientes de preparación**. La lista y kanban muestran las tareas propias activas con saldo, excepto las aplazadas (filtro separado). Orden: urgente, alta, normal; dentro de cada prioridad, fecha individual ascendente, luego ID. Las tareas futuras se pueden iniciar sin cambiar la fecha prevista. La fecha sigue registrada para comparación con la recogida real. Abra el mapa para preparar, registrar cantidad o serie, reportar faltante o aplazar. Al terminar o aplazar, **Siguiente tarea** abre la primera tarea elegible de su cola; **Mis pendientes** regresa a la lista. El botón omite tareas con sector/permisos no vigentes o salida ERP sin resolver, que siguen visibles para revisión. Las prioridades son una recomendación de orden, no un bloqueo.

## Controles y límites

- Una orden activa por documento/bodega; la nueva asignación no supera el saldo de la última carga GET menos asignaciones locales que aún no se han confirmado. Las salidas locales por confirmar siguen reservadas. Tras confirmar, sincronice antes de nuevas recogidas/planificación de ese documento.
- El supervisor redistribuye solo el saldo no recogido y no aplazado; reactive primero el aplazado. Las tareas manuales en borrador se validan al publicar. Las reasignaciones automáticas conservan fecha y prioridad individuales.
- Las cantidades conservan 6 decimales; los serializados siguen siendo enteros y se verifica la unicidad. No hay stock por ubicación ni reserva real de inventario en el ERP hasta la validación final.
- Las tareas pueden prepararse antes de la fecha, pero el proceso de confirmación de una salida futura permanece bloqueado hasta su fecha o reprogramación por el supervisor.
- El nuevo asistente permite ampliar líneas existentes de la orden, no incorporar automáticamente SKU nuevos que aparezcan después de crearla. La selección de salida es por saldo consolidado completo de tarea, no por fracciones arbitrarias de series ya consolidadas.
- No se implementa asignación automática por capacidad horaria ni detección de cruces de chofer/vehículo. Los tiempos medidos siguen siendo observados por eventos; no equivalen a un cronómetro continuo.
- Las pruebas aisladas/estáticas no sustituyen actualización de módulos ni pruebas con Odoo 18, PostgreSQL, datos reales y OWL. Probar en copia antes de producción.
