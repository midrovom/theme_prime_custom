# R1.19.2 — Corrección al abrir Documentos pendientes

Versión del módulo: 18.0.1.19.2. Base: R1.19.1 (se conservan íntegramente sus estilos y vistas de preparación directa).

## Causa confirmada
Al calcular el estado del documento, `_quick_overview` utilizaba `_` para traducir «Por enviar» y también como variable local al desempaquetar un saldo. Python resuelve ese nombre como local a toda la función y produce UnboundLocalError antes de llegar a la asignación. Se obtiene ahora el saldo directamente, sin reemplazar el alias de traducción.

## Revisión del listado
- Consulta en lote de salidas confirmadas no restituidas, exclusivamente para las órdenes activas encontradas en el ámbito de lectura del supervisor. No se necesita ejecutar el cálculo completo de saldos de las líneas solo para mostrar el estado.
- Cuando una fila de la carga ERP no es válida, aparece «Revisar saldo» y no se anuncia saldo disponible en ese documento. Las demás facturas siguen visibles. Se detectan líneas nuevas, duplicadas, cambios en identidad conocida y saldos inválidos.
- Se mantiene la validación del saldo en servidor al enviar la tarea. No se alteran las reglas de programación, permisos, asignación automática, confirmación ERP ni los datos persistidos.
- Se auditan todos los módulos Python que importan la función de traducción de Odoo: no queda otra función que la oculte con una variable local.

## Comprobaciones
292 pruebas unitarias/aisladas superadas, incluida la ejecución del método de cálculo que originó el RPC, estados del listado, saldo confirmado, tarea diferida, reapertura del saldo y vista previa de cantidades. Validación estática de Python, XML, ACL, referencias, firmas de botones RPC y assets.
No se dispone de una instancia Odoo 18 con los módulos dependientes y datos reales en este entorno; las pruebas no reemplazan una actualización y validación en el servidor.

## Actualizar
Respaldar código y base de datos; sustituir la carpeta radis_warehouse_dispatch completa, reiniciar Odoo y actualizar el módulo instalado (no desinstalar). Recargar el navegador. Confirmar versión 18.0.1.19.2 y probar Documentos pendientes, una preparación parcial y el envío múltiple. No es necesario borrar tablas ni ejecutar SQL manual.
