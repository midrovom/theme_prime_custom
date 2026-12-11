# RADIS Warehouse – Despachos R1.0

Addon independiente para **Odoo 18 Community**, diseñado para RADIS Smart Warehouse R1.7 (manifest base 18.0.1.5.0). Nombre técnico `radis_warehouse_dispatch`, versión 18.0.1.0.0. No sustituye ni actualiza el ZIP base. Añade únicamente una extensión ORM de `radis.warehouse.control` (usuarios de despacho), modelos propios, vistas y un menú hijo. No altera los métodos de asignación, inventario ni las vistas existentes del localizador. No depende de `stock` ni crea movimientos de stock.

## Instalación (primero en una copia de pruebas)

1. Verifique que `radis_smart_warehouse` R1.7 esté instalado y funcionando. Haga respaldo de PostgreSQL y filestore.
2. Extraiga el ZIP de despachos en un directorio que ya esté incluido en `addons_path`. Debe quedar `.../radis_warehouse_dispatch/__manifest__.py`. No copie encima del addon original.
3. Reinicie el servicio Odoo para cargar el código nuevo. Active modo desarrollador, Aplicaciones → Actualizar lista de aplicaciones → quite filtro Aplicaciones si es necesario y busque `RADIS Warehouse - Despachos`. Instale.
4. Alternativa por CLI, ajuste rutas, usuario y base. Detenga primero el servicio Odoo; no ejecute otro servidor simultáneo sobre la misma base.

```bash
sudo -u odoo /ruta/venv/bin/python /ruta/odoo/odoo-bin \
  -c /etc/odoo.conf -d BASE_PRUEBAS -i radis_warehouse_dispatch --stop-after-init
```

No ejecute `-u radis_smart_warehouse` ni actualice el addon base para instalar despachos. Reinicie el servicio según su entorno. Para futuras versiones del complemento utilice `-u radis_warehouse_dispatch`.

## Configuración inicial

- Ajustes → Usuarios: asigne Preparador, Supervisor logística o Administrador despachos dentro de la categoría RADIS Despachos. Los roles incluyen acceso de consulta al localizador; el administrador incluye administrador de Smart Warehouse. El usuario administrador estándar recibe el grupo administrador de despachos al instalar.
- Smart Warehouse → Despachos → Configuración despachos → Permisos por bodega: autorice explícitamente usuarios por bodega. Ni siquiera un supervisor/administrador puede operar sin una asignación. Las bodegas deben existir y sus códigos deben coincidir con ERP. ABS/CDT pueden compartir galpón y ubicaciones, pero sus permisos y saldos son independientes.
- Conexión ERP: una configuración por empresa Odoo, con código ERP, URL HTTPS y token Bearer. El certificado debe ser de confianza para requests. No se admiten redirecciones. Los sufijos de endpoints están en `API_ERP.md`, que debe implementar un adaptador ERP si sus rutas reales son distintas. Probar conexión solo llama a `ping`.
- Transportistas, Choferes, Vehículos: tres catálogos separados y compartidos entre empresas Odoo (un mismo chofer/vehículo puede seleccionarse con cualquier transporte). Importación estándar de Odoo, use cabeceras `name`, `identification`, `phone` para transportistas/choferes y `name`, `description` para vehículos. `active` opcional. No se han cargado datos ficticios.

## Operación

1. Facturas pendientes ERP: seleccione bodega autorizada, filtre fechas o factura/cliente, pulse Consultar ERP. Las páginas muestran el responsable de preparaciones existentes.
2. Preparar / abrir: recupera detalle actualizado y crea un despacho con bloqueo exclusivo por empresa+bodega+documento. Si otro usuario lo preparó, no permite tomarlo. Un supervisor puede asumirlo expresamente, cancelar una preparación o reabrir un despacho por confirmar.
3. En el despacho, cada línea muestra SKU, saldo ERP y las rutas físicas actuales en el galpón asociado a la bodega. Pulse Recoger / escanear: para artículos sin serie, cantidad total recogida; para serializados, ingrese/escanee serie y pulse Registrar serie. Cada serie se valida por API y queda registrada, con ubicación opcional y usuario. Los lectores USB/Bluetooth que emulan teclado pueden escribir en el campo; esta versión no incorpora cámara ni captura automática al pulsar Enter. Mapa abre el localizador original para el producto (que puede mostrar otras asignaciones de la empresa); las rutas del despacho sí están filtradas al galpón correcto. No existe inventario por ubicación en R1.7. Si el SKU es ambiguo o no está en Odoo, se muestra aviso, sin inventar una ubicación.
4. Guardar por confirmar: valida saldos y series otra vez, sin generar guía ni modificar ERP. Permite parciales y deja el bloqueo vigente hasta confirmación o cancelación segura.
5. Supervisor → Por confirmar: marque uno o varios registros → Acción → Generar lote de guías (también hay menú directo). Elija despacho(s), transporte, chofer y vehículo independientemente; consulte localidades ERP, seleccione una, consulte última guía, revise origen, fechas, motivo y ruta. Una factura/despacho parcial = una guía. Hasta 100 despachos por lote, misma empresa y mismo galpón físico (origen compartido). Se permiten diferentes bodegas de control del mismo galpón si el supervisor tiene acceso a todas.
6. Generar lote y confirmar congela los datos y pone en cola. El cron `RADIS: registrar despachos y guías ERP` ejecuta pasos separados: prevalidación, reserva ERP, generación de clave y registro. Puede pulsar Procesar siguiente paso manualmente. Actualice la pantalla para ver los resultados; cron de Odoo debe estar habilitado. Se procesa por factura, no es una transacción única de todo el lote.
7. Confirmados: solo registros que ERP reconoce. En el lote puede descargar PDF consolidado, ZIP de PDFs individuales y manifiesto PDF de carga. Guía individual desde despacho confirmado. Reimpresiones no consumen secuenciales. El formato impreso es provisional, con código de barras y marca de falta de autorización mientras corresponda. Se consulta el estado electrónico mediante botón del despacho; el addon no firma ni autoriza ni genera XML oficial. No use la representación preliminar como sustituto de documento electrónico autorizado.

## Incidencias y límites

- `Revisar antes de reservar`: no se llamó a reserva; puede habilitar reintento desde lote o liberar revisión sin guía desde despacho para volver a prepararlo. Las demás facturas del lote continúan.
- `Resultado pendiente / error`: no se libera ni duplica. Reintentos automáticos con espera progresiva y consulta de estado previa a reenviar si ya existe reserva local. No borrar ni modificar manualmente el UUID, la reserva ni el payload. La idempotencia durable del ERP es condición obligatoria, incluso si Odoo pierde conexión o reinicia.
- `Rechazado por ERP`: solo si ERP certifica rechazo definitivo, ausencia de registro y retiro irrevocable del secuencial. Supervisor puede cerrar y comenzar una nueva preparación. El número retirado no se reutiliza.
- La consulta de última guía es informativa; la reserva transaccional es la única autoridad de numeración. Otros procesos del ERP pueden intercalar números, de modo que un lote no garantiza números consecutivos sin huecos.
- Primera versión: cantidades enteras, identificación exacta por SKU `product.product.default_code` y `linea_id` ERP estable. Requiere clave de acceso de factura para generación. No incluye transferencias, anulación/reversión de un despacho confirmado, reservas físicas por ubicación, consolidación de varias facturas en una guía, generación de XML SRI ni importador de catálogos especializado (use importación estándar). No incluye métricas avanzadas ni ruta optimizada; muestra rutas de cada producto.
- El ERP es la autoridad del saldo y debe validar existencias, series, documento de sustento, origen/destino, fecha, secuencial y clave dentro de una transacción, también para otras interfaces del ERP. Los bloqueos Odoo no bloquean VFP ni otras instalaciones Odoo; se necesita atomicidad ERP. No habilite producción sin probar concurrencia y timeouts.
- HTTPS y token se guardan en configuración Odoo; token visible únicamente para grupo administrador y enmascarado en formulario. Restrinja permisos PostgreSQL y acceso a respaldos. No se usa un vault externo.

## Validación

`python tests/test_logic.py` ejecuta pruebas puras sin Odoo. `python tests/check_package.py` revisa Python/XML/manifest y referencias locales. Las pruebas de instalación real, navegación, cron, PDF/wkhtmltopdf, concurrencia PostgreSQL y API se deben ejecutar en Odoo 18 con un ERP de pruebas. No se han ejecutado en un servidor Odoo dentro del entorno de desarrollo. Consulte `API_ERP.md` y la lista de aceptación `TEST_PLAN.md` antes de habilitar producción.
