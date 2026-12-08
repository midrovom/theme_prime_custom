# 18.0.1.5.32 — Stock de otras bodegas solo para Tienda

- Perfil Tienda (`group_quote_retail`): muestra productos con existencias en otras bodegas visibles de la compañía cuando la seleccionada tenga cero. No permite vender stock ajeno como stock local.
- Otros perfiles: conservan el filtro anterior por stock positivo en la bodega seleccionada en servidor, buscador y caché offline.
- Se mantienen las reglas preexistentes de autorización de bodegas y validación al añadir líneas.
- Cache PWA actualizado a v38.

Antes de actualizar: respaldar la base y verificar que no existan operaciones offline pendientes; no borrar IndexedDB. Reiniciar Odoo, actualizar el módulo y recargar la PWA.
