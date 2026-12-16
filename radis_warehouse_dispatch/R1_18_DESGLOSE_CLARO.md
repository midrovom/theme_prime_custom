# RADIS Warehouse Dispatch — R1.18 (Odoo 18)

Base: R1.17 Asignación Automática. Versión de módulo: 18.0.1.18.0.

## UX operativa
- Todas las cantidades por producto/tarea del flujo normal se presentan con un total destacado en su unidad ERP y debajo «Equivale a: …». En contextos de texto se utiliza el signo =.
- Ejemplo (factores 80, 3.6 y 1 m²): **100 m²**; Equivale a: 1 pallet + 5 cajas + 2 placas.
- Ejemplo de la captura (57.6 ERP/pallet, 1.8 ERP/caja, sin factor por placa): **17.6 unidades**; Equivale a: 9 cajas + 1.4 unidades sueltas.
- Se aplica a detalle del documento pendiente, planificación, asignación, tareas, mapa, recogida, consolidación, preparación parcial, subdespachos, saldo por asignar/recoger/confirmar, salidas e historial de movimientos. No se agregan acciones ni casilleros.
- El total de la captura de cantidades muestra exactamente la combinación ingresada, aunque sea equivalente a otro conjunto de embalajes. El resto de cantidades muestra una descomposición matemática (no inventario por tipo de embalaje).
- Los subtotales de documentos con diferentes SKU se mantienen por unidad y el desglose queda en cada línea del producto. Nunca se mezclan embalajes de diferentes productos.
- No se inventan factores ni se deduce m² del texto de la descripción. Las placas requieren equivalencia ERP o factor de placa válido en configuración. Si no hay equivalencias o el producto es serializado, se muestra la cantidad base.
- Se conservan las equivalencias recuperables de la orden, con una copia para presentación histórica si el documento deja de figurar en pendientes del ERP. Si el registro histórico ya no existe y no tiene equivalencias guardadas, queda la cantidad base. Los factores usados para validar nuevas operaciones siguen procediendo de la consulta vigente.

## Actualización
Respaldar base y código anterior. Sustituir la carpeta radis_warehouse_dispatch, reiniciar Odoo, actualizar el módulo y recargar la interfaz (Ctrl+F5). No desinstalar. No modificar la integración API ni los permisos. Se añade un campo JSON de equivalencias históricas; la migración rellena los datos únicamente cuando sigue disponible la línea ERP exacta.

## Pruebas
253 pruebas unitarias/aisladas; comprobación estática de Python, XML, referencias, botones y ACL; comprobación sintáctica del widget JavaScript. 
Validar en una base de pruebas de Odoo 18 antes del despliegue productivo:
1. Abrir una factura con distintas unidades/productos. Comparar las sumas de los factores.
2. Agregar una tarea: verificar sector, responsable, cantidades por defecto y cálculo al editar.
3. Preparar menos que el total de la tarea; comprobar total/preparado/pendiente tanto en el mapa como en Mis pendientes. Intentar superar el pendiente.
4. Generar dos subdespachos parciales; revisar pendiente y confirmado por producto.
5. Confirmar el último subdespacho y sincronizar pendientes; ver el historial.
6. Revisar tablet en ambas orientaciones y escritorio; comprobar que el widget no pierde líneas.
