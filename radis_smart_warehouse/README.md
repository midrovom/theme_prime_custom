# RADIS Smart Warehouse R1 — Odoo 18 Community
Versión 18.0.1.0.1 (R1.1) · Localizador físico, no inventario.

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
- Cree una bodega, p. ej. B01, nombre Galpón principal. Selecciónela y cree bloque A, sector S01 y ubicación U001. Los códigos admiten A-Z, números, guion y guion bajo; las rutas se forman con `/`.
- Para un sector vacío, use Generar para crear hasta 200 posiciones en cuadrícula. Edite nombre, referencia física, fila, columna, ancho y alto, o mueva una posición con flechas. No se permite superposición dentro de un sector. La identidad (código, empresa, nivel, padre) es permanente. Solo se puede eliminar un espacio sin hijos ni asignaciones.
- Las secciones y pasillos son representaciones referenciales, no un plano arquitectónico a escala. No incluye motor 3D ni dibujo libre de puertas/columnas. Puede registrar referencias físicas en cada espacio.

## Operación
- Localizar: busque por nombre, código interno, código de barras o categoría. Seleccione la tarjeta con la foto existente de Odoo. El mapa resalta ubicaciones del producto seleccionado y muestra todos los resultados, incluso otros galpones. También puede entrar desde el botón Ubicaciones de la ficha de producto/variante.
- Organizar: seleccione hasta 100 productos (selección múltiple), luego ubicación destino y Asignar aquí. En escritorio también puede arrastrar una tarjeta al mapa y confirmar. En selección múltiple se resaltan las ubicaciones del último producto enfocado.
- Reubicar: seleccione el origen, pulse Reubicar, seleccione productos registrados allí desde su listado, navegue al destino y confirme. La operación retira solo las relaciones seleccionadas del origen. Las otras ubicaciones no cambian.
- Retirar: en Organizar, pulse el icono de papelera de una relación existente y confirme.
- Etiquetas: seleccione una ubicación, pulse Etiqueta > Imprimir. Odoo genera un QR real con `RADIS-ID:<id>`; corresponde a la base en la que se imprimió. No mezcle etiquetas de distintas bases. Los códigos escritos y lectores USB/Bluetooth se introducen en la barra Escanear y se confirman con Enter. La cámara requiere HTTPS, permiso de cámara y navegador con BarcodeDetector (por ejemplo algunos Chromium Android). Si no está disponible, use lector físico o código manual. No se incluye librería de escaneo alternativa para Safari/iOS en R1.
- Menús Asignaciones e Historial: consultas y auditoría por empresa. No se permite editar el historial a través de los permisos normales del módulo.

## Diseño y alcance
- Usa `product.product` (variante individual), imágenes `image_256` mediante `/web/image`, sin copiar fotos. No incluye servicios en el catálogo. Pagina de 24 productos y 50 relaciones por ubicación. Sin reconocimiento de imágenes por IA.
- `radis.warehouse.node`: jerarquía de cuatro niveles con empresa, código de ruta y geometría de cuadrícula. `radis.warehouse.assignment`: relación única producto/ubicación. `radis.warehouse.history`: registro de asignaciones/retiros, usuario y fecha; una reubicación se registra como asignación y retiro.
- No depende de `stock`; no escribe `stock.quant`, `stock.move`, `stock.location`, costos o cantidades. Una posición sin asignaciones no es necesariamente libre. La ubicación es declarativa; requiere actualización humana para mantenerla correcta.
- R2: vincular ubicaciones físicas a `stock.location`, cantidades y transferencias internas según diseño futuro. La relación de fase 1 no representa stock.
- No crea datos de ejemplo en producción. Compatible por diseño con Odoo 18 estándar. Personalizaciones de catálogo y vistas pueden requerir ajustes.

## Validación y pruebas
Se verificó sintaxis Python, XML bien formado, JavaScript con Node, existencia de archivos del manifiesto, CSV de permisos y referencias de vistas estándar en el código de Odoo 18. No se dispuso de servidor Odoo/PostgreSQL para instalar, compilar assets OWL en ejecución ni probar permisos o cámara reales. Se incluyen pruebas Odoo TransactionCase para ejecutar en una base de pruebas:

```bash
sudo -u odoo /RUTA/venv/bin/python /RUTA/odoo-bin -c /etc/odoo.conf -d BD_PRUEBAS -i radis_smart_warehouse --test-enable --test-tags /radis_smart_warehouse --stop-after-init
```

Prueba de aceptación: crear los 4 niveles, generar posiciones, buscar producto con foto, asignarlo a dos ubicaciones, reubicar una relación, verificar historial y botón de ficha, probar consulta/bodeguero/administrador y cambio de empresa, imprimir/escanear QR, revisar en celular y confirmar que stock permanece igual.
