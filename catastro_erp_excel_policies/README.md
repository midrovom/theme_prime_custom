# Catastro – Políticas comerciales ERP por Excel (Odoo 18 Community)

Este módulo **no reemplaza ni modifica** los addons base de Odoo, Catastro, Loyalty ni Radis. Requiere `sale_management` y `sale_loyalty`.

## Qué incluye

- **Loyalty > reglas:** carga SKU en `loyalty.rule.product_ids` (añadir/reemplazar).
- **Loyalty > recompensas:** carga SKU y un porcentaje único en `loyalty.reward.discount_product_ids` y `discount`. Odoo solo admite **un porcentaje por recompensa**.
- **Política ERP completa:** un Excel `SKU,descuento_pct` con porcentajes distintos se agrupa por porcentaje; se crea un programa `promotion` automático independiente por porcentaje, con `loyalty.rule` y `loyalty.reward` limitadas a los mismos SKU. No se mezclan porcentajes entre productos. Se identifica cada lote por `Código política ERP`, de modo que las recargas actualizan sus programas. Con modo **Reemplazar**, los porcentajes retirados desactivan sus antiguos programas; no afectan a programas manuales.
- **Listas de precios:** desde lista existente o nueva, se pueden importar variantes por SKU con precio fijo o descuento porcentual, y cantidad mínima. Solo se actualizan las entradas `catastro_excel_managed`; los ítems creados manualmente no se sobrescriben.
- **Usuarios autorizados:** marcar «Restringir esta lista a usuarios autorizados» y añadir usuarios de la empresa. Solo esas personas podrán leer esa lista de precios por Odoo y, si la PWA utiliza el ORM sin `sudo`, también en su selección. Las listas no restringidas conservan visibilidad normal. Los usuarios requieren además los permisos nativos de Ventas/Odoo.

## Uso

1. Instalar en una **base de pruebas** con copia de seguridad.
2. Abrir **Políticas comerciales ERP > Importar Excel SKU**. También existe la opción en las vistas nativas de Loyalty, sus reglas/recompensas y Listas de precios.
3. Elegir operación, compañía, programa/lista de destino, modo de actualización.
4. Subir uno de los Excel modelo en la carpeta `static/templates` (los de ejemplo contienen SKU ficticios; sustitúyalos antes de importar).
5. Pulsar **1. Validar Excel**. En reglas, recompensas y listas de precios se detiene si falta un SKU o un valor es inválido. En políticas completas se omiten filas inválidas según la versión 18.0.1.0.4. Las duplicidades y errores estructurales se bloquean.
6. Solo cuando la vista previa sea correcta, pulsar **2. Aplicar importación**.

## Columnas de Excel

| Tipo | Cabeceras primera hoja | Notas |
|---|---|---|
| Reglas Loyalty | `SKU` | Solo una selección de variantes. |
| Recompensa Loyalty | `SKU`, `descuento_pct` | Todas las filas de una recompensa deben tener el mismo porcentaje. |
| Política completa | `SKU`, `descuento_pct` | Admiten porcentajes distintos, agrupados en programas. |
| Lista de precios | `SKU`, `precio_fijo`, `descuento_pct`, `cantidad_minima` | Usar **uno** de precio_fijo o descuento_pct por fila. |

**SKU:** se compara con `product.product.default_code` mediante coincidencia exacta, variante por variante. Los SKU deben estar activos y vendibles, pertenecer a la compañía o ser compartidos. Si dos productos coinciden con el SKU, se rechaza el lote completo. Formatear la columna SKU como **Texto**, para no perder ceros iniciales.

**Descuento:** introducir `15` para 15 %. Introducir `0.15` representa 0,15 %, no 15 %. El importador no calcula impuestos, posiciones fiscales ni precios finales: Odoo sigue realizando esos cálculos.

**Excel:** solamente `.xlsx`, primera hoja, hasta 8 MB y 10.000 SKU; importación atómica: si falla, Odoo revierte toda la transacción.

## Seguridad y limitaciones

- La importación está disponible para Gerente de Ventas / administradores. No da acceso adicional de producto o ventas a vendedores.
- Las listas restringidas aplican una regla de registro de lectura sobre `product.pricelist`. Es importante configurar usuarios autorizados antes de restringir. No se modifica su ACL de escritura.
- Una política ERP completa crea distintos programas de promoción porcentual específicos por grupo de SKU. En cualquier política nueva, configure las **bodegas aplicables** desde el complemento de Loyalty por bodega que ya utiliza su instalación, si procede. El importador no cambia las bodegas de programas existentes.
- No convierte tarjetas regalo, recompensas de monto fijo o productos gratuitos. Su objetivo es la política plana porcentual por SKU del ERP.
- Los programas nativos Loyalty pueden representar descuentos con líneas de recompensa; las personalizaciones previas de Catastro gestionan el tratamiento por producto. Verifique cotización, Radis, impuestos y XML SRI antes de producción.
- No se incluyen aquí cambios a `conedera_odoo_census_mobile`, `stock_api_assing` ni puentes Radis.


## 18.0.1.0.1: asignación masiva de bodegas (opcional)

El asistente incorpora **Asignar bodegas a todas las reglas importadas** y
**Bodegas aplicables al lote** para políticas completas, reglas y recompensas.
No cambia las políticas anteriores ni los datos de bodegas cuando la opción
está desmarcada. La validación del Excel sigue siendo obligatoria y también
incluye la selección de bodegas en su firma para evitar aplicar una selección
diferente de la que se validó.

La asignación opera sobre los campos Many2many/Many2one de `stock.warehouse`
que proporciona el complemento de Loyalty por bodega instalado. Si ninguno
de los campos compatibles existe, la importación con asignación masiva falla
con un mensaje explícito, sin modificar políticas. No se añade una relación
paralela que pudiera no ser respetada por la lógica de descuentos.

**Compatibilidad pendiente:** si el módulo externo utiliza nombres de campo
diferentes de `warehouse_ids`, `warehouse_id`, `allowed_warehouse_ids`,
`applicable_warehouse_ids`, `catastro_warehouse_ids`,
`catastro_allowed_warehouse_ids` o `catastro_warehouse_id`, será necesario
adaptar esta lista al modelo real. La presencia del campo no verifica por sí
sola toda la lógica de aplicación de descuentos del complemento externo.


## Bodegas predeterminadas por empresa (18.0.1.0.2)

En **Ajustes > Usuarios y empresas > Empresas**, abra la empresa y configure
**Bodegas predeterminadas para importar descuentos ERP** (solo administradores).
Al abrir el asistente Loyalty se precargan y se activa la asignación masiva.
Se puede cambiar la selección para ese Excel sin sobrescribir los valores guardados.
Si no hay bodegas predeterminadas, la asignación masiva permanece desactivada
y conserva el comportamiento original. La importación de listas de precios no cambia.
La compatibilidad con la asignación por bodega del complemento Loyalty sigue
siendo necesaria; si falta un campo compatible, la validación detendrá la importación.

## 18.0.1.0.3: grupos de políticas comerciales ERP

1. Abra **Políticas comerciales ERP > Grupos de políticas comerciales**.
2. Cree un grupo por conjunto de bodegas: nombre, compañía, código ERP estable y bodegas. Ejemplo `PROMO-SUR` y `PROMO-NORTE`. El mismo SKU puede tener porcentajes distintos en grupos con bodegas no coincidentes.
3. Pulse **Importar Excel** en el grupo, o elija el grupo en el asistente general. Las bodegas se cargan automáticamente y no se editan desde el asistente. El archivo mantiene las columnas `SKU,descuento_pct`.
4. Seleccione una operación: **Reemplazar** retira SKU ausentes del archivo; **Actualizar** modifica solo los SKU del archivo y añade nuevos; **Añadir** incorpora únicamente SKU nuevos, sin modificar descuentos existentes. Desde 18.0.1.0.4, Reemplazar es el valor predeterminado. Los SKU que cambian de porcentaje pasan al nuevo programa dentro del mismo grupo, sin duplicarse.
5. Valide el Excel. La vista previa informa altas, cambios, retiros y SKU sin cambios, muestra hasta 30 comparaciones y exige revalidar si cambia el estado de los programas del grupo. Aplique solo si el resultado es correcto.
6. Consulte el historial en el grupo: fecha, usuario, archivo, operación, bodegas y resumen. Duplicar configuración abre una ficha nueva con las mismas bodegas, sin copiar descuentos; asigne un código nuevo y ajuste las bodegas antes de guardar.

### Compatibilidad y migración

- La actualización no migra ni modifica automáticamente promociones existentes. Para adoptar una política ERP antigua, cree el grupo con el **código exacto** y las mismas bodegas asignadas. La primera validación verifica que sus programas activos tengan una sola regla y recompensa, coincidan en SKU, porcentaje y bodegas. Si hay duplicidad o divergencia, se detiene; revise los datos manualmente antes de continuar. No necesita volver a cargar el Excel solo para registrar el grupo.
- Los códigos ya vinculados a un grupo se protegen contra importación desde el modo manual. Los códigos no vinculados conservan el flujo de compatibilidad anterior (incluyendo su comportamiento de añadir/actualizar por porcentaje). Las importaciones individuales de reglas, recompensas y precios conservan su lógica anterior.
- El código y la empresa de un grupo son permanentes. Para evitar cambios de alcance silenciosos, las bodegas no se pueden cambiar cuando ya hay programas de ese código. Cree otro grupo para un alcance distinto. No se eliminan programas en reemplazos: se desactivan los porcentajes que queden sin productos.
- El control de conflicto bloquea coincidencias de SKU en recompensas porcentuales específicas activas de otros programas de la misma compañía o compartidos, cuando las bodegas se solapan o el alcance es desconocido. Es conservador: también puede advertir coincidencias con promociones sujetas a otras condiciones o fechas. No detecta todas las promociones generales, por categoría, monto, regalo u otras condiciones nativas. No modifica otras promociones.
- Sigue siendo imprescindible verificar el complemento externo de Loyalty por bodega: se reutilizan sus campos detectados, y se exige que la asignación guardada coincida con la del grupo. Sin campos compatibles se bloquea la importación de grupo. No se altera el motor de descuentos ni se garantiza que otros complementos interpreten los campos de la misma manera.
- Pruebe en Odoo 18 de pruebas: Sur SKU X al 10 %, Norte SKU X al 15 %, actualizar Sur a 20 %, añadir nuevo SKU, reemplazar con SKU retirado, conflicto en una bodega compartida, empresa diferente, validación de Excel, precios y reglas/recompensas antiguas. Verifique cotización/PWA/Radis para cada bodega. Respalde antes de actualizar producción.
- Pruebas autónomas de planificación: `python checks/test_policy_plan.py`. Estas no prueban el ORM, instalación XML, ni el motor de Loyalty de Odoo.

## 18.0.1.0.4: archivo crudo ERP y reemplazo completo

- Solo para **Política completa** (grupo y código manual): omite SKU vacíos, inexistentes, inactivos o no vendibles, y descuentos vacíos, no numéricos, cero, negativos, superiores a 100 o que redondean a cero con seis decimales. Las columnas ajenas a SKU y descuento no se interpretan. Mantiene las cabeceras requeridas, formato XLSX y escala 15 = 15 %.
- Reemplazar es el valor predeterminado de política completa. Los SKU sin una fila válida pierden el descuento de esa política, incluso si aparecen en una fila inválida. Otras políticas y bodegas no se modifican. Los modos parciales siguen disponibles y conservan los SKU omitidos.
- Si no hay ningún SKU válido, se bloquea la aplicación salvo que se elija Reemplazar y se confirme expresamente retirar todos los descuentos. Un archivo estructuralmente inválido no puede aplicarse. SKU duplicados válidos o ambiguos en Odoo siguen bloqueando la importación para no elegir un descuento arbitrario.
- Vista previa: número de omitidos y muestra de hasta 100 con número de fila real; para grupos, altas, cambios y retiros. El historial del grupo registra todos los motivos de omisión. Se exige revalidar si cambia la resolución de SKU.
- No cambia la importación individual de reglas, recompensas o listas de precios ni la integración de bodegas. La aplicación sigue siendo atómica. Probar en Odoo antes de producción.
