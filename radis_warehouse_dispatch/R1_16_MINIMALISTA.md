# R1.16 — Cantidades simples para tablets

Actualización a partir de R1.15 (Odoo 18 CE). Mismo módulo técnico `radis_warehouse_dispatch`, versión 18.0.1.16.0.

## Operación
- En documentos pendientes: total del documento y pendiente, con su distribución física.
- En planificación: pendiente ERP de última sincronización, total a preparar, saldo aún por asignar o por despachar. Los productos se editan mediante el asistente de cantidad. Se conservan fecha, prioridad, sector y responsable al distribuir.
- En recogida: total de tarea, pendiente y casilleros de pallets/cajas/placas según las equivalencias disponibles. La ubicación seleccionada desde el mapa no se vuelve a solicitar. Se mantiene escaneo para productos serializados.
- En selección de salida: ajuste de cantidades mediante los mismos casilleros; se muestran disponible, envío y saldo. Para series la salida conserva la indivisibilidad por tarea.
- Se esconden factores de conversión, ceros de embalaje en el desglose y opciones técnicas. Los campos de embalajes se presentan como números enteros. Los m² (o unidad base) sueltos aparecen cuando falta un factor por placa, no hay embalajes o existe un residuo. No se inventan equivalencias ni se redondea hacia arriba. Ejemplo: 17.6 m² = 9 cajas + 1.4 m² sueltos si la caja equivale a 1.8 m² y no hay factor de placa.
- Se precarga el saldo sugerido para planificación, recogida, reasignación y consolidación. Debe ajustarse a lo realmente asignado/recogido. Las correcciones comienzan vacías. Las opciones técnicas y trazabilidad se conservan en las vistas de supervisor.
- La conversión y validación son del servidor: embalajes enteros, máximo seis decimales en unidad base, factores vigentes, saldo libre de tareas, saldo asignado de recogida y cantidad consolidada disponible. Los límites se verifican tras tomar el bloqueo de la orden. El ERP sigue siendo la autoridad en la confirmación final.
- Los desgloses son equivalencias matemáticas, no inventario físico por tipo de embalaje. Datos faltantes no se muestran como si fueran cero de existencias.

## Instalación
Respaldar base de datos y carpeta del módulo, reemplazar solo `radis_warehouse_dispatch`, reiniciar Odoo y actualizar el módulo. No desinstalar. No ejecutar SQL manual. Recargar navegador/tablet y volver a abrir cualquier asistente que estuviera abierto antes de actualizar.

## Pruebas de aceptación con Odoo y tema instalados
1. Documento con 17.6 m² (factor caja 1.8, sin placa): revisar 9 cajas + 1.4 m² sueltos. Agregar tarea de 6 cajas: queda 6.8 m² (3 cajas + 1.4 m² sueltos).
2. Intentar 10 cajas contra el mismo saldo; debe rechazar. Probar dos tablets con el mismo saldo; el segundo registro debe validar nuevamente.
3. Producto con los tres factores, introducir 3 pallets, 4 cajas y 2 placas. Comparar el total y saldo sin decimales sobrantes. Probar un residuo de 0.000001 m².
4. Recoger parcialmente, finalizar con faltante, consolidar y crear una salida por parte de lo consolidado. Verificar que el faltante sigue en la orden y no se duplica.
5. Probar SKU sin factor, SKU serializado, planificación futura, cambio de responsable y roles de operador/supervisor.
6. Revisar el diseño vertical y horizontal en tablet con el tema instalado, incluidos formularios embebidos de salida y edición de cantidades.

Pruebas aisladas y validaciones estáticas incluidas; no sustituyen prueba de instalación, compilación de vistas y comportamiento real de Odoo 18 con el tema de producción.
