# R1.15 — Operación tablet-first

Actualización de interfaz de R1.14. No modifica modelos Python, servicios ERP, permisos ni el libro de reservas de subdespachos. Las vistas de productos, tareas, saldos y salidas tienen tarjetas y conservan las listas. En la selección de salida, toque una tarjeta para editar la cantidad o excluirla; la lista editable permanece como alternativa. Las cantidades serializadas siguen siendo indivisibles por tarea. Las equivalencias son matemáticas, no stock por embalaje.

- Operador: Mis pendientes, mapa, registrar cantidad, finalizar con faltante y siguiente tarea. Filtros abreviados.
- Supervisor: Planificar pedidos, cambiar cantidades, distribuir si hace falta, publicar, consolidar y crear salida. Recuperaciones en Otras acciones / Auditoría / Integración. Transporte y fecha antes de confirmar; consultas opcionales ERP y ruta en pestaña separada.
- Control despachos: Operación, Antigüedad ERP y Productividad.

Instalación: respaldo, reemplazar únicamente radis_warehouse_dispatch, reiniciar Odoo, actualizar módulo, recargar recursos del navegador. No SQL manual.

Prueba en Odoo 18: abrir orden borrador y modificar cantidad de una tarjeta, publicar, recoger parcialmente, finalizar con faltante, consolidar, crear salida y editar cantidad de una tarjeta, guardar transporte futuro; revisar que el saldo permanezca y que no se confirme sin POST. Probar tablet vertical y horizontal y listas de respaldo. Los tests locales y XML no sustituyen la compilación de vistas ni la prueba real de Odoo con el tema instalado.
