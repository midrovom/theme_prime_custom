# R1.6.1 — apertura de asistentes desde Recogida visual

Se corrige `Cannot read properties of undefined (reading 'map')` al abrir el asistente desde el mapa. `orm.call` no normaliza las acciones devueltas como sí hace el controlador `call_button`. El servicio de acciones de Odoo 18 consume `action.views.map()` para una acción de ventana. El helper `open_wizard` ahora incluye `views: [[False, 'form']]` de forma explícita, conserva `view_mode`, `res_id` y `target: new` y proporciona el título del asistente.

No cambia el registro de cantidades, series, permisos, ubicación elegida, API ni el mapa. La corrección cubre los demás asistentes que reutilizan el helper. No requiere migración manual de base de datos.

Prueba en Odoo: actualizar el módulo, abrir Mis tareas → Recogida visual, seleccionar ubicación y registrar cantidad; verificar el cierre del diálogo, actualización del saldo y evento de picking. En una tarea serializada, verificar que se pueda registrar más de una serie consecutivamente y cerrar el diálogo. Verificar también el rechazo de ubicaciones no válidas y cantidades superiores al saldo. Las pruebas aisladas no sustituyen esta prueba en Odoo.
