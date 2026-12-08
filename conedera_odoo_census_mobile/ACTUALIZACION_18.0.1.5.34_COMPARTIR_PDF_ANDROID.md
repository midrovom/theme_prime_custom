# Versión 18.0.1.5.34 — Compartir PDF en Android

Corrección del error `Failed to execute share on Navigator: Must be handling a user gesture`.

- Al abrir el detalle de la proforma, el PDF se obtiene previamente desde Odoo con la sesión actual.
- El botón permanece deshabilitado mientras se prepara el PDF. Cuando está listo, el clic llama `navigator.share()` inmediatamente, sin `await` previo.
- Si la descarga falla, se habilita «Reintentar preparar PDF» y se conserva «Descargar PDF».
- Si el navegador no soporta compartir PDFs, el botón descarga el archivo para adjuntarlo manualmente.
- No se alteran cotizaciones, Radis, reglas de stock, catálogo offline ni permisos.

Actualice el módulo y reinicie Odoo. Compruebe con un navegador móvil real tras refrescar la PWA. No borre el almacenamiento local si hay operaciones pendientes de sincronización.
