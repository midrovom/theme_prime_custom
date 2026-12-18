# R1.28 · Recorrido para planificar y despachar

| Rol | Antes | Ahora |
| --- | --- | --- |
| Jefe de bodega | Para un documento en tarjeta, marcarlo y subir al botón de lote, o entrar al detalle y escoger líneas. | **Programar saldo disponible** abre el asistente de fecha y prioridad de ese documento. **Elegir cantidades por producto** conserva el control de un parcial. Para varios, se mantiene la selección de tarjetas o filas. |
| Despachador | En tablet, buscar Mesa de despacho en **Más**. La mesa también abría órdenes que solo estaban en recogida. | **Despachar** abre directamente la mesa. El filtro inicial **Por atender** muestra material por verificar, por incluir en una salida o ya incluido en una salida pendiente. Puede quitarse. |
| Despachador | Crear las salidas, abrir su listado, seleccionarlas otra vez y entrar por el menú de acciones. | Al crear salidas de un solo galpón físico y con la misma programación, **Asignar transporte / generar guías** abre el asistente con las salidas efectivamente creadas, sin volver a marcarlas. Desde **Ver salidas** aún se puede trabajar por separado. Si ya tenían una fecha prevista común, el asistente la conserva. |

- La barra táctil presenta **Planificar** y **Despachar** solo según los menús autorizados. El preparador conserva **Mis tareas** y la consulta de ubicaciones.
- Se mantienen la fecha, prioridad y asignación por sector; se programa solo saldo disponible y quedan los flujos sobre líneas, series y parciales.
- Se mantienen independientes el conteo físico, la consolidación, la salida, la guía local y su registro en RADIS. Crear una salida o abrir el asistente no genera ni envía la guía.
- No se cambia la numeración, la integración con el ERP, las reglas de acceso ni la impresión. No requiere ejecutar SQL manual.
- Prueba sugerida en Odoo 18: un documento completo y uno parcial, en tablet. Crear dos salidas válidas del mismo galpón y confirmar que el asistente ya trae ambas. Simular otra salida de galpón diferente: usar **Ver salidas** y agrupar por separado. Probar que el operador no ve **Despachar**.
