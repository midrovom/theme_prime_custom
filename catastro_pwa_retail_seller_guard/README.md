# Catastro PWA - Privacidad Tienda y Vendedor ERP

Complemento por herencia para Odoo 18; **no reemplaza** `conedera_odoo_census_mobile` ni modifica `stock_api_assing`.

## Cambios

1. En Gestión de Tienda, las proformas de Consumidor Final se filtran por la empresa activa, el cliente común y **`sale.order.user_id == usuario actual`**. El filtro se aplica **antes** de paginar. No se comparten proformas entre vendedores que usan el mismo cliente Consumidor Final.
2. La misma validación se ejecuta al abrir una proforma, duplicar, editar, modificar promociones, descargar PDF o enviarla a Radis. No solo se oculta la ficha en pantalla.
3. Las proformas creadas por la PWA ya se guardan con `user_id=request.env.user.id`. Se utiliza ese vendedor y su código existente `res.users.vendor_codes` del módulo `stock_api_assing` para exportación manual y automática a Radis; **no se crea un segundo código**.
4. Si falta `vendor_codes` en el vendedor de una proforma, no se permitirá enviarla a Radis desde la PWA hasta que el administrador lo configure en Ajustes -> Usuarios -> Código de vendedor. No se realiza un envío silencioso con código vacío.
5. La sección original «Enviar a Radis» se sitúa inmediatamente después del encabezado de la proforma una vez guardada. No se ejecuta el envío automáticamente: el vendedor debe confirmar la operación y permanecer en línea. El complemento muestra el código ERP configurado.
6. No se cambian permisos ni reglas de registro globales de Odoo Ventas; la restricción se aplica a rutas de PWA. Si se requiere privacidad también en Odoo tradicional se necesita revisar las reglas nativas de `sale.order`.
7. Usuarios con perfil Tienda y Campo simultáneos no reciben el padrón de Catastros desde `bootstrap`, y se bloquea el acceso a endpoints de catastro que validen `_require_census_role`.

## Instalación

- Respaldar base de datos y filestore, y sincronizar pendientes de la PWA antes de cambios.
- Conservar intactas las carpetas instaladas de `stock_api_assing` y `conedera_odoo_census_mobile`.
- Colocar `catastro_pwa_retail_seller_guard` en `addons_path`.
- Reiniciar TODOS los workers de Odoo, actualizar lista de aplicaciones e instalar el complemento.
- Abrir `https://.../catastro/app` con conexión, recargar una vez para renovar el HTML.
- Probar con dos usuarios Tienda en la misma empresa: cada uno solo debería ver sus proformas. Confirmar que el vendedor tenga `vendor_codes` y probar envío Radis en entorno de prueba.

## Precauciones

- El identificador `user_id` del pedido es el responsable comercial; las proformas antiguas sin ese dato o asignadas a otro usuario dejarán de verse desde el perfil Tienda, pero **no se eliminan**.
- Si varios empleados usan **la misma cuenta de Odoo**, esta restricción no permite distinguirlos. Requieren cuentas individuales.
- Las colas offline existentes no se borran ni modifican. Si la proforma aún no está sincronizada, no se puede enviar a Radis; aparecerá la opción después de confirmar el guardado en Odoo.
- El controlador Odoo puede ser extendido por otros complementos. Validar el orden de herencia si existe otro complemento que redefine las mismas rutas.
- Un número de versión distinto entre servidor y PWA debe resolverse actualizando el módulo base y sus archivos; este complemento no cambia el código base de la aplicación.
