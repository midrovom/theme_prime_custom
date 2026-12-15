# R1.5.2 — Preparación local antes de integrar POST

## Configuración de prueba

- Conservar el GET `getdocumentospendientes` activo en API Administrator, con el código de empresa de `company_registry` en la URL.
- En Despachos / Configuración / Conexión ERP, mantener la configuración de compañía activa y **Habilitar confirmación definitiva ERP (POST)** desactivado. No se exige argumento POST ni registros POST para el flujo local.
- Sincronizar pendientes. Los códigos de bodega, permisos, SKU, unidades de medida, indicador de serie y responsables por sector conservan las validaciones existentes.

## Flujo disponible sin POST

1. Abrir Documentos pendientes ERP en kanban, abrir el documento y planificar cantidades.
2. Indicar zona de consolidación, publicar tareas y revisar asignaciones por sector.
3. Desde Mis tareas, iniciar, registrar cantidades o escanear series, reportar faltantes y reasignar pendientes.
4. Consolidar cantidades/series preparadas y generar salida local (estado Por confirmar).
5. Abrir el asistente de generación masiva y seleccionar los maestros existentes de transporte, chofer y vehículo. Introducir el código real de localidad manualmente si aún no está integrada la consulta de localidades. No se inventan localidades ni números de guía. Consultar localidades/última guía son acciones opcionales que requieren su servicio ERP si se pulsan.
6. Generar lote y confirmar: con los POST desactivados, el asistente informa que falta la integración. El despacho queda Por confirmar, sin reservar secuenciales ni registrar la salida en ERP. No es una autorización de salida física.

## Validación y límites

La preparación se contrasta con el último snapshot GET almacenado, no con el saldo en tiempo real. Los límites locales de cantidad, ubicación, responsable, duplicados y reservas de series se mantienen. Las series escaneadas NO se consideran validadas por ERP hasta el procesamiento final. Después de una salida confirmada es necesario sincronizar una carga posterior a esa confirmación antes de preparar más del mismo documento. Los datos fiscales y de destino para publicación logística se exigen en la etapa final. Se conserva la homologación de SKU y las reglas existentes de unidades/precisión e indicador de serie; no se adivinan valores ausentes.

Al generar el lote se exige integración POST habilitada, registros únicos activos y firma compatible de call_api para detalle, última guía, reserva, confirmación y consulta de estado; validación de series si hay productos serializados. El procesamiento vuelve a consultar detalle y verifica todas las series antes de reservar numeración. Si falla, no se considera confirmado; se mantiene el flujo existente de revisión/reintento e idempotencia. La emisión electrónica y el registro real no se simulan. El código fuente de API Administrator aportado previamente no implementa call_api; el transporte POST definitivo continúa pendiente de integración cuando se definan esos servicios.

## Actualización y verificación

Actualizar sobre R1.5.1 sin desinstalar. No hay cambios manuales SQL ni en otros módulos. Se añadió solo un campo transitorio para capturar el código de localidad. Comprobar en una compañía de prueba el recorrido anterior con los POST desactivados, incluidas series, faltantes y la negativa final sin pérdida de preparación. No despachar mercadería físicamente hasta confirmación real.

Pruebas locales: 106 pruebas unittest (95 anteriores y 11 nuevas), validación estática de Python/XML/ACL/referencias. No se ejecutaron pruebas de instalación en Odoo ni contra el ERP real.
