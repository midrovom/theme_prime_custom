# RADIS Despachos R1.26 · Impresión de guías en Odoo 18

**Si ya tiene una guía numerada, vuelva a imprimirla después de actualizar.** No necesita descartarla, generar otra guía, volver a enviar el despacho ni cambiar el secuencial.

## Actualizar

1. Respalde la base de datos, el filestore y la carpeta actual del módulo.
2. Reemplace la carpeta `radis_warehouse_dispatch` por la del ZIP en el directorio de complementos que usa Odoo. Mantenga una sola copia activa y conserve los demás módulos.
3. Con el código nuevo, actualice **RADIS Warehouse - Despachos** desde Aplicaciones tras reiniciar Odoo, o ejecute la actualización por consola con el usuario del servicio, el servicio detenido y sus rutas habituales.

   ```sh
   /opt/odoo18/odoo18/odoo-bin -c RUTA_CONFIGURACION -d NOMBRE_BASE -u radis_warehouse_dispatch --stop-after-init
   ```

4. Si usó la consola, inicie el servicio. Compruebe la versión **18.0.1.26.0**. La actualización crea los campos y reemplaza las plantillas. No requiere SQL manual.
5. En **Despachos → Configuración → Conexión ERP → Impresión de guías**, revise la obligación de llevar contabilidad y el número de resolución del emisor. Ambos son opcionales, se imprimen si están configurados y se conservan al numerar guías nuevas.
6. Imprima una guía anterior y una salida parcial de prueba. Compruebe en A4 el número, la clave, los productos y el espacio de firmas. Para leer el código de barras, use preferentemente 300 ppp y tamaño real.

## Leer los productos

La columna **Cantidad** es el total de la línea de esa guía. Los embalajes de la misma fila muestran su equivalencia. La guía excluye cantidades pendientes y productos con recogida cero. Cada subdespacho muestra solo lo incluido en su salida.

| Cantidad de la salida | Pallets | Cajas | Placas | Sueltos |
|---|---:|---:|---:|---:|
| 67,32 m² | 1 | 5 | 2 | 0 |
| 17,60 m² | 0 | 9 | — | 1,4 m² |

En el primer ejemplo, 57,60 + 5 × 1,80 + 2 × 0,36 = 67,32 m². En el segundo faltaba el factor de placa. Los ejemplos son ficticios.

- **0** indica que se conoce la equivalencia y no se requiere ese embalaje. **—** indica que no se puede calcular o no aplica.
- Las equivalencias se calculan por línea y SKU, en orden de pallets completos, cajas adicionales, placas adicionales y saldo suelto. Los factores se expresan en la unidad base de ese producto. La asignación física de bultos puede variar si bodega abre un pallet o cambia de embalaje.
- Los factores de la carga de pendientes son `factor_pallet`, `factor_caja` y `factor_placa`. Se admite el factor de placa configurado por compañía y SKU. En productos seriados se conserva solo la cantidad base. El total de la guía separa las distintas unidades.
- El peso se calcula según los kg por unidad, el peso pendiente proporcional de la línea coincidente o el peso de un producto Odoo con el mismo SKU y unidad. Cuando falta información aparece **parcial** o **Sin dato**.
- Se pueden imprimir los campos opcionales del destinatario, condición de entrega, vendedor, comentario, observaciones y orden de despacho si se reciben en los datos del documento. También se admite teléfono y correo de un contacto Odoo identificado. Si falta la orden de despacho, se usa la referencia de la salida.

## Emisor, reimpresión y entrega parcial

- El formato A4 incorpora el logo del ejemplo para el RUC 0992153903001 cuando coincide con el de la compañía. Las demás compañías usan su logo de Odoo. Para cambiar la preferencia del emisor active **Usar siempre el logo de la compañía**.
- Al generar una guía nueva se guarda el detalle imprimible, incluidas cantidades y equivalencias, separado del mensaje para RADIS. La reimpresión usa esa copia y muestra el estado electrónico vigente registrado en Odoo. Las guías anteriores usan la cantidad guardada y los factores recuperables de la preparación o del documento coincidente. Puede faltar información histórica, como la hora de emisión o alguna equivalencia.
- La declaración de recepción se limita al material de la guía y permite registrar novedades. Esta adaptación evita hacer firmar la entrega del pedido completo en una entrega parcial. Revise la redacción con el responsable del formato antes de usarla.
- La guía local se identifica como pendiente. El diseño de impresión no emite autorizaciones, no cambia la serie ni incorpora llamadas adicionales al ERP. El estado autorizado solo se presenta cuando consta en la salida confirmada.

## Verificación en entorno aislado

Se reprodujo el error de QWeb de R1.25 en la celda del SKU y se reimprimió la misma guía con R1.26 conservando número, clave y contenido de la solicitud. Para instalar desde cero la versión anterior de prueba se adelantó la carga de la vista de búsqueda de pendientes. R1.26 ya incluye esa corrección.

Con Odoo 18, PostgreSQL 16 y wkhtmltopdf 0.12.6.1 se comprobaron la instalación limpia, la actualización, guías locales y confirmadas, impresión múltiple, manifiesto y reimpresión tras modificar factores. Se usaron registros simulados con 4, 12 y 23 líneas. Los textos extraordinariamente largos pueden modificar la paginación. El lector de prueba recuperó los 49 dígitos de la clave en las copias de 200 y 300 ppp. A 150 ppp no se logró una lectura fiable. No se hizo una prueba con una impresora física ni se realizaron envíos a RADIS o al SRI.
