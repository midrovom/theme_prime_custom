# R1.9.2 — Ajuste de filtros Kanban

- Base: R1.9.1, conserva las correcciones RPC de los cinco botones.
- `views/mobile.xml`: clase `radis_task_queue` únicamente en la vista Kanban de tareas y `radis_queue_filter` en sus cinco accesos rápidos.
- `static/src/scss/mobile.scss`: el panel de control de esta vista distribuye botones y búsqueda en filas distintas; la barra de botones permite salto de línea; altura táctil mínima de 44 px. Por debajo de 992 px la navegación también se separa. Se conserva el desplegable nativo de acciones de Odoo cuando activa su modo móvil.
- Sin cambios en Python operativo, permisos, dominios, API, modelos o migraciones.
- Pruebas: 174 pruebas aisladas, comprobación estática del paquete, comprobación del diseño en Chromium sobre una reproducción del DOM del panel Odoo 18 (320, 390, 768, 834, 1024, 1372, 1440 px). No es una prueba de instalación real ni del tema personalizado.

Actualizar el módulo reemplazando `radis_warehouse_dispatch`, reiniciar Odoo, actualizar desde Aplicaciones y recargar el navegador. No desinstalar ni modificar SQL. Verificar en Mis pendientes: los cinco accesos rápidos, búsqueda, paginación, cambio a lista y acceso desde móvil; comprobar una pantalla de otro módulo para confirmar que no se modifica.
