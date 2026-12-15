# R1.13 — Recogida tablet y cantidades pendientes

Base: R1.12 (18.0.1.12.0). Nueva versión: 18.0.1.13.0.

- Mis pendientes y formulario de tarea: equivalencias de la cantidad asignada y del saldo pendiente (tarjeta: saldo). Se distingue cero de factor no configurado.
- Mapa: resumen de saldo con pallets, cajas, placas y cantidad suelta; contexto y mapa en dos columnas en tablet horizontal, una en móvil; acción de registro fija en la parte inferior del área de trabajo. Se respetan posiciones físicas y permisos existentes.
- Recogida: se precarga la descomposición del saldo de la tarea (no el total de la factura). Ajustar a lo físicamente recogido y confirmar; no se registra nada por abrir el formulario. El total y saldo posterior se recalculan; la validación de cantidades y factores en servidor se mantiene. Las series no reciben precarga de embalajes.
- Equivalencias: factores existentes; no se interpreta el texto del producto ni se convierte la unidad genérica ERP a m². Un factor de placa faltante debe configurarse explícitamente. Los conteos son sugerencias matemáticas, no existencias físicas ni una obligación de recoger embalajes de una presentación específica.

## Ejemplo de validación a partir de capturas
CFIESTBEG, documento 40328: asignado/pendiente 50, factor pallet 112, factor caja 2, factor placa 0. Debe mostrar 0 pallets, 25 cajas, placa sin factor, 0 suelto. Al abrir registro, 25 cajas precargadas. Cambiar a 20 cajas: total 40 y saldo 10. Intentar 26 cajas: total 52, error y rechazo al registrar. Tras guardar 20 cajas y reabrir, se proponen 5 cajas. No se altera la planificación ni el saldo de otra tarea.

## Pruebas
209 pruebas aisladas automatizadas (incluye 8 nuevas); comprobación estática Python/XML, JS y referencias. Simulación HTML/CSS del mapa en Chromium: 320x640, 390x844, 768x1024, 800x600, 1024x600, 1280x800; comprobación de ausencia de desbordamiento horizontal en el área de trabajo y visibilidad del botón. No es una prueba del tema real de Odoo ni del renderizador de formularios. Validar actualización, OWL, formulario y flujo con usuario preparador en el servidor.

## Actualización
Respaldar la base de datos y carpeta anterior; reemplazar radis_warehouse_dispatch, reiniciar servicio, actualizar módulo desde Aplicaciones y recargar recursos del navegador. No requiere modificar API Administrator, SQL Server, PHP ni Smart Warehouse. Sincronizar si los factores del ERP cambiaron. No desinstalar el módulo.
