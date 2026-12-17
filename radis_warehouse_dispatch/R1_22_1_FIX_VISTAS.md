# R1.22.1 — Corrección de selección de vistas y prioridad visual

Versión Odoo 18: 18.0.1.22.1. Base R1.22 (Mesa de despacho). No modifica modelos de negocio, cantidades, estados, planificaciones, permisos ni contrato ERP.

## Causa
Las nuevas vistas primaria de lista, kanban y búsqueda de la Mesa de despacho y sus productos tenían la misma prioridad predeterminada que las vistas de las órdenes y tareas de preparación. Odoo podía escoger una vista de la Mesa cuando una acción normal no indicaba una vista concreta, incluidos filtros/acciones dinámicas. En Preparaciones en curso aparecían cantidades de la Mesa en vez del avance, situación y prioridad visual de preparación. El widget badge angosto de la Mesa además partía «Urgente» o «Normal» en varias líneas.

## Solución
- Las seis vistas especializadas de la Mesa tienen prioridad secundaria 90. Las acciones de la Mesa conservan sus bindings propios.
- 15 acciones operativas, con 50 bindings explícitos (lista, kanban, formulario, agenda, pivote y gráfico según el caso), seleccionan sus vistas correctas. Los buscadores explícitos se mantienen asociados a su modelo. Las acciones dinámicas siguen seleccionando las vistas normales por defecto, gracias a las prioridades.
- Se recupera la tarjeta original de Preparaciones en curso: prioridad más alta, fecha(s), situación (Atrasada, Hoy, Futura, Aplazada, sin saldo activo cuando corresponda), siguiente paso, avance y tareas. Los filtros y las acciones de planificación/recogida no se sustituyen por los de la Mesa.
- La Mesa y su detalle de productos conservan sus cantidades, acciones y filtros propios; ahora también presentan prioridad, fecha y situación usando el mismo estilo de preparación. CSS de prioridad con texto en una sola línea y colores por nivel. Sin cambio de CSS global fuera de los bloques de programación.
- La vista normal de productividad tiene preferencia frente al pivote de tiempos de consolidación, reservado a su acción específica.
- Las acciones de Documentos pendientes, Despachos, agendas, historial y lotes se vinculan a sus vistas canónicas correspondientes. No se modifica la configuración de Transportistas, Choferes ni Vehículos compartida con otros módulos.

## Actualización y verificación
1. Respaldar base y módulo. Sustituir la carpeta técnica radis_warehouse_dispatch y actualizar el módulo desde Aplicaciones o mediante el procedimiento habitual de Odoo. No desinstalar.
2. Reiniciar servicio si corresponde y refrescar sesión / navegador (Ctrl+F5 en computadora). En tablet volver a abrir la sesión de la app para cargar nuevos assets.
3. Abrir Preparaciones en curso: comprobar tarjetas originales, prioridad urgente/alta/normal y situación real de fecha; cambiar a lista y verificar columnas.
4. Abrir Mis pendientes de preparación y recorrer Todos, Atrasadas, Hoy, Futuras y Aplazadas. Comprobar mapa y registro de cantidades.
5. Abrir Monitor por sector, agendas de preparación y tareas, productividad y tiempos de consolidación. Cambiar entre vistas.
6. Abrir Mesa de despacho: comprobar métricas por documento, acciones de consolidación/salida y prioridad/fecha/situación con colores. Abrir Productos. Comprobar que los campos de preparación no se corten en tablet.
7. Revisar Documentos pendientes, Salidas por confirmar y guías confirmadas: deben conservar vista y acciones propias.

Validación local: 327 pruebas Python (incluyendo comprobaciones de bindings, vistas predeterminadas y filtros, y contrato visual), 7 pruebas JS, estructura de archivos XML/Python y referencias. No hay un servidor Odoo disponible para validar la instalación o el render completo; realizar los pasos anteriores en una base de prueba. 
