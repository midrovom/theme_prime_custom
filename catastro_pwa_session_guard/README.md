# Catastro PWA - Sesiones privadas + Ficha informativa de productos

Versión: 18.0.1.0.3

> Actualización de la versión estable 18.0.1.0.2. Sigue sin alterar el JavaScript principal ni los datos offline.

Consulte `ACTUALIZACION_18.0.1.0.3.md` para instalación, nuevos campos informativos y pruebas.

# Catastro PWA: sesiones privadas y recuperación de arranque 18.0.1.0.2

## Qué corrige

La versión 18.0.1.0.1 entregaba un `app.js` generado dinámicamente y cambiaba el HTML y el Service Worker de la PWA. Si la versión de `app.js` instalada no coincidía con lo esperado, el navegador podía quedarse mostrando «No se pudo iniciar la aplicación».

En 18.0.1.0.2 se elimina **completamente** el parcheo dinámico del `app.js`, `boot_guard.js` y `sw.js`. Los archivos originales del módulo `conedera_odoo_census_mobile` se sirven directamente, sin alterarlos. Se carga un `guard.js` independiente para validar la sesión y presentar controles de cuenta.

Además, los endpoints heredados `/catastro/pwa-session/app.js` y `/catastro/pwa-session/boot_guard.js` devuelven los archivos originales por compatibilidad con páginas cacheadas anteriormente.

## Instalación segura

1. Respaldar base de datos y addons; no borrar datos del sitio/IndexedDB del teléfono.
2. **Sustituir** la carpeta `catastro_pwa_session_guard` completa por la de este ZIP (NO fusionar o mezclar con los archivos de 18.0.1.0.1). Los archivos obsoletos `utils/patcher.py` ya no se usan.
3. Reiniciar **todos** los procesos/workers de Odoo 18.
4. Actualizar el módulo `catastro_pwa_session_guard` a 18.0.1.0.2 en Odoo. No desinstalar ni reinstalar el módulo principal.
5. Desde el mismo teléfono, con conexión, abrir `/catastro/app?session_fix=18.0.1.0.2` y entrar con la cuenta correspondiente.
6. Revisar `/catastro/pwa-session/health` después de iniciar sesión. Debe devolver `"app_js_mode": "original_static_no_rewrite"` y `"session_guard_version": "18.0.1.0.2"`.

En caso de persistir el fallo, comprobar en Herramientas para desarrolladores > Network que `/conedera_odoo_census_mobile/static/src/pwa/app.js` devuelve HTTP 200 con JavaScript válido. El complemento ya no sustituye ese recurso.

## Seguridad de Pendientes

- La sesión se verifica en el servidor antes de mostrar datos del dispositivo.
- La vista local `Pendientes` está oculta hasta que los registros se pueden asociar al usuario y compañía activos. Los usuarios de Tienda solo ven las operaciones de tipo `quote`.
- Los registros de otras cuentas permanecen en IndexedDB; no se eliminan por la actualización.
- El endpoint nativo `/catastro/app/sync` ya comprueba `user_id` y `company_id` antes de procesar las operaciones. Este complemento evita la opción de sincronización manual cuando existen operaciones de otras sesiones en la misma cola.
- El perfil de Tienda conserva los controles de acceso a proformas en el addon `catastro_pwa_retail_seller_guard`, que es dependencia de este complemento.

**Importante:** el código JavaScript principal de la PWA sigue perteneciendo al módulo original. El complemento añade controles sobre la interfaz de forma independiente. La sincronización automática de registros locales mezclados en un dispositivo compartido puede seguir fallando de forma segura por las verificaciones de origen del módulo principal; no se eliminan operaciones. Para aislar por completo su procesamiento y soportar múltiples sesiones offline en el mismo dispositivo, corresponde una refactorización del almacenamiento interno de la PWA.

## PWA instalada

Con HTTP por IP (`http://104.248.60.62:8074`) la instalación PWA completa y el Service Worker no están garantizados. Usar dominio con HTTPS para instalación y lanzamiento offline. El botón de cerrar sesión funciona con conexión e invoca el logout nativo de Odoo.

## Pruebas locales

- Sintaxis de Python y JavaScript.
- Arranque de `app.js` original con protección de sesión por JS separado en Chromium, usando autenticación y datos simulados.
- Verificación de que los scripts heredados son entregados sin modificación y no existe importación del antiguo `utils/patcher.py`.
- **No se ha probado** en PostgreSQL/Odoo reales; validar en una copia del servidor antes de producción.
