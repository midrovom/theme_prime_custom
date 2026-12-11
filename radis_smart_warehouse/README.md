# R1.6 — Múltiples ubicaciones por producto
- Localizar consulta todas las rutas físicas del producto dentro de la empresa activa, agrupadas por galpón, bloque y sector. El filtro administrativo sigue limitando el mapa y la consulta por área, no la lista global del producto. Pulse una ruta de otro galpón para pasar al mapa global y abrir esa ubicación.
- Organizar: seleccione una referencia (la selección permanece activa al volver a pulsarla); use las etiquetas de selección o Limpiar selección para quitar productos. Agregar otra ubicación activa una asignación aditiva, sin origen de traslado. Seleccione el destino y pulse Agregar ubicación aquí; repita en cada posición. La relación única producto/ubicación ya existente evita duplicados. No se retira ninguna otra ubicación.
- Arrastrar desde el catálogo siempre agrega; arrastrar desde una ubicación registrada sigue siendo una reubicación explícita, con confirmación. Se conservan las asignaciones ajenas al origen, incluso si el destino ya contiene el producto.
- No cambia el esquema ni el stock. Actualice sin desinstalar. Se mantienen ABS/CDT, permisos, editor y auditoría. Pruebas Odoo añadidas para múltiples bloques, sectores y galpones. No se ejecutó Odoo real.

# R1.5 — Editor drag & drop y consulta de áreas
- Desde Localizar u Organizar, elija una bodega de control (opcional), un galpón, bloque, sector o ubicación. El panel de detalle muestra referencias distintas, relaciones producto/ubicación y posiciones con registros, más fotos, SKU, cantidad de ubicaciones por referencia y hasta tres rutas por producto. La lista se pagina por 50 referencias; pulsar una referencia en Localizar abre su primera ubicación dentro del área. No representa unidades ni disponibilidad de stock.
- ABS y CDT conservan la misma distribución y asignaciones cuando apuntan al mismo galpón. No se duplican conteos por bodega administrativa.
- Editor de galpones (administrador): arrastre los galpones, bloques y sectores para ordenar elementos del mismo nivel y padre; use la mitad anterior/posterior del destino para insertar antes/después. Las flechas permiten ordenar sin ratón. Arrastre las ubicaciones hacia una posición vacía en su mismo sector; se añade una fila/columna de trabajo en el editor. La superposición se rechaza. Las flechas y el formulario siguen disponibles para pantallas táctiles. La jerarquía, los IDs, códigos QR y asignaciones no se modifican al cambiar el plano. En sectores de más de 500 celdas no se dibujan todos los marcadores vacíos para limitar el costo de renderización; el área del grid sigue admitiendo soltar en una celda vacía.
- Organizar (bodeguero): arrastre desde el catálogo a una ubicación y confirme la asignación; si la tarjeta arrastrada ya estaba seleccionada se usa la selección múltiple, de lo contrario se usa esa sola tarjeta. Arrastre un producto registrado desde el detalle de una ubicación hacia otra ubicación visible del mismo galpón y confirme la reubicación. Para reubicar entre bloques use el flujo Reubicar (seleccionar origen, producto y destino). Solo se retira del origen la relación seleccionada. No se mueve inventario.
- Actualice sobre R1.4 sin desinstalar. No hay migración adicional ni nuevos campos; se reutilizan secuencia, geometría, jerarquía y asignaciones. Se añadieron pruebas Odoo de agregación y del editor. La ejecución en Odoo 18 real queda pendiente.

# RADIS Smart Warehouse R1.4 — Odoo 18 Community
Versión 18.0.1.2.1 · Localizador físico compartido, no inventario.

## R1.4 — Corrección del bloqueo de Organizar
- Se puede asignar, reubicar, retirar o arrastrar productos desde Todas las bodegas / espacio físico, sin elegir bodega administrativa. Si se elige ABS o CDT, sigue registrándose ese origen en el historial; sin filtro se registra la operación física sin bodega de origen.
- El botón Asignar aquí se habilita con permiso de bodeguero, producto(s) y ubicación válidos, y muestra el motivo de bloqueo si falta algo. Se conservan restricciones de empresa y de galpón para la reubicación.
- Actualización sobre R1.3 sin cambios de esquema ni migración adicional. No desinstale el módulo. No modifica stock.
- Se incluyen nuevas pruebas Odoo de operación global, permisos y separación de galpones. No se ejecutaron en Odoo real; se verifican sintaxis y comportamiento aislado de JavaScript.

## R1.3 — Un registro físico, múltiples bodegas administrativas
- Configure ABS y CDT en Configuración > Bodegas de control y asigne a ambas exactamente el mismo registro de Galpón compartido. Se utiliza la identidad del galpón, no la coincidencia de nombres. Dentro de la misma empresa de Odoo.
- Asignar desde ABS, consultar desde CDT: mismo producto, ubicación y registro. Una bodega nueva asociada al galpón ve automáticamente los registros existentes. No se copian ni sincronizan filas: hay una única relación producto/ubicación física.
- Los filtros de catálogo, productos pendientes, conteos, ubicación, búsqueda y asignaciones se aplican al galpón de la bodega elegida. En Todas las bodegas, cada ubicación física se cuenta una sola vez. Galpones distintos mantienen registros independientes.
- Reubicar o retirar desde cualquiera de las bodegas afecta el registro común. Las confirmaciones advierten de este efecto. El historial conserva la bodega desde la cual se hizo cada operación. La bodega original del registro queda como dato de procedencia, no de propiedad.
- El selector de bodega ahora usa texto oscuro sobre fondo blanco explícito, incluidas las opciones, con un borde de foco visible. Se mantiene el mapa al cambiar entre bodegas del mismo galpón.
- La lista Asignaciones se agrupa por galpón e indica las bodegas vinculadas. La definición de espacios físicos sigue agrupada por galpón y nivel.
- En R1.3 se exigía una bodega concreta para operar; R1.4 elimina ese requisito.

## Actualización desde R1.2
Haga respaldo de la base y filestore. Sustituya la carpeta del módulo, reinicie Odoo y actualice (no desinstale). La migración R1.3 consolida duplicados exactos de producto/ubicación, conservando el ID más antiguo de cada par; las diferentes ubicaciones de un mismo producto se mantienen y no se modifica la tabla de auditoría. No cambia IDs de espacios ni códigos QR. Si ABS y CDT están en galpones diferentes, no se fusionan automáticamente: deben apuntar al mismo galpón para compartir. La actualización no modifica stock. Se mantiene el control multiempresa de las versiones anteriores.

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
- Opcionalmente cree bodegas de control asociadas al galpón desde Configuración. Para un sector vacío, use Generar para crear hasta 200 posiciones en cuadrícula. Edite nombre, referencia física, fila, columna, ancho y alto, o mueva una posición con flechas. No se permite superposición dentro de un sector. La identidad (código, empresa, nivel, padre) es permanente. Solo se puede eliminar un espacio sin hijos ni asignaciones.
- Las secciones y pasillos son representaciones referenciales, no un plano arquitectónico a escala. No incluye motor 3D ni dibujo libre de puertas/columnas. Puede registrar referencias físicas en cada espacio.

## Operación
- Localizar: busque por nombre, código interno, código de barras o categoría. Seleccione la tarjeta con la foto existente de Odoo. El mapa resalta ubicaciones del producto seleccionado y muestra los registros físicos comunes de acuerdo con el galpón asociado a la bodega, o todos los galpones en consulta global. También puede entrar desde el botón Ubicaciones de la ficha de producto/variante.
- Organizar: opcionalmente filtre por una bodega de control y seleccione hasta 100 productos (selección múltiple), luego ubicación destino y Asignar aquí. En escritorio también puede arrastrar una tarjeta al mapa y confirmar. En selección múltiple se resaltan las ubicaciones del último producto enfocado.
- Reubicar: seleccione el origen, pulse Reubicar, seleccione productos registrados allí desde su listado, navegue al destino y confirme. La operación retira solo las relaciones seleccionadas del origen para todas las bodegas que comparten ese galpón. Las otras ubicaciones no cambian.
- Retirar: en Organizar, pulse el icono de papelera de una relación existente y confirme. Se retira la relación física común.
- Etiquetas: seleccione una ubicación, pulse Etiqueta > Imprimir. Odoo genera un QR real con `RADIS-ID:<id>`; corresponde a la base en la que se imprimió. No mezcle etiquetas de distintas bases. Los códigos escritos y lectores USB/Bluetooth se introducen en la barra Escanear y se confirman con Enter. La cámara requiere HTTPS, permiso de cámara y navegador con BarcodeDetector (por ejemplo algunos Chromium Android). Si no está disponible, use lector físico o código manual. No se incluye librería de escaneo alternativa para Safari/iOS en R1.
- Menús Asignaciones e Historial: consultas y auditoría por empresa. No se permite editar el historial a través de los permisos normales del módulo.

## Diseño y alcance
- Usa `product.product` (variante individual), imágenes `image_256` mediante `/web/image`, sin copiar fotos. No incluye servicios en el catálogo. Pagina de 24 productos y 50 relaciones por ubicación. Sin reconocimiento de imágenes por IA.
- `radis.warehouse.node`: jerarquía de cuatro niveles con empresa, código de ruta y geometría de cuadrícula. `radis.warehouse.assignment`: relación única producto/ubicación física. `radis.warehouse.history`: registro de asignaciones/retiros, usuario y fecha; una reubicación se registra como asignación y retiro.
- No depende de `stock`; no escribe `stock.quant`, `stock.move`, `stock.location`, costos o cantidades. Una posición sin asignaciones no es necesariamente libre. La ubicación es declarativa; requiere actualización humana para mantenerla correcta.
- R2: vincular ubicaciones físicas a `stock.location`, cantidades y transferencias internas según diseño futuro. La relación de fase 1 no representa stock.
- No crea datos de ejemplo en producción. Compatible por diseño con Odoo 18 estándar. Personalizaciones de catálogo y vistas pueden requerir ajustes.

## Validación y pruebas
En R1.3 se verificó sintaxis Python, XML bien formado, JavaScript con Node, existencia de archivos del manifiesto y estructura del CSV de permisos. También se probó el contraste del selector y sus opciones en Chromium aislado, el cambio de bodega en JavaScript aislado y el filtro de galpón físico con objetos de prueba, sin ejecutar Odoo. Se incluyen pruebas TransactionCase para cubrir herencia automática, asignaciones únicas, cambios desde cualquier bodega, auditoría y aislamiento entre galpones. No se ejecutaron esas pruebas Odoo ni la migración en una base real. No se dispuso de servidor Odoo/PostgreSQL para instalar, compilar assets OWL en ejecución ni probar permisos o cámara reales. Se incluyen pruebas Odoo TransactionCase para ejecutar en una base de pruebas:

```bash
sudo -u odoo /RUTA/venv/bin/python /RUTA/odoo-bin -c /etc/odoo.conf -d BD_PRUEBAS -i radis_smart_warehouse --test-enable --test-tags /radis_smart_warehouse --stop-after-init
```

Prueba de aceptación: crear los 4 niveles, generar posiciones, buscar producto con foto, asignarlo a dos ubicaciones, reubicar una relación, verificar historial y botón de ficha, probar consulta/bodeguero/administrador y cambio de empresa, imprimir/escanear QR, revisar en celular y confirmar que stock permanece igual.

## R1.7 — Panorama de SKU
- La cabecera y el mapa muestran SKU únicos y asignaciones físicas; la pestaña Panorama de SKU presenta un cuadro jerárquico de galpones, bloques, sectores y, opcionalmente, ubicaciones. Pulse una fila para abrir el mapa y el detalle de productos del área.
- El cálculo cuenta una variante `product.product` una vez por área, incluso si ocupa varias ubicaciones. Un código interno repetido en variantes distintas no implica que sean el mismo producto. Las asignaciones son relaciones producto/ubicación. Se muestran ubicaciones con registros y total configurado, no ocupación real ni existencias.
- El total es el número de referencias distintas en el filtro, no la suma de los subtotales. ABS y CDT comparten los mismos resultados al estar asociados al mismo galpón. El filtro global cuenta los SKU únicos de toda la empresa activa, sin duplicar galpones por bodegas administrativas.
- Los indicadores se calculan al cargar/actualizar y después de las operaciones de organización. No hay cambios de esquema ni migraciones nuevas; actualizar desde R1.6 sin desinstalar.
- Pruebas aisladas: `python tests/test_area_metrics_standalone.py`, `node tests/test_area_metrics_ui.cjs`, `node tests/test_multiple_locations_ui.cjs`. Se incluye una prueba TransactionCase adicional de la API para ejecutar en Odoo. La instalación, compilación OWL y pruebas Odoo reales siguen pendientes.
