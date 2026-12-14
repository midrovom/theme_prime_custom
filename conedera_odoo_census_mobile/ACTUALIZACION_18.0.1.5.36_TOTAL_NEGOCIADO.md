# 18.0.1.5.36 — Importes negociados visibles para Campo

- Perfil con permiso `group_quote_negotiator`, excluyendo `group_quote_retail`: importe por línea en revisión, importe general en catálogo y proforma guardada, e histórico por producto en Catastro.
- En edición: cantidad × precio negociado; si no se ingresó, se usa precio de lista estimado. Se actualiza al cambiar cantidad/precio.
- En registros guardados: cantidad × `negotiable_price` almacenado. Cero se conserva como dato real; el módulo externo podría utilizar cero como valor predeterminado sin negociación, algo que no es posible distinguir sin su código. No se infiere otro precio para registros ausentes. Histórico separado por moneda, con los límites de consulta ya existentes (800 órdenes, 4000 líneas, 40 productos por catastro).
- Los importes informativos son anteriores a descuentos adicionales, impuestos y recargos; no sustituyen los totales oficiales de Odoo. No se modifican fórmulas, persistencia, permisos, Radis, Loyalty, PDF ni lógica de Tienda.
- Actualizar módulo, reiniciar workers y sincronizar PWA para renovar histórico. No eliminar IndexedDB. Probar Campo con y sin permiso y Tienda (también doble grupo).
- Comprobaciones locales: sintaxis Python/JS y pruebas aisladas de agregación y visualización; no se ejecutó Odoo ni el módulo externo que define `negotiable_price`.
