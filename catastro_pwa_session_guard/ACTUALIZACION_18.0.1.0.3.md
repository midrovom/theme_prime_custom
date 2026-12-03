# Catastro PWA · Sesiones privadas v18.0.1.0.3

## Nueva ficha informativa al ampliar foto del producto

Al tocar la miniatura de un producto en el cotizador:

- Conserva la foto ampliada y sus controles de zoom y cerrar.
- Debajo de la foto presenta referencia interna, categoría, marca y unidad, si están disponibles.
- Consulta la descripción de comercio electrónico (`description_ecommerce` o `website_description`, según los módulos instalados).
- Añade la descripción comercial (`description_sale`), descripción de variante, atributos, categorías web y etiquetas cuando existen.
- La lectura se realiza al abrir la foto. No descarga miles de descripciones al cargar el catálogo ni guarda información privada en IndexedDB.
- Si falla la consulta, la foto sigue abierta y se muestra un mensaje breve.
- Las descripciones HTML se convierten en texto seguro, conservando párrafos y viñetas. No se ejecuta HTML ni JavaScript procedente de la descripción del producto.

## Compatibilidad / seguridad

- Se actualiza el módulo existente `catastro_pwa_session_guard` de 18.0.1.0.2 a 18.0.1.0.3.
- No altera `conedera_odoo_census_mobile`, `stock_api_assing`, Loyalty, ni el resto de módulos.
- NO modifica ni sustituye `app.js`, `boot_guard.js`, `sw.js`, el manifiesto ni la base local IndexedDB.
- El archivo de mejoras `product_info.js` se carga por separado, de forma opcional.
- El endpoint `/catastro/pwa-session/product-info` requiere sesión Odoo y aplica las mismas comprobaciones de cliente y permisos de lectura que el catálogo PWA.
- Los campos web son opcionales: no se obliga a instalar `website_sale`.

## Actualización

1. Respalde la base de datos y sincronice operaciones pendientes, cuando sea posible.
2. Reemplace únicamente la carpeta `catastro_pwa_session_guard` por la de este ZIP, **sin mezclar** archivos de versiones anteriores.
3. Reinicie todos los procesos de Odoo y actualice el módulo `catastro_pwa_session_guard` desde Aplicaciones (o con `-u` en una ventana de mantenimiento).
4. Abra `/catastro/app?product_info=18.0.1.0.3` y pruebe una imagen de un producto que tenga descripción de eCommerce.
5. Verifique que `/catastro/pwa-session/health` devuelva `session_guard_version: 18.0.1.0.3` y `app_js_mode: original_static_no_rewrite`.

**No borre datos del sitio, caché de almacenamiento local o IndexedDB si tiene operaciones pendientes.**

## Pruebas realizadas fuera de Odoo

- Sintaxis de Python y JavaScript.
- HTML comercial convertido sin scripts y conservando saltos/viñetas.
- Pruebas de interacción del modal en Chromium con datos simulados: 360, 390, 768 y 1280 px.
- Cierre del modal y fallo del endpoint sin bloqueo de imagen.
- Integridad ZIP y conservación del `guard.js` anterior sin cambios.

**Pendiente**: validar la consulta con los campos, permisos y productos reales del servidor Odoo.
