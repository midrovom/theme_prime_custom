# R1.9.1 — Corrección de acciones de cola Kanban

Versión 18.0.1.9.1, basada en R1.9. En Odoo 18 los botones de tipo object envían los IDs seleccionados, incluso una lista vacía. Los métodos @api.model no consumen esos IDs como recordset en call_kw; por ello los cinco accesos de Mis pendientes fallaban con TypeError.

Se añade el argumento opcional record_ids=None a action_my_pending, action_my_late, action_my_today, action_my_future y action_my_deferred. No se usan esos IDs: la consulta permanece restringida a usuario y compañía actuales y conserva sus filtros originales. Las llamadas sin argumentos desde el menú y el mapa visual conservan su comportamiento.

Se revisaron las firmas de las acciones object de todas las vistas del módulo y las llamadas de navegación de recogida visual. Se añadieron cuatro pruebas aisladas, incluida auditoría estática de firmas. Resultado: 172 pruebas OK; check_package.py OK (51 Python y 17 XML). No se probó en una instancia Odoo real.

Actualizar únicamente radis_warehouse_dispatch, reiniciar Odoo y actualizar el módulo. No desinstalar, no ejecutar SQL manual ni cambiar la API.
