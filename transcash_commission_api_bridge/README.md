# Transcash Commissions - API Administrator Bridge

Versión **18.0.1.2.2**, para Odoo 18.

## Instalación / actualización

Este ZIP contiene solo `transcash_commission_api_bridge`. Sustituir esa carpeta en addons_path, conservar las otras tres carpetas instaladas y actualizar el módulo después de reiniciar Odoo. Hacer una copia de seguridad y probar primero en una base clonada. No desinstalar ni ejecutar SQL manual.

Dependencias explícitas: `transcash_commission` (revisado 18.0.2.0.0), `api_administrator` (debe estar instalado), `transcash_commission_goal_rules` (revisado 18.0.1.13.0); Python `requests`, ya exigido anteriormente. El módulo de reglas avanzadas 18.0.1.0.0 puede permanecer instalado sin modificaciones. Se declara la dependencia de metas porque se limpian las líneas del dashboard y se protege su reconstrucción. No hay dependencias Enterprise nuevas.

## API

Se mantiene `comisiones_transcash_retail`, GET, configuración activa de la compañía. Ejemplo de URL base y endpoint:

- URL: `http://conexion.callphoneecuador.com:9280/appSymfony/web/app_dev.php`
- Endpoint: `inventory_odoo/consulta_odoo/ventas_comisiones/2/`

Para agosto 2026 se añade `/'2026.08.01'/'2026.08.31'` sin alterar los headers ni las credenciales anteriores.

## Corrección 18.0.1.2.1: compañía de la sincronización

Se elimina el `company_id=self.env.company.id` introducido en la acción de período en 1.2.0. La creación del registro de sincronización vuelve a respetar el contexto y los valores predeterminados del ORM, como hacía 1.1.0. El nombre de API, filtros de búsqueda, URL, headers y credenciales son los mismos del ZIP original. No se elige automáticamente otra compañía ni se renombra ninguna API.

Si la sincronización ya falló con «My Company», abrir Comisiones > Operación > Sincronización, crear una nueva sincronización con las mismas fechas (o editar la fallida si no tiene ventas vinculadas), seleccionar la compañía real de la configuración API y verificar el campo Configuración API antes de pulsar Sincronizar ahora. La compañía debe estar habilitada en la sesión. El campo Compañía se muestra sin depender del grupo multiempresa; no es editable mientras se ejecuta o hay ventas vinculadas. Para futuras sincronizaciones desde el período, configurar el valor predeterminado adecuado de compañía en Odoo o activar la compañía correspondiente.

No se modifica la política de recarga, las exclusiones, el dashboard ni las protecciones de 1.2.0.

## Corrección 18.0.1.2.2: permisos de la analítica

El grupo Comisiones / Administrador tiene deliberadamente acceso de solo lectura a `commission.dashboard.line`, igual que el grupo de consulta. En 1.2.1, `_bridge_invalidate_settlements()` intentaba eliminar el dashboard obsoleto con los permisos del usuario, provocando `AccessError` al final de la recarga.

Se utiliza `sudo()` únicamente para la búsqueda y eliminación de líneas analíticas cuyo `settlement_id` pertenece a las liquidaciones afectadas. Es el mismo patrón que usa `_rebuild_dashboard_lines()` del módulo de metas. Antes se comprueba el permiso de escritura de las liquidaciones; siguen aplicándose la comprobación del grupo administrador, la protección de períodos aprobados/pagados y el savepoint atómico. Las ACL permanecen intactas: no se concede permiso de eliminación manual del dashboard, ni se eleva la creación/eliminación de ventas, resultados o períodos. No cambia ninguna configuración ni lógica de conexión de la API.

Se amplía la prueba de invalidación para ejecutarla con un usuario de Comisiones / Administrador sin privilegios de superusuario, comprobar que no puede eliminar analítica manualmente y verificar que se conservan las líneas de un período no afectado. La prueba de rollback permanece incluida. Validación local de sintaxis, XML, manifest, comparación de cambios y prueba aislada del método con dobles de prueba; no se ejecutó el runtime Odoo/PostgreSQL ni la API real en este entorno.

## Recarga completa

El botón del período, la sincronización manual y el cron existente pasan por `commission.sync.run_sync()`. Se obtiene una fotografía completa del rango inclusivo de fechas. Se valida la respuesta, luego se eliminan las ventas API de ese rango y fuente, y se insertan todas las filas de la nueva fotografía. Todo dentro de un savepoint que se revierte si cualquier paso falla. No se ejecutan commits parciales. Se mantienen las ocurrencias de líneas legítimamente idénticas, con sus claves estables. Se insertan lotes de 500 por ORM, respetando los hooks de vendedores, localidades y clientes, incluyendo maestros archivados (sin reactivarlos).

No se utiliza el backfill anterior: solo sirve para reconocer registros antiguos, no corrige documentos modificados o eliminados. Se incluyen en el reemplazo ventas antiguas sin clave cuya sincronización identifica la misma compañía. Las ventas de otro rango/compañía y las manuales sin datos de origen se conservan. Una venta histórica importada sin compañía identificable, o con compañía contradictoria, bloquea el reemplazo y muestra el ID; se debe revisar la procedencia antes de reintentar. No se adivina la compañía. En la versión base los períodos y las ventas no están segregados por compañía; la protección de períodos cerrados y el bloqueo concurrente son globales. No se introduce contabilidad multiempresa independiente.

Si una venta tenía exclusión manual, se mantiene si coincide su payload normalizado con la nueva respuesta. Si desaparece o cambia y queda sin coincidencia, se bloquea por seguridad. Solo tras revisar los documentos, se puede marcar en el registro de sincronización `Autorizar descartar exclusiones sin coincidencia`. Esta autorización no afecta las exclusiones por cliente o por vendedor de las metas. Otros cambios manuales sobre campos de ventas importadas se sustituyen por los valores de origen.

### Protecciones

- Se exige una lista de ventas explícita (no una respuesta sin `data`, `result` o `rows`). Se rechazan errores declarados, indicadores de paginación/truncamiento, y totales de filas explícitos incoherentes. Se valida fecha dentro del intervalo, estructura de 29 columnas para listas, campos críticos y valores numéricos finitos para objetos. No se acepta el formato posicional antiguo de 28 columnas, porque falta Cantidad.
- Si una respuesta válida está vacía pero existen ventas API previas, por defecto no se elimina nada. Revisar el endpoint y, si realmente no hay ventas, abrir la sincronización, marcar `Autorizar respuesta vacía` y ejecutar de nuevo. Las autorizaciones se consumen en cada intento procesado.
- Si la API responde HTTP 200 con un subconjunto sin indicadores de paginación ni total, no existe una forma fiable de distinguirlo de una eliminación legítima de documentos. El origen debe garantizar que el resultado es completo. Tampoco se deduplican filas idénticas dentro de una única respuesta: sin ID de línea no se puede distinguir duplicado de línea válida.
- Se bloquea un rango que se solape con cualquier período o liquidación aprobados/pagados. La acción del período también bloquea cancelados. La recarga, cálculo, aprobación y reconstrucción manual del dashboard comparten un bloqueo transaccional. No editar ventas por otros canales simultáneamente.
- Tras una recarga exitosa, los resultados y detalles derivados, y las líneas de dashboard de las liquidaciones afectadas se eliminan, y la liquidación y período calculado regresan a borrador. Se conserva la cabecera y toda la parametrización. Volver a calcular antes de aprobar, pagar o imprimir.
- El registro de sincronización informa recibidas, reemplazadas, creadas, errores y liquidaciones invalidadas. Una recarga exitosa no tiene filas omitidas; se verifica que el conteo final de la fuente dentro del rango sea igual al recibido. Los registros de sincronizaciones previas permanecen, pero sus ventas antiguas ya no existen.

## Prueba de aceptación

1. Elegir un período abierto; sincronizar y comprobar el conteo de la fuente.
2. Repetir la misma consulta; la cantidad no debe duplicarse. Si desaparece una fila de la API, debe desaparecer de Odoo.
3. Provocar en la base de pruebas una respuesta inválida o un fallo de inserción; las ventas previas deben permanecer.
4. Comprobar que no se afectan ventas de otros rangos y que una liquidación calculada queda en borrador.
5. Verificar que no se permite resincronizar un período aprobado o pagado.

Pruebas de regresión incluidas bajo `tests/test_snapshot.py` (TransactionCase, post_install). Para ejecutarlas en una base de pruebas con las dependencias instaladas, usar `odoo-bin -c CONFIG -d BASE_PRUEBAS -u transcash_commission_api_bridge --test-enable --test-tags /transcash_commission_api_bridge --stop-after-init`.

La comprobación local fue de Python, XML, selectores de vistas, referencias del manifest y lógica pura de validación/identidad. No se ejecutó Odoo/PostgreSQL ni se consultó la API real; las pruebas de integración deben ejecutarse en la base de pruebas antes de producción.
