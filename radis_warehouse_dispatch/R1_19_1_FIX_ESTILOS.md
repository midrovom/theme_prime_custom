# R1.19.1 — Corrección de estilos Odoo 18

Base: R1.19 Preparación Directa. Versión: 18.0.1.19.1.

Se detectó una expresión CSS moderna `min(1300px, calc(100vw - 24px))` incorporada al SCSS de la ventana de programación. Es una causa probable del error de compilación cuando un compilador Sass clásico intenta evaluar matemáticamente esa función. Sin el registro del servidor no se puede confirmar que sea la única causa.

- Se restablecen los dos archivos SCSS de R1.18, comprobados byte a byte.
- Los estilos nuevos se declaran como CSS plano en `static/src/css/quick_prepare.css`, registrado en web.assets_backend.
- Se mantiene el modal responsivo mediante `width: calc(100vw - 24px)` y `max-width: 1300px`, sin min() o max() de Sass. Los selectores son específicos de la preparación directa.
- No se modifica la programación, la asignación ni los datos o permisos.

## Actualización
1. Respaldar el código del módulo y base de datos como en las actualizaciones normales.
2. Reemplazar la carpeta radis_warehouse_dispatch del servidor y actualizar el módulo existente (no desinstalar).
3. Reiniciar el servicio Odoo según el procedimiento de la instalación; recargar con Ctrl+F5. Si hay caché de assets, regenerar los paquetes de recursos desde el modo desarrollador de Odoo.
4. Si subsiste el error, consultar el registro de Odoo en el instante de regeneración. Enviar las líneas del error Sass (archivo y línea), no solo el mensaje genérico.

## Validación
Pruebas aisladas y comprobaciones estáticas. En este entorno no están disponibles Odoo ni libsass, por lo que la compilación integral del bundle del servidor y el comportamiento en tablet quedan pendientes de comprobar allí.
