# 18.0.1.5.38 — Formato numérico de Odoo en la PWA

- El bootstrap devuelve la configuración del idioma del usuario (`res.lang`: decimal_point, thousands_sep, grouping), dentro de capabilities. Se conserva en el almacenamiento offline existente.
- Se reemplaza el formato fijo es-EC de precios, importes, existencias y porcentajes por el formato configurado en Odoo. Se mantiene la precisión de visualización anterior (2 decimales para money y precisión variable donde se mostraba el valor directo).
- Sin configuración recibida (por ejemplo, primera apertura offline tras actualizar), se usa punto decimal, coma de miles y agrupación de tres dígitos.
- No se modifica el cálculo, almacenamiento ni envío de importes, descuentos, cantidades, precios negociados, formas de pago, perfiles, Radis o PDF oficial.
- Los campos numéricos nativos reciben una indicación de idioma, pero el teclado y la representación durante edición pueden depender del navegador/SO. No se introducen separadores de miles dentro de los valores de edición.

## Actualización

1. Respaldar y sustituir el módulo, reiniciar Odoo y actualizar `conedera_odoo_census_mobile`.
2. En Ajustes > Traducciones > Idiomas, comprobar el idioma asignado al usuario: decimal `.`, miles `,`, agrupación `[3,0]`.
3. Guardar las proformas en curso, volver a abrir la PWA con conexión y pulsar Actualizar. No eliminar IndexedDB ni operaciones pendientes.
4. Comprobar precios, existencias, descuentos, detalle de proforma y totales con Tienda y Campo, y volver a comprobar offline después de sincronizar.

Validación local: sintaxis Python/JS, XML y pruebas del formateador. Pendiente instalación y pruebas funcionales en Odoo y dispositivos reales.
