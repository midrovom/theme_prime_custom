# RADIS Warehouse Dispatch R1.3.1 — Planificación y picking por sectores

## Alcance y actualización

Reemplazar exclusivamente el directorio `radis_warehouse_dispatch` por el de este paquete. Respaldar PostgreSQL y filestore. Reiniciar Odoo 18 y actualizar este addon desde Aplicaciones, o mediante `odoo-bin -c /ruta/odoo.conf -d BASE_PRUEBAS -u radis_warehouse_dispatch --stop-after-init` con el servicio detenido y el mismo usuario/entorno de Odoo. No actualizar ni desinstalar los módulos originales. Primero probar en copia de la base. Si existen preparaciones R1.2 en curso, terminarlas o cancelarlas antes de convertirlas: no se migran cantidades ni series preparadas a tareas nuevas. Los despachos históricos permanecen.

La numeración, el registro ERP, el envío de datos electrónicos y la publicación directa en Logística conservan el contrato de R1.2. Configurar y probar API Administrator antes de operar. No hay endpoints nuevos para picking: sus avances se guardan en Odoo. Se consultan saldos y series en tiempo real con los servicios de R1.2. El código POST de API Administrator no está incluido en los archivos disponibles. La publicación directa requiere activar el origen Despachos en la configuración de empresa, según el corte de R1.2.

**No se habilitan transferencias de documentos ERP en esta entrega.** La identidad activa continúa siendo compañía + bodega origen + documento FA. Los códigos de transferencia, el destino administrativo, contacto receptor y el tratamiento de recepción y roturas requieren contrato ERP definitivo. No confundir el traspaso de una tarea entre responsables con una transferencia de inventario.

**Actualización R1.3.1:** antes de actualizar, terminar o cerrar las preparaciones activas R1.3, o configurar explícitamente sus responsables en los sectores correspondientes. No se reasignan tareas históricas automáticamente. Los responsables de bloques/galpones previamente guardados no se eliminan, pero no habilitan picking.

## Configuración inicial

1. Asignar permisos RADIS: Administrador, Supervisor logística o Preparador. Conservar los permisos requeridos de los módulos dependientes.
2. Configuración Despachos → Permisos por bodega: asignar los usuarios que pueden trabajar en cada bodega administrativa. No se amplían permisos por compartir galpón.
3. Configuración Despachos → Responsables por sector: asignar explícitamente los responsables de cada sector. No se heredan responsables de bloque ni galpón. Si no hay responsables elegibles en ningún sector que contiene el SKU, queda Sin asignar.
4. Usar el catálogo de productos y las asignaciones físicas existentes. No se crean existencias por ubicación.
5. Definir el área/posición de consolidación que se identificará en la orden. Es un código operativo de texto; esta versión no reserva capacidad física ni crea etiquetas QR.

## Flujo del jefe de bodega

- Documentos pendientes ERP: consultar una bodega autorizada, seleccionar documentos de la página y pulsar Planificar seleccionados. También puede abrir un documento individual.
- Se crean borradores con las cantidades pendientes al consultar el ERP. Ajustar cantidad a preparar por SKU/línea, prioridad, fecha objetivo y posición de consolidación.
- Publicar tareas (individualmente o seleccionar borradores en la lista y usar Acción → Publicar órdenes seleccionadas). No se publican tareas hasta pulsar este botón. La publicación por lote es transaccional: si falla una orden, no se publica el lote.
- El algoritmo considera todos los sectores donde el SKU tiene ubicaciones y a los responsables activos con grupo Preparador, acceso a compañía y bodega de origen. Elige quien tenga menos líneas de producto todavía por preparar en órdenes activas de esa compañía, incluyendo las asignaciones de la publicación actual. No suma unidades heterogéneas; desempata por sector y usuario ID para tener resultado reproducible. La cantidad íntegra de la línea se asigna a un solo sector/responsable. No se estima el stock físico en esa ubicación.
- Si no hay sector/responsable elegible, queda una tarea Sin asignar. Después de corregir la configuración o las ubicaciones, el jefe puede reasignarla.
- Monitor por sector: revisar prioridades, responsables, cantidades, tareas y pendientes. Actualizar la vista para ver nuevos avances; no hay actualización push automática.

## Flujo del preparador

Mis tareas de preparación solo muestra las tareas propias publicadas, en bodegas autorizadas. Seleccionar ubicación exacta, registrar avances incrementales, no cantidades acumuladas. En productos serializados se escanea una serie/IMEI por unidad, validada por ERP. Se impide superar el saldo asignado y se vuelve a consultar el pendiente ERP. El operario debe comprobar las ubicaciones de su sector antes de reportar faltante.

Ejemplo: 100 unidades asignadas a María, 35 recogidas. Reportar faltante conserva las 35 e inmediatamente transfiere las 65 al siguiente responsable elegible en otro sector, siguiendo la misma regla de carga. Se excluyen sectores ya descartados en esa cadena; si no quedan alternativas se registra una tarea sin asignar. El jefe puede traspasar una parte del saldo o reconsiderar sectores tras corregir el stock/ubicación. Cada cambio queda auditado. No se traspasan unidades físicamente recogidas. El supervisor puede corregir cantidades/series no consolidadas, con motivo y devolución física al sector.

## Consolidación y salida parcial

El supervisor o usuario con rol Supervisor confirma los productos recibidos en la posición de consolidación. En serializados confirma cada serie exacta. No se permite consolidar más de lo preparado. Preparar salida consolidada incluye todas las cantidades consolidadas todavía no asignadas a otra salida; si se necesita una salida de menor tamaño, consolidar previamente solo las cantidades que saldrán. Los demás avances permanecen en la orden. El registro `radis.dispatch` queda Por confirmar y utiliza los lotes de guías R1.2. Una salida parcial corresponde a una guía; una nueva salida utiliza su propio identificador de integración y secuencial ERP.

Se permite seguir preparando mientras la salida está solo local (Por confirmar), pero se pausa el picking adicional mientras la confirmación ERP está en proceso o incierta; evita contar dos veces una salida de estado desconocido. Se puede consolidar mercadería ya preparada. Tras confirmación, se puede liberar la siguiente salida, volviendo a consultar ERP. No se crea otra salida mientras la actual esté pendiente de resolución. El cierre normal requiere todas las cantidades planificadas en salidas confirmadas; el jefe puede cerrar un saldo no preparado indicando motivo, sin afectar ERP, siempre que no quede mercadería preparada sin salida. Ese pendiente podrá planificarse posteriormente.

Si una salida local todavía no enviada se cancela, o el flujo ERP confirma rechazo/cancelación definitiva sin registro, usar Restituir salida no registrada. Reincorpora cantidades/series a la orden y crea una nueva salida preliminar consultando ERP. Nunca se restituye una salida incierta. Si el documento ya no tiene saldo, revisar la conciliación con ERP antes de intentar restitución.

## Mediciones

Productividad de picking: vista pivote y gráfico por responsable/sector, filtros de tarea concluida, usuario, producto y unidad. Se registran cantidad asignada originalmente, transferida, preparada, consolidada e incluida en salida; tiempo asignación → inicio; tiempo inicio → final de preparación; y en reporte separado tiempo final de preparación → consolidación completa. Los tiempos son transcurridos, no minutos de trabajo neto: incluyen pausas. Una tarea parcialmente traspasada mide la cantidad que finalmente quedó a ese responsable; revisar eventos de traspaso para interpretar productividad. El avance global promedia proporción por línea, no mezcla m², kg, cajas y unidades. El reporte de eventos conserva fecha, usuario, ubicación, SKU, unidad, cantidad, serie y motivo. No sumar magnitudes de diferentes unidades. Los indicadores no constituyen una evaluación automática del desempeño.

## Límites y siguientes etapas

Sin servidor Odoo 18 ni ERP de pruebas disponible: el paquete tiene verificación estática y pruebas unitarias de funciones puras, no pruebas ORM/PostgreSQL ni UI ejecutadas. Verificar el plan de pruebas adjunto. No incluye cámara, QR operativo, stock por ubicación, recepción interna ni picking agrupado. No se crean movimientos de inventario Odoo. Para cargas altas medir la latencia del API y la contención del mutex por compañía; se prioriza integridad antes de optimización.
