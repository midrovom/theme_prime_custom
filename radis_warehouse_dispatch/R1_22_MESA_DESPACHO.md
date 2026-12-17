# R1.22 — Mesa de despacho

Versión 18.0.1.22.0, base R1.21. Sin cambios en el contrato de RADIS ERP.

## Operación del coordinador
Menú Despachos → Mesa de despacho (en tablet, Más → Despachos).
- Documentos activos, prioridad y fecha de preparación real; filtros Por atender, Por consolidar, Listo para salida, Salidas por confirmar.
- Computadora: lista con selección múltiple, botones Consolidar recogido y Crear salidas.
- Tablet: tarjetas con acciones directas, y vista de lista para selección múltiple. No hace falta abrir el formulario de cada orden.
- Consolidar recogido abre una sola revisión de las cantidades por documento, producto y sector. Desmarcar lo no recibido y confirmar verificación física. Para verificar una parte de una tarea o escanear series, Ver productos abre el registro existente sin navegar a la orden.
- Crear salidas muestra únicamente saldo consolidado no liberado. Seleccionar las tareas incluidas. Se genera una salida por cada documento seleccionado, no por cada tarea y no por cada producto. Ajustar salida en Ver productos conserva la selección parcial existente, incluida la regla de series completas.
- Salidas por confirmar mantiene transporte, guías y confirmación ERP como paso posterior explícito.

## Saldos
Las cuatro etapas son mutuamente excluyentes. Por consolidar = recogido - consolidado; listo = consolidado - liberado; en salidas sin confirmar = liberado - confirmado; por recoger documento = saldo ERP sincronizado - (recogido - confirmado). Las cantidades por recoger incluyen productos no programados cuando la copia ERP vigente permite identificarlos. Los saldos ERP se muestran por unidad y nunca se combinan m² con unidades; la descomposición de embalajes está en cada producto, sin combinar restos de distintos SKU. Si no existe un saldo ERP verificable, la mesa indica revisión/sincronización y conserva el saldo de tareas programadas. Una salida en revisión debe resolverse antes de volver a operar.
Ejemplo: documento de 100 m², 70 m² recogidos, 40 m² consolidados, 25 m² liberados, 10 m² confirmados; después de sincronizar, ERP 90 m² = 30 por consolidar + 15 disponibles + 15 en salida + 30 por recoger. Al consolidar los 30 y crear salida por 45, quedan 60 m² en salidas no confirmadas, 30 m² por recoger y ERP sigue en 90. Solo la confirmación y sincronización hacen bajar el saldo real ERP.

## Seguridad
Misma autorización de supervisor, empresa y bodega, mismos bloqueos transaccionales y validadores de R1.21; cantidades de revisión exactas sin incluir nuevas recogidas concurrentes. La selección no permite duplicar una tarea. Si cambian los saldos o el estado, se rechaza el documento afectado. Los demás documentos válidos se procesan y el resumen identifica explícitamente los no procesados. No se modifica ni anula una tarea por consolidar o liberar parcial. No hay confirmación ERP automática, ni cambio automático del transporte. 

## Actualización y pruebas de aceptación
Respaldar base de datos y módulo, sustituir carpeta del módulo con el mismo nombre técnico y actualizar en Odoo 18 (no desinstalar). Reiniciar y refrescar navegador. Probar como supervisor de bodega, no como operador:
1. Dos documentos con una o varias tareas recogidas y un saldo adicional sin recoger.
2. Seleccionar ambos desde lista, desmarcar una fila y consolidar lo físicamente recibido.
3. Verificar que las filas no seleccionadas continúen por consolidar y las cantidades se actualicen.
4. Crear salidas para ambos, comprobar una salida lista por documento y que no exista confirmación ERP.
5. Registrar recogida adicional y repetir parcial, comprobar saldo y ausencia de duplicados.
6. Probar un producto serializado: no se consolida en lote; escanear desde Ver productos.
7. Abrir dos sesiones y aplicar una selección obsoleta: no debe duplicar cantidades.
8. Confirmar una salida y sincronizar ERP; revisar saldo real y trabajo pendiente.
9. Comprobar permisos, tablet, filtros, y navegación de vuelta a la mesa.
Pruebas automatizadas fuera de Odoo: check_package, 321 pruebas Python y 7 pruebas JS. Se requiere prueba en una base Odoo 18 con las dependencias reales, incluidos los casos de aceptación.
