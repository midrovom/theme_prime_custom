# Actualizacion 18.0.1.0.5 — Empresa predeterminada de equipos comerciales

- Al abrir el formulario de un equipo comercial nuevo, la empresa se propone automaticamente con la empresa activa de la sesion en Odoo.
- Al crear equipos desde otros flujos (API/importacion), si company_id no se proporciona o llega vacio, se utiliza la empresa activa.
- Se respetan selecciones explicitas de otra empresa y no se modifican equipos existentes.
- No se ha modificado la restriccion de 'Equipo habilitado para Catastro' porque esta definida en un modulo principal no incluido en el ZIP recibido. Si esa restriccion debe permitir company_id vacio incluso sin empresa activa, es necesario modificar el modulo que la declara.
- No se alteran la PWA, ficha de producto, guardas de sesion ni reglas de acceso.

Instalacion: reemplazar el directorio `catastro_pwa_session_guard`, reiniciar Odoo y actualizar el modulo `catastro_pwa_session_guard` (sin desinstalarlo). Respaldar previamente y probar en entorno de pruebas.
