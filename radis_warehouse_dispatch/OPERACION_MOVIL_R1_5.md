# RADIS Despachos R1.5 — pendientes y operación móvil

Versión: 18.0.1.5.0. Actualización directa desde R1.4.2. Solo addon `radis_warehouse_dispatch`.

## Diagnóstico de la pantalla vacía

La R1.4.2 guardaba únicamente facturas de bodegas cuyo `bodega` del JSON coincidía exactamente con `radis.warehouse.control.code` de la empresa. Las bodegas no vinculadas se omitían y el aviso solo estaba en el log. Además, el menú abría un asistente que exigía seleccionar una bodega incluida en `dispatch_user_ids`. El administrador tampoco adquiría acceso operativo por el solo hecho de tener el grupo de administrador de despachos.

R1.5 cambia el menú a la tabla persistente `radis.dispatch.pending.document` con vistas Kanban / Lista / Formulario. No exige seleccionar una bodega. Muestra todas las bodegas autorizadas de la compañía activa; el filtro es opcional. El supervisor puede sincronizar toda la compañía desde la barra de herramientas, sin bodega y sin selección de documentos. La confirmación de despachos permanece sujeta a validación ERP.

## Instalación y comprobación

1. Respaldar base y código. Sustituir la carpeta completa del addon. Reiniciar Odoo y actualizar **RADIS Warehouse - Despachos** (`radis_warehouse_dispatch`). No desinstalar el addon.
2. Entrar a Despachos → Documentos pendientes ERP. Pulsar **Sincronizar ERP**. El GET sigue siendo `getdocumentospendientes`, con `company_registry` en la URL; no se valida `empresa` de respuesta.
3. Si no hay tarjetas, ir a Despachos → Configuración despachos → Conexión ERP. Abrir la configuración de la compañía y revisar Documentos recibidos, vinculados, sin bodega de control y Bodegas recibidas / resultado. Los contadores se llenan después de una nueva sincronización exitosa.
4. En Permisos por bodega, confirmar que existe una bodega de control con el código exacto devuelto por ERP. No es el ID de Odoo, el nombre del galpón ni el nombre de la bodega. Si falta, un administrador puede crearla en esa misma pantalla, asociarla a un galpón de la empresa y asignar usuarios. Si ABS y CDT comparten galpón, deben seguir siendo controles distintos. No se modifica la identidad de controles existentes.
5. Agregar al usuario supervisor y a cada preparador en Usuarios autorizados para despachos. Si ya existen todos los controles y solo faltaba el permiso, recargar la pantalla; si se creó un control, repetir la sincronización para importar sus documentos.
6. Conservar los responsables por sector y asignaciones de SKU de Ubicaciones.

Los documentos de códigos sin control se cuentan en el diagnóstico, pero no se guardan en la lista operativa ni se habilitan para despacho hasta crear el control y volver a sincronizar. No se crean automáticamente galpones, bodegas ni permisos. Los contadores de recibidos/vinculados son por documento+bodega, no filas del ERP. Los errores de carga no borran la última copia válida.

## Interfaz móvil

- Kanban por defecto: pendientes, planificación, mis tareas, monitor, en preparación, por confirmar, guías confirmadas, historial de despachos, lotes e historial de preparación.
- Se mantiene Lista y Formulario donde ya existían, así como pivote y gráficos de productividad.
- Tarjetas con número de documento, cliente, bodega, estado y métricas relevantes. Pendientes muestran cantidad de líneas y líneas sin producto Odoo; no suman cantidades heterogéneas como si fueran unidades equivalentes.
- En Mis tareas: SKU, producto, sector, responsable, cantidad asignada/preparada/pendiente y acciones Preparar/escanear, Reportar faltante y Ver tarea y ubicaciones. Los botones de operación se muestran al responsable actual de una tarea activa con saldo; el servidor mantiene todas sus comprobaciones.
- Tarjetas no arrastrables entre estados, para que no se omitan las validaciones de negocio. Monitor sin agrupación inicial, agrupación por sector disponible desde filtros.
- Detalle de pendientes con tarjetas de productos en dispositivos pequeños mediante vistas list/kanban del one2many. Los formularios operativos mantienen edición y acciones originales, con estilos táctiles scoped al addon. La selección masiva sigue disponible en Lista.

## Validación

Ejecutar `python tests/check_package.py` y `python -m unittest discover -s tests -p 'test_*.py'` desde el addon. Se agregan pruebas de contrato de conteos y de la configuración XML; no requieren Odoo. Pruebas de instalación, renderizado en teléfono/tablet, llamada real del API y permisos de usuarios reales deben realizarse en la instancia del cliente. No se cambian SQL Server, PHP, API Administrator ni los otros addons. No se habilitan servicios POST pendientes.
