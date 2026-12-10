# RADIS Smart Warehouse R1.2 — Odoo 18 Community
Versión 18.0.1.1.0 · Localizador físico, no inventario.

## R1.2 — Galpones compartidos y bodegas de control
- Actualice el módulo existente; no lo desinstale. El proceso de migración crea una bodega de control por cada galpón de R1/R1.1 y vincula las asignaciones existentes por su ruta y empresa. No copia ubicaciones, ni cambia sus IDs ni los QR. Se reemplaza la restricción de unicidad para incluir la bodega de control. El historial antiguo se identifica por la ruta cuando existe su galpón; si no, se conserva como registro anterior sin bodega identificada.
- Configuración > Espacios físicos agrupados: agrupación por galpón y nivel. Abra un galpón para consultar las bodegas vinculadas.
- Configuración > Bodegas de control: cree una o más bodegas administrativas, con código propio, que apunten al mismo galpón. La distribución se mantiene una sola vez. En esta versión cada bodega de control tiene un galpón y comparte su mapa completo; solo se admite compartir dentro de la misma empresa de Odoo. No se crean bodegas nativas de Inventario.
- En el Centro de control, el selector Todas las bodegas permite localizar globalmente, mostrando la bodega junto con cada registro. Para organizar, seleccione una bodega de control concreta. El catálogo, registros, pendientes y reubicaciones respetan el filtro. La etiqueta QR identifica el espacio físico común. La misma combinación producto/ubicación puede existir en dos bodegas, de forma independiente.
- Los permisos siguen siendo por rol y empresa, no por bodega individual. No se permiten reubicaciones entre bodegas de control desde la operación de traslado: registre y retire las relaciones por separado.
- Haga respaldo de base y filestore antes de actualizar y pruebe en una copia. No se ejecutó migración real ni instalación Odoo en este entorno.


## Actualización R1.1 sobre R1 instalado
- Corrige `OwlError: Failed to compile template ... Unexpected token '{'`: el manejador Enter se traslada al componente JavaScript. Otras mutaciones de estado y la creación inicial también usan métodos del componente. Se simplifica el SVG de pallets para no generar bloques dinámicos internos.
- No cambia modelos, permisos ni registros. No desinstale R1: haga respaldo, sustituya los archivos de la carpeta existente `radis_smart_warehouse`, reinicie Odoo y pulse Actualizar en Aplicaciones (o use `-u radis_smart_warehouse` con el servicio detenido, como se indica abajo). Recargue el navegador con Ctrl+F5. Si persiste, active modo desarrollador con activos y regenere los paquetes de activos desde el menú de depuración si está disponible.
- Validación de R1.1: sintaxis JS y XML, reproducción del error con el código generado del registro y prueba aislada de los nuevos métodos. No se ejecutó una instancia real de Odoo ni su compilador OWL.

## Instalación
1. Haga respaldo de base de datos y filestore. Pruebe primero en una copia de la base.
2. Extraiga el ZIP en un directorio incluido en `addons_path`. La estructura debe quedar `/ruta/addons/radis_smart_warehouse/__manifest__.py`.
3. Reinicie el servicio Odoo. En Aplicaciones, active modo desarrollador, actualice la lista de aplicaciones, busque **RADIS Smart Warehouse** e instale.
4. Alternativa por terminal (ajuste rutas, usuario del servicio y base a su instalación; detenga el servicio durante la inicialización):

```bash
sudo systemctl stop odoo
sudo -u odoo /RUTA/venv/bin/python /RUTA/odoo-bin -c /etc/odoo.conf -d NOMBRE_BD -i radis_smart_warehouse --stop-after-init
sudo systemctl start odoo
```
Para una actualización posterior, cambie `-i` por `-u`. Si el comando falla, revise el log antes de reiniciar. No requiere SQL manual, paquetes Python adicionales, Enterprise ni conexión externa.

## Configuración inicial
- En Ajustes > Usuarios, asigne el rol RADIS Warehouse: Consulta (solo lectura), Bodeguero (asignar, retirar y reubicar), Administrador (además configurar el mapa). El usuario administrador estándar recibe el rol al instalar. Otorgue acceso de lectura al catálogo si alguna personalización de su instancia lo restringe.
- Seleccione la empresa activa. Abra Smart Warehouse > Centro de control > Editor de galpones.
- Cree un galpón, p. ej. B01, nombre Galpón principal. Selecciónelo y cree bloque A, sector S01 y ubicación U001. Los códigos admiten A-Z, números, guion y guion bajo; las rutas se forman con `/`.
- Cree al menos una bodega de control asociada al galpón desde Configuración. Para un sector vacío, use Generar para crear hasta 200 posiciones en cuadrícula. Edite nombre, referencia física, fila, columna, ancho y alto, o mueva una posición con flechas. No se permite superposición dentro de un sector. La identidad (código, empresa, nivel, padre) es permanente. Solo se puede eliminar un espacio sin hijos ni asignaciones.
- Las secciones y pasillos son representaciones referenciales, no un plano arquitectónico a escala. No incluye motor 3D ni dibujo libre de puertas/columnas. Puede registrar referencias físicas en cada espacio.

## Operación
- Localizar: busque por nombre, código interno, código de barras o categoría. Seleccione la tarjeta con la foto existente de Odoo. El mapa resalta ubicaciones del producto seleccionado y muestra resultados de acuerdo con el filtro de bodega, o todos los galpones en consulta global. También puede entrar desde el botón Ubicaciones de la ficha de producto/variante.
- Organizar: seleccione una bodega de control y hasta 100 productos (selección múltiple), luego ubicación destino y Asignar aquí. En escritorio también puede arrastrar una tarjeta al mapa y confirmar. En selección múltiple se resaltan las ubicaciones del último producto enfocado.
- Reubicar: seleccione el origen, pulse Reubicar, seleccione productos registrados allí desde su listado, navegue al destino y confirme. La operación retira solo las relaciones seleccionadas del origen. Las otras ubicaciones no cambian.
- Retirar: en Organizar, pulse el icono de papelera de una relación existente y confirme.
- Etiquetas: seleccione una ubicación, pulse Etiqueta > Imprimir. Odoo genera un QR real con `RADIS-ID:<id>`; corresponde a la base en la que se imprimió. No mezcle etiquetas de distintas bases. Los códigos escritos y lectores USB/Bluetooth se introducen en la barra Escanear y se confirman con Enter. La cámara requiere HTTPS, permiso de cámara y navegador con BarcodeDetector (por ejemplo algunos Chromium Android). Si no está disponible, use lector físico o código manual. No se incluye librería de escaneo alternativa para Safari/iOS en R1.
- Menús Asignaciones e Historial: consultas y auditoría por empresa. No se permite editar el historial a través de los permisos normales del módulo.

## Diseño y alcance
- Usa `product.product` (variante individual), imágenes `image_256` mediante `/web/image`, sin copiar fotos. No incluye servicios en el catálogo. Pagina de 24 productos y 50 relaciones por ubicación. Sin reconocimiento de imágenes por IA.
- `radis.warehouse.node`: jerarquía de cuatro niveles con empresa, código de ruta y geometría de cuadrícula. `radis.warehouse.assignment`: relación única bodega de control/producto/ubicación. `radis.warehouse.history`: registro de asignaciones/retiros, usuario y fecha; una reubicación se registra como asignación y retiro.
- No depende de `stock`; no escribe `stock.quant`, `stock.move`, `stock.location`, costos o cantidades. Una posición sin asignaciones no es necesariamente libre. La ubicación es declarativa; requiere actualización humana para mantenerla correcta.
- R2: vincular ubicaciones físicas a `stock.location`, cantidades y transferencias internas según diseño futuro. La relación de fase 1 no representa stock.
- No crea datos de ejemplo en producción. Compatible por diseño con Odoo 18 estándar. Personalizaciones de catálogo y vistas pueden requerir ajustes.

## Validación y pruebas
En R1.2 se verificó sintaxis Python, XML bien formado, JavaScript con Node, existencia de archivos del manifiesto y estructura del CSV de permisos. Se ampliaron las pruebas TransactionCase para cubrir galpón compartido, aislamiento de asignaciones por control y rechazo de ubicaciones fuera del galpón. No se ejecutaron esas pruebas Odoo ni la migración en una base real. No se dispuso de servidor Odoo/PostgreSQL para instalar, compilar assets OWL en ejecución ni probar permisos o cámara reales. Se incluyen pruebas Odoo TransactionCase para ejecutar en una base de pruebas:

```bash
sudo -u odoo /RUTA/venv/bin/python /RUTA/odoo-bin -c /etc/odoo.conf -d BD_PRUEBAS -i radis_smart_warehouse --test-enable --test-tags /radis_smart_warehouse --stop-after-init
```

Prueba de aceptación: crear los 4 niveles, generar posiciones, buscar producto con foto, asignarlo a dos ubicaciones, reubicar una relación, verificar historial y botón de ficha, probar consulta/bodeguero/administrador y cambio de empresa, imprimir/escanear QR, revisar en celular y confirmar que stock permanece igual.
