# Catastro PWA - Sesiones privadas e instalación (Odoo 18)

## Alcance

Complemento **sin cambios a los archivos** de `conedera_odoo_census_mobile`,
`stock_api_assing`, Loyalty ni Catastro base.

- **Pendientes:** visibles exclusivamente cuando `user_id` y `company_id` de la operación
  coinciden con la sesión actual verificada contra Odoo. En perfil **Tienda**, solo
  se visualizan cotizaciones (`quote`). No se eliminan pendientes de otras cuentas.
- **Sincronización:** el lote se limita a los pendientes de la cuenta y empresa actual.
  Los registros antiguos sin identificador de usuario o empresa se conservan pero
  se ocultan; requieren una revisión administrativa para adjudicarlos, **sin
  sincronizarlos de forma anónima**.
- **Sesiones:** botón **Salir** en la cabecera y **Cerrar sesión** en Más; avisa si
  hay operaciones pendientes y usa el cierre de sesión nativo de Odoo.
  **Iniciar sesión** redirige al inicio de sesión seguro de Odoo y retorna a
  `/catastro/app`.
- **Interfaz:** no incluye enlaces a la interfaz administrativa `/web` (la pantalla
  de autenticación sigue siendo la nativa de Odoo).
- **Instalación:** manifiesto independiente, iconos PNG de 192 y 512 píxeles,
  modo `standalone`, Service Worker y una ayuda de instalación en Más.

## Requisitos

- Odoo 18 Community.
- `conedera_odoo_census_mobile` instalado.
- `catastro_pwa_retail_seller_guard` instalado (control de acceso en las rutas
  de búsqueda, detalle, duplicación, PDF y envío Radis para el perfil Tienda).
- **HTTPS con un dominio y certificado válido** para que los navegadores ofrezcan
  instalación real y Service Worker. En `http://104.248.60.62:8074` no podrá
  completarse una instalación PWA estándar.

## Instalación

1. Hacer copia de seguridad (base de datos, filestore y addons) y sincronizar
   los pendientes propios cuando sea posible.
2. Copiar la carpeta `catastro_pwa_session_guard` en `addons_path`.
3. Verificar que la versión de `catastro_pwa_retail_seller_guard` esté instalada.
4. Reiniciar todos los workers de Odoo, actualizar lista de aplicaciones e instalar
   **Catastro PWA - Sesiones privadas e instalacion**.
5. Abrir `/catastro/app?session_fix=1` con conexión y forzar recarga de la interfaz.
6. Probar cuentas de vendedores distintos de la misma empresa, distintas empresas,
   Tienda y Campo, y la salida/reentrada de sesión.

## Privacidad y modo sin conexión

El complemento no borra IndexedDB ni las operaciones previas. Por privacidad,
la PWA **requiere verificar la identidad contra el servidor al abrir una sesión
nueva** antes de mostrar datos locales sensibles. Después de esa verificación,
se puede continuar durante una pérdida temporal de cobertura mientras la app
permanezca abierta. Volver a abrirla sin conexión después de cerrarla puede
requerir conectividad para revalidar la cuenta; esto impide mostrar datos de
un vendedor anterior en un dispositivo compartido.

La privacidad de la interfaz no equivale a cifrado de IndexedDB: proteger el
móvil con autenticación del sistema operativo continúa siendo importante.

## Compatibilidad

El complemento adapta en memoria los archivos JS de la versión **instalada**
por Odoo, en vez de copiar un JS antiguo y perder personalizaciones recientes.
Las transformaciones se han probado sobre el ZIP disponible
`conedera_odoo_census_mobile` 18.0.1.5.27. Si la versión instalada cambia
sustancialmente los puntos de integración, la adaptación se detiene con un
error explícito en vez de omitir el filtro de seguridad silenciosamente.
Por eso se recomienda ensayar primero en una base de pruebas.

## Pruebas realizadas

- Compilación Python.
- Sintaxis JavaScript (Node 22).
- Validación de los parches de HTML y Service Worker.
- Filtrado simulado: usuario 11/empresa 2 ve su propia cotización y no las
  de usuario 12, empresa 4, las de Catastro o las no atribuidas.
- Integridad ZIP.

**No incluye pruebas conectadas a la base de datos PostgreSQL de producción**
ni prueba de instalación real con un navegador a través de HTTPS.

## Actualización correctiva 18.0.1.0.1 (3 de diciembre de 2026)

Se corrigió un problema de arranque del complemento 18.0.1.0.0: el servidor
adaptaba en memoria `app.js` con coincidencias textuales demasiado rígidas.
Al variar el JavaScript de la PWA instalada, la ruta del archivo podía fallar
con HTTP 500 y el navegador terminaba mostrando «La pantalla tardó demasiado».

- Se mantienen obligatorios los anclajes de seguridad (identidad, filtro de
  pendientes y filtro de sincronización), pero los cambios visuales son
  opcionales. No se modifica el código original de `conedera_odoo_census_mobile`.
- Los archivos JavaScript del complemento se sirven como recursos estáticos
  públicos, igual que los JavaScript originales. No contienen datos de usuarios.
  La autenticación de las consultas y la navegación sigue siendo la de Odoo.
- Si el esquema de JS instalado es incompatible, el servidor entrega un mensaje
  de diagnóstico explícito en vez de HTML de error en la ruta JS o un spinner
  indefinido. En ese caso NO se entrega una versión sin filtros de seguridad.
- Se conserva el enlace de inicio de sesión, antes afectado por una regla de
  limpieza indiscriminada de enlaces a `/web`.
- El Service Worker acepta la nueva versión de los archivos y mantiene la
  configuración de caché sin tocar IndexedDB.

### Prueba del estado de compatibilidad

Con sesión iniciada visite `/catastro/pwa-session/health`: deberá responder
`app_js_status: "compatible"` y `session_guard_version: "18.0.1.0.1"`.
Si responde `incompatible`, revise el log de Odoo y facilite el ZIP **exacto**
de `conedera_odoo_census_mobile` que está desplegado en ese servidor.

### Actualización sin perder pendientes

Reemplace **solo** `catastro_pwa_session_guard` 18.0.1.0.0 por 18.0.1.0.1,
reinicie todos los procesos Odoo y **actualice** ese módulo desde Aplicaciones.
Cierre las pestañas abiertas de Catastro y visite
`/catastro/app?session_fix=18.0.1.0.1`. Si persiste la interfaz anterior,
utilice «Reparar caché de la interfaz», que no elimina la base IndexedDB.
No desinstale la PWA, no use «Borrar datos del sitio» ni elimine las colas locales.
