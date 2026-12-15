# RADIS Despachos R1.7 · Odoo 18 Community

## Actualización
- Respaldar base y filestore. Reemplazar solamente `radis_warehouse_dispatch` y actualizar el módulo (no desinstalar).
- Reiniciar Odoo y recargar los assets del navegador. No requiere nuevo paquete, cambios manuales SQL ni cambios en Smart Warehouse, Logística o API Administrator.
- Las órdenes previas sin día programado continúan disponibles. Los despachos históricos no adquieren fechas ficticias de programación ni datos de transporte. Los datos antiguos de lote permanecen en el lote.
- API GET `getdocumentospendientes` y `company_registry` se mantienen sin cambios. La confirmación ERP continúa bloqueada si faltan los POST/adaptador. No se simula una guía.

## Flujo del supervisor
1. Despachos > Control despachos > Por planificar (o Documentos pendientes ERP).
2. Planificar. Opcional: Día programado de preparación y Día previsto de salida. Mantener la fecha objetivo anterior como referencia. Definir cantidades, prioridad, zona de consolidación. Publicar tareas.
3. En Planificación (lista), seleccionar varias órdenes > Acción > Programar seleccionadas. Agenda de preparación muestra los planes con día explícito. El supervisor puede reprogramar o limpiar la fecha en la orden.
4. En Mis tareas, el preparador ve por defecto hoy y atrasadas; quitar ese filtro o usar Días siguientes para consultar futuras. La recogida de tareas programadas no se habilita antes del día indicado (hora Ecuador). El mapa permite consultar y registrar inicio, cantidades, series y aplazamientos. La publicación anticipada no equivale a inicio de trabajo.
5. En orden, Avance por sector > Consolidar. Para no serializados, Consolidar todo (sin series) después de verificar físicamente cada cantidad. Los serializados conservan su escaneo individual. Generar salida con lo consolidado. El faltante queda en la orden, no en la guía.
6. Se abre el despacho Por confirmar. Usar Asignar transporte / confirmar (también en kanban). Completar transporte, chofer, vehículo, localidad ERP manual, origen, motivo, ruta y fechas. Guardar transporte / programar: solo guarda localmente; no pide POST. La fecha prevista del plan se propone en el asistente y puede ajustarse. Se puede consultar/modificar el transporte mientras la salida está por confirmar. En caso de salida parcial siguiente, la fecha prevista del plan se propone nuevamente; verificarla antes de guardar.
7. Agenda de salidas: fechas previstas o programadas de despachos. No se generan guías por el mero paso del tiempo. Confirmar y generar guía(s) el día programado, nunca antes. Si se venció la fecha, reprograme. La confirmación llama al motor existente y exige los servicios definitivos. Confirmación individual utiliza un lote técnico de una salida, pero retorna a la ficha individual. La confirmación masiva sigue disponible; para reutilizar datos, Cargar transporte guardado exige que coincidan los valores de todos los despachos. La aplicación no verifica disponibilidad real del vehículo ni evita cruces de agenda.
8. Guías confirmadas y Logística: se mantiene la integración previa. No autorizar salida física hasta confirmación ERP. Los datos de transporte antiguos de lotes siguen consultables desde su lote.

## Control despachos y métricas
- Primer menú para supervisores y administradores. Seleccionar bodega, rango de fechas, responsable o sector y pulsar Actualizar indicadores. Cada contador operativo abre los registros respectivos. Los pendientes son actuales y pueden coincidir entre etapas (una orden parcial puede estar preparando y consolidando a la vez); las fechas filtran confirmaciones y actividad, no ocultan el backlog.
- Tareas con recogida y movimientos aparecen desde el primer registro, aun sin completar. El avance medio es el promedio actual de porcentajes por tarea con recogidas en el período; no suma m2, cajas y unidades.
- Minutos observados: intervalos entre inicio explícito y recogida o entre dos recogidas. El primer registro sin inicio no inventa tiempo anterior. Los intervalos terminados por una recogida se atribuyen al período de esa recogida. El tiempo sin registro posterior no se imputa. Aplazar/reactivar, transferir o corregir cierra el intervalo; se requiere un nuevo inicio o recogida para medir el siguiente. No es un cronómetro exacto de trabajo humano ni descuenta pausas no registradas.
- Horas-tarea aplazadas por disponibilidad: tiempo entre evento de aplazamiento y reactivación/cierre, limitado al período y al momento actual. No se suma al tiempo observado. Una hora con dos tareas aplazadas son dos horas-tarea, no dos horas de jornada de un trabajador.
- Consolidación: tiempo desde la última recogida registrada hasta cada movimiento de consolidación del período. No representa tiempo activo del supervisor.
- Historial existente y pivotes se conservan. El pivote de productividad muestra por defecto tareas con recogida, incluidas parciales, y añade minutos observados. El centro de control calcula desde eventos existentes, por lo que no requiere datos de ejemplo ni confirmación ERP.
- Permisos: bodega explícitamente autorizada y compañía activa. Los filtros no conceden permisos adicionales.

## Pruebas recomendadas en base de ensayo
1. Actualizar desde R1.6.2, abrir centro de control y ambos calendarios; verificar vista en tablet.
2. Programar una orden para mañana, publicar, consultar mapa con usuario preparador; verificar bloqueo de recogida y reprogramación a hoy.
3. Iniciar, registrar una recogida parcial con seis decimales, aplazar saldo, actualizar dashboard y verificar movimiento y tarea con recogida.
4. Consolidar cantidades no serializadas mediante botón masivo; verificar que series requieren escaneo. Generar salida parcial y revisar cantidades.
5. Guardar transporte para mañana sin POST, cerrar y volver a abrir despacho: verificar persistencia. Intentar confirmar antes del día: debe bloquear. Reprogramar a hoy e intentar confirmar con POST desactivado: debe bloquear, sin emitir guía ni perder el transporte guardado previamente.
6. Confirmación individual/masiva: solo cuando se complete la integración POST en ambiente de pruebas, validar ERP, numeración, clave y publicación logística. No se ha ejecutado en un servidor Odoo real durante esta entrega.
