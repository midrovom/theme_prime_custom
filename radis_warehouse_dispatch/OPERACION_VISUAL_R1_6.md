# RADIS Despachos 18.0.1.6.0 — responsables y recogida visual

Actualización sobre R1.5.2. Requiere el Smart Warehouse R1.7 que contiene `WarehouseDashboard` y la plantilla `radis_smart_warehouse.Dashboard`. Solo se reemplaza `radis_warehouse_dispatch`. No modifica el código de Ubicaciones, Logística, API Administrator, ni requiere nuevas API. Reiniciar y actualizar el módulo; no desinstalar. Recargar los activos web después de actualizar.

## Responsables

En Ubicaciones → mapa Smart Warehouse, pulsar **Responsables**. El grupo Administrador despachos puede editar; Supervisor logística puede consultar. Seleccionar galpón/bloque, después uno o varios sectores y uno o varios usuarios. Los candidatos son preparadores activos que tienen permiso en al menos una bodega administrativa asociada al galpón físico y pertenecen a la empresa activa. Las tareas siguen comprobando permiso en la bodega administrativa concreta. Se puede agregar (predeterminado), reemplazar o vaciar los responsables. Desde PC arrastrar un usuario a la banda de responsables de un sector agrega al usuario previa confirmación; desde tablet seleccionar mediante botones. El listado tradicional se mantiene.

La configuración se aplica al sector físico compartido. Los indicadores cuentan tareas de órdenes activas, únicamente en bodegas autorizadas al usuario y dentro del filtro de bodega si se seleccionó. No son unidades ni stock. Actualizar carga para refrescar indicadores.

Al reemplazar responsables, activar opcionalmente **Reasignar el saldo de tareas de responsables retirados**. Solo mueve cantidades no preparadas de tareas activas de bodegas autorizadas al administrador, a otro responsable elegible del mismo sector. Crea una nueva tarea y un evento de transferencia. No modifica series ni cantidades preparadas, consolidadas o liberadas. Si no hay candidato, informa el pendiente a revisar; se utiliza el monitor/reasignación existente. Las tareas sin sector no se asignan implícitamente. Si no se activa la opción, las tareas existentes no cambian; un usuario retirado ya no puede seguir preparando y el supervisor debe revisar esas tareas. Los cambios de responsables quedan en Configuración despachos → Historial de responsables (solo lectura). La actualización no concede nuevos permisos de bodega.

## Recogida visual

Mis tareas → **Ir a ubicación / preparar**. Muestra foto si existe en Odoo, documento, bodega, galpón, bloque, sector, cantidades y zona de consolidación. Se dibujan las celdas con las coordenadas registradas y se destacan las ubicaciones actuales del SKU dentro del sector asignado. Seleccionar una posición en el mapa o en la lista de rutas y pulsar Registrar cantidad/Escanear serie. Se abre el asistente de preparación existente con la posición seleccionada, con todas sus validaciones locales. El mapa de otras ubicaciones no concede permiso para preparar en ellas. Si no existe una ubicación vigente, no se inventa una; se muestra aviso para revisar con el supervisor. El mapa no calcula recorrido óptimo, no detecta ubicación del usuario y no representa stock físico por posición.

## Prueba de aceptación en Odoo

1. Actualizar el módulo y abrir Smart Warehouse. Comprobar Localizar/Organizar/Editor sin cambios. Abrir Responsables con admin, supervisor y preparador (este último no tiene botón). Probar tablet y PC.
2. Asignar dos sectores a un usuario con permiso. Probar arrastrar, cambiar, selección masiva, y verificar bitácora. Probar usuario sin permiso y concurrencia de ediciones.
3. Publicar pedido local con SKU en varias posiciones del sector. Desde cuenta preparador, abrir mapa, comprobar foto, rutas y posiciones. Probar posición no válida, cantidad parcial y serial si aplica. Confirmar refresco tras cerrar asistente.
4. Reemplazar responsable, con y sin reasignación, incluyendo tarea parcial. Comprobar cantidades/series y trazabilidad. Probar bodega compartida sin permiso y sector sin candidato.
5. Continuar consolidación y estado por confirmar; las API POST solo se exigen en confirmación final.

Las pruebas automatizadas son aisladas/estáticas; se requiere prueba de actualización, compilación OWL, seguridad ORM y experiencia táctil en Odoo 18 real antes de producción.
