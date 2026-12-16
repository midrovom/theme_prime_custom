# R1.17 — Asignación inicial visible y cantidades precargadas

Actualización del mismo módulo técnico `radis_warehouse_dispatch`, desde R1.16, versión 18.0.1.17.0 para Odoo 18.

## Flujo habitual
1. Agregar tarea: se consulta el saldo libre actual, no el total original del documento. Se descompone de forma exacta en pallets, cajas, placas y cantidad suelta, usando una sola lectura de los factores. Se selecciona el primer sector que contiene el SKU y tiene al menos un responsable autorizado. El orden del sector es el orden natural del código de ubicación completo (ej. A-2 antes de A-10), no la carga de otros sectores. Entre varios responsables del mismo sector, se propone el de menos tareas activas pendientes, con desempate por ID.
2. Los dos campos de sector y responsable aparecen completos. Cambiar de sector selecciona inmediatamente un responsable elegible de ese sector. El planificador puede cambiarlo por otro responsable autorizado del mismo sector. Si no existe ninguno, se muestra una advertencia; nunca se asigna a alguien ajeno al producto, empresa o bodega.
3. Se precargan las cantidades completas, incluso la fracción suelta. El usuario puede ajustar cada casillero; no se vuelve a cargar el saldo al editar. Al confirmar un cambio de campo, Odoo recalcula el total y el saldo. Se elimina la entrada duplicada de cantidad suelta en planificación, recogida y selección de salida. Las cantidades conservan seis decimales de precisión interna.
4. Guardar. Si todavía queda saldo libre, se muestra la opción Guardar y agregar otra; la nueva tarea parte de ese saldo restante y vuelve a proponer el primer sector elegible.
5. Publicar tareas: la generación automática de los saldos no distribuidos utiliza la misma regla de primer sector elegible. Una tarea existente se mantiene en su sector y responsable al dividir si siguen autorizados; si dejaron de estarlo se propone otro elegible. La reasignación por faltante usa el primer sector alternativo y respeta los descartados; no recrea exactamente la misma asignación.
6. Recogida, consolidación y selección de salida precargan el saldo propio de la operación usando la misma conversión inicial. Las correcciones comienzan vacías para evitar devoluciones accidentales; las series mantienen su flujo de escaneo. Los límites y permisos se revalidan en el servidor bajo el bloqueo vigente de la orden.

No se presume que una unidad ERP genérica sea m² por el nombre comercial del producto. Se mantiene la unidad informada por el ERP.

## Instalación
Respaldar la base y el módulo, sustituir únicamente la carpeta `radis_warehouse_dispatch`, reiniciar Odoo y actualizar el módulo. Recargar los recursos de las tablets y cerrar/reabrir asistentes que estaban abiertos con R1.16. No desinstalar; no SQL manual.

## Aceptación en la instancia Odoo
- Caso captura: total del plan 40, saldo libre 17.6, caja 1.8, sin placa, pallet mayor al saldo. Al abrir una tarea deben aparecer 0 pallets, 9 cajas, 1.4 suelto, total 17.6, queda 0. Al cambiar a 8 cajas conservando 1.4 suelto: total 15.8 y saldo 1.8.
- Producto ubicado en A-1 (sin responsable autorizado), A-2 y A-10: sugerir A-2 aun si A-10 tiene menos carga. Con dos responsables en A-2, elegir el de menos pendientes activos. Cambiar a A-10 y comprobar responsable nuevo y dominio restringido.
- Crear 2 o 3 tareas en fechas distintas desde Guardar y agregar otra. Verificar que cada saldo nuevo se precarga; publicar sin exceder el plan.
- Probar sin candidato, con permisos cambiados entre apertura y guardado, sin factores y con producto serializado.
- Recoger y consolidar parcialmente, seleccionar una salida y registrar faltante. Comprobar saldos y acumulados; no duplicar ninguna cantidad.
- Validar en tablet vertical y horizontal con el tema instalado, incluidos el teclado numérico y el refresco de totales después de confirmar cada casillero. Las pruebas aisladas no sustituyen la instalación ni compilación de vistas en el Odoo real.
