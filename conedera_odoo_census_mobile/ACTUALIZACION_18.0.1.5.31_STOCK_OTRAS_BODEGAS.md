# Catastro PWA 18.0.1.5.31 — Productos con stock en otras bodegas

- El buscador y la lista inicial incluyen productos con existencias positivas en otra bodega visible de la misma compañía, aun si la bodega seleccionada tiene saldo cero.
- Se mantiene la cantidad física de la bodega seleccionada como `stock_qty`; las otras bodegas se muestran solo para consulta.
- Las bodegas visibles siguen la política actual: tienda ve bodegas de su compañía; campo solo bodegas autorizadas.
- La ficha indica expresamente cuando no hay stock en la bodega seleccionada y deshabilita Añadir; la validación de proformas no cambia.
- El indicador agregado `stock_other_qty` puede guardarse offline; los detalles de otras bodegas y ubicaciones internas no se guardan en IndexedDB.
- Se actualizan versión PWA y caché del service worker para evitar mezclar recursos antiguos.

## Instalación

Respaldar datos y módulo, sustituir carpeta, reiniciar todos los procesos Odoo, actualizar el módulo desde Aplicaciones. No eliminar IndexedDB ni datos del sitio con pendientes sin sincronizar. Confirmar versión 18.0.1.5.31 en PWA y servidor.

## Otros módulos

Los complementos instalados que hereden las rutas JSON o modifiquen `app.js` / recursos / inventario pueden alterar el comportamiento. Este ZIP no permite inspeccionar las instalaciones activas de producción.
