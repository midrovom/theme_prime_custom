# R1.20 | Navegación tipo aplicación para bodega

Base: R1.19.2, versión del módulo 18.0.1.20.0.

## Operación del preparador
- Cada tarjeta de Mis pendientes presenta prioridad y fecha de preparación individual explícitas.
- Urgente: rojo; Alta: ámbar; Normal: verde/gris. El texto acompaña al color. Se mantiene el orden por prioridad descendente y luego fecha ascendente.
- Hoy, atrasada (incluye días), futura (se permite adelantar), aplazada y sin fecha. Una tarea sin fecha ya no se etiqueta como Hoy.
- El mapa de recogida ahora recibe efectivamente los datos de fecha/prioridad desde el modelo; la ventana de registrar cantidad también los muestra en modo preparación. Sin nuevos pasos ni cambios en la conversión y validación de embalajes.
- Las listas y tarjetas de tareas de la planificación del supervisor conservan la fecha y resaltan la prioridad.

## Barra inferior
La barra se muestra en la aplicación Smart Warehouse si existen accesos a ubicaciones y despachos. No cambia la navegación de otras aplicaciones Odoo.
- Organizar: abre la pantalla de ubicaciones en modo organizar cuando el usuario tiene el perfil Bodeguero del módulo Smart Warehouse. Si solamente tiene Consulta, se presenta Ubicaciones y se abre el mapa de consulta; no concede permisos de organización.
- Despachos: para el preparador abre Mis pendientes. Si tiene el perfil Supervisor logística, abre Documentos pendientes, que permite programar masivamente o por cantidades. Sus tareas personales siguen en Más.
- Más: presenta las opciones que Odoo devuelve como autorizadas para el usuario, agrupadas. No se ejecutan acciones de menús ocultos ni se elevan permisos.
- La barra reserva espacio inferior en la zona de trabajo, incluido el área segura del dispositivo. Los modales quedan por encima; se conservan el selector de aplicaciones, empresa y usuario. Se usan los servicios nativos de Odoo para navegar.
- Es una interfaz responsiva con apariencia tipo PWA, no una aplicación instalable ni un modo offline. No se cambia el manifiesto PWA de Transcash.

## Compatibilidad y validación
Se conserva intacto el SCSS anterior y el CSS de R1.19.1; el estilo nuevo se declara en un archivo CSS independiente. Se mantienen las reglas de acceso y el cálculo y bloqueo de cantidades. No se amplían permisos ni se requiere SQL manual.
301 pruebas Python/aisladas superadas, incluida una suite Node de 6 pruebas de navegación y permisos mediante servicios simulados. La revisión estática contempla Python, XML, referencias, ACL y acciones RPC.
En este entorno no se dispone del servidor Odoo ni de un navegador Chromium ejecutable, por lo que no se ha renderizado el webclient real ni comprobado el tema personalizado. Debe verificarse en tablet en el servidor después de actualizar.

## Actualización
1. Respaldar la base de datos y la carpeta anterior.
2. Sustituir completamente radis_warehouse_dispatch, reiniciar Odoo y actualizar el módulo existente (no desinstalar).
3. Recargar con Ctrl+F5 y confirmar versión 18.0.1.20.0.
4. Prueba funcional: entrar a Smart Warehouse con un preparador y con un supervisor; abrir Organizar/Ubicaciones, Despachos y Más. Revisar permisos, fecha y colores de una tarea urgente, una futura y una atrasada; abrir mapa y registrar una cantidad. Comprobar que el modal no se solape con la barra y que otra app Odoo conserve su navegación.
