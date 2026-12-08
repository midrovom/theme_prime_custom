# 18.0.1.5.35 — Logo de impresión por vendedor

- En Ajustes > Usuarios, un administrador configura **Logo para imprimir cotizaciones**.
- El reporte de `sale.order` (también PDF de Catastro PWA) usa el logo del usuario asignado a la cotización (`sale.order.user_id`), no el usuario que descargue el PDF.
- Sin logo del vendedor, se muestra el logo habitual de la compañía.
- La selección de logo no cambia compañía legal, RUC, datos fiscales, precios ni contenido comercial.
- Los 7 diseños estándar de encabezado de Odoo 18 están contemplados. Personalizaciones de terceros que reemplacen el encabezado pueden requerir integración adicional.
- Probar con cotizaciones de dos usuarios, los dos formatos de impresión y un usuario sin logo antes de producción.
