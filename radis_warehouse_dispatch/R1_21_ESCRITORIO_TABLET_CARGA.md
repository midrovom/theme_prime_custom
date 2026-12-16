# R1.21 — Escritorio/tablet y visión de carga pendiente

Versión 18.0.1.21.0. Base R1.20.

## Interfaz
- Computadora con pantalla amplia y mouse: menú superior normal de Odoo, sin barra inferior ni espacio reservado.
- Teléfono, tablet o ventana angosta: barra inferior Organizar/Ubicaciones, Despachos, Más. Se detecta tamaño, tipo de puntero y dispositivo (incluido iPad con apariencia de escritorio). Un portátil táctil con mouse y pantalla amplia conserva el escritorio.
- Cambio de ancho/orientación actualiza la barra sin volver a abrir la acción ni perder filtros. Se mantienen los permisos y la navegación de las demás aplicaciones.
- No se cambia el PWA instalable de Transcash: es una presentación responsiva del backend.

## Preparaciones en curso
Prioridad más alta y fecha(s) programadas basadas en las tareas efectivas pendientes no aplazadas. Incluye tareas sin responsable. Si solo queda saldo aplazado, muestra su programación y situación; si todo está recogido, muestra las fechas históricas de las tareas sin calificar como atrasado lo ya preparado. Borrador sin tareas: programación general de la orden. La fecha general editable sigue diferenciada de la programación individual. Si hay varias fechas, se muestra un rango; si una tarea no tiene fecha, se informa. Listado y tarjetas se ordenan por prioridad efectiva y primera fecha. No cambia las fechas ni cantidades de ninguna tarea.

## Documentos pendientes
Peso y pallets se calculan sobre el saldo en la última carga ERP, incluyendo lo programado que aún no ha sido confirmado en ERP. No es el peso original de toda la factura: el GET elimina líneas completamente despachadas. Compatible con la copia ya sincronizada. Son indicadores referenciales de carga, no validaciones del despacho ni peso bruto de transporte.

**Peso pendiente en kg**, por línea:
1. Si el ERP proporciona `peso_pendiente_kg` (kg pendientes de esa línea, no total global del pedido), usarlo.
2. Si la unidad base ERP es kg, usar cantidad pendiente.
3. Si existe `peso_unitario_kg` o `peso_kg_por_unidad_erp` (kg por unidad base de esa línea), multiplicar por cantidad pendiente.
4. Si el producto enlazado por SKU exacto tiene peso positivo en Odoo y coincide su UoM con la unidad base ERP homologada, multiplicar por saldo y convertir de la unidad de peso configurada en Odoo a kg (kg/lb). No se usa el peso de una caja para inferir el de m². 
5. Si no se conoce el peso: «Sin dato». Si hay líneas con peso y otras sin él: subtotal conocido «… kg · parcial». En detalle se muestra cuántas líneas faltan. No se supone la semántica de campos ambiguos como `peso` o `peso_kg`; se puede adaptar el mapeo al JSON real de RADIS si se confirma su significado.

**Pallets completos**:
- Unidad ERP pallet: parte entera de la cantidad pendiente.
- Otros productos no serializados con `factor_pallet` positivo: parte entera de pendiente/factor, por línea; se suman únicamente pallets completos. No se redondea hacia arriba ni se mezclan restos de distintos productos. Cajas/placas/restos permanecen visibles en el detalle. No es número de pallets físicos realmente cargados ni una medida de posiciones de transporte.
- Sin factor conocido: «Sin factor» o subtotal «… · parcial» si solo algunas líneas tienen equivalencias.

Ejemplo: 179,28 m² con factor 57,6 m² por pallet y peso unitario 20 kg/m²: 3 pallets completos y 3.585,6 kg pendientes (más cajas/placas sobrantes según sus factores). Un producto sin factor/peso no contribuye falsamente como cero al total.

## Validación y actualización
316 pruebas unitarias/aisladas superadas, incluyendo suite Node de 7 pruebas de navegación. Validación estática de Python, XML, ACL, referencias y botones. No se cambia SCSS anterior ni se elevan permisos. No se ha instalado en el servidor Odoo 18 del usuario ni comprobado en su tablet; tampoco se ha recibido una muestra del JSON de peso actual de RADIS. Verificar datos del maestro o campos del ERP y el tamaño visual tras actualizar.

Respaldar base y carpeta anterior, sustituir completamente `radis_warehouse_dispatch`, reiniciar Odoo, actualizar módulo existente y recargar navegador. No desinstalar ni ejecutar SQL manual. Revisar menú en pantalla amplia/tablet, preparación dividida con dos fechas, documentos con peso completo/parcial y factores conocidos y desconocidos.
