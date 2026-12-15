# RADIS Despachos R1.10 — planificación y recogida por embalajes

Versión Odoo 18: 18.0.1.10.0. Base: R1.9.2. Se conserva el GET y la confirmación final ERP.

## Criterio de conversión

Para productos no serializados cuya unidad de documento es m2, cada operación admite una cantidad directa o una combinación de pallets completos, cajas adicionales, placas adicionales y m² sueltos. El total es la suma de cada cantidad multiplicada por su factor por presentación, más los m² sueltos. Se conserva una única cantidad base en m², sin doble conteo. Los contadores de embalaje deben ser enteros y no negativos; el área y sus factores admiten hasta seis decimales. El resultado no se redondea hacia arriba ni se ajusta automáticamente al saldo.

Ejemplo ilustrativo: 57.6 m²/pallet, 1.44 m²/caja y 0.36 m²/placa. Tres pallets, cuatro cajas y dos placas son 179.28 m². Las cajas y placas son adicionales a las que ya contiene el pallet o caja completa.

## Origen de equivalencias

- `factor_caja` y `factor_pallet` de la fila correspondiente en la última carga GET del ERP. La estructura SQL anterior usa `Medida` y `dimension` como factores divisores del saldo. Verificar con un SKU real que ambos representen m² por caja y m² por pallet antes de operar en producción.
- `factor_placa` (opcional): si está presente y es válido en el JSON, se utiliza como m² por placa. Si no existe o no es válido, se consulta la configuración local exacta por compañía y SKU.
- En **Despachos > Configuración despachos > Equivalencias por placa**, el administrador puede indicar el SKU exacto y los m² por una placa. No se infiere ese valor de alto/ancho, nombre, ni cantidad de cajas.
- Si una equivalencia no está disponible, no se permite introducir esa presentación. Se puede continuar registrando m² directamente o utilizando otras presentaciones con factores válidos. No se exige modificar PHP ni SQL para la configuración local de placas.
- Los factores se muestran en el asistente y se comprueban nuevamente contra la carga/configuración actual en el servidor al registrar. Si cambiaron, hay que reabrir el asistente. No se utiliza el total mostrado por el navegador como dato definitivo.

## Operación

1. Planificación sin publicar: junto a cada SKU en m², usar **Planificar por embalajes** para fijar la cantidad total. También sigue disponible la edición directa en unidad ERP.
2. **Agregar tarea / dividir** y **Dividir / programar**: elegir la forma de ingreso por embalajes para definir cantidades de cada tarea, manteniendo las fechas, prioridades y sectores elegibles. El sistema mantiene los controles de saldo planificable y conserva lo ya recogido.
3. Recogida visual: consultar la equivalencia sugerida del saldo, elegir la ubicación y abrir **Registrar cantidad en esta ubicación**. Introducir la combinación real recogida y revisar el total. Se registra el movimiento únicamente por su equivalente en m². El historial de recogida conserva el detalle de la combinación y los factores usados. Las asignaciones manuales por embalaje también dejan la combinación en el evento de asignación.
4. Consolidar, corregir o transferir: el asistente admite las mismas equivalencias cuando corresponde. La consolidación masiva sin series conserva su flujo previo. Los productos con serie conservan su escaneo y cantidades enteras en unidad ERP.
5. Si no hay suficiente mercadería, registrar lo disponible y aplazar el saldo como antes. No se altera el flujo de salida parcial, validación final ni guía.

La sugerencia de embalajes es una descomposición referencial del saldo en m²; no representa inventario disponible por presentación o ubicación. No se requiere que se respete exactamente la combinación de embalaje planificada si el equivalente autorizado es el mismo. La guía y el ERP siguen recibiendo la cantidad en su unidad de origen.

## Prueba en servidor

- Actualizar el addon, recargar recursos web y sincronizar pendientes.
- Seleccionar un SKU cuya unidad es m² y comprobar los factores de caja/pallet contra su ficha de producto o datos ERP.
- Configurar la placa si corresponde. Verificar que un factor faltante no permita introducir esa presentación.
- Planificar una cantidad en embalajes; agregar dos tareas con diferentes combinaciones; comprobar saldo libre.
- Abrir recogida visual desde una tablet. Registrar una combinación inferior al saldo, verificar historial y saldo restante; probar que una combinación superior sea rechazada.
- Consolidar y generar salida local; verificar que se envía solo la cantidad base consolidada. No se generan guías sin los servicios definitivos.

Pruebas aisladas: 188 superadas; análisis estático de 56 archivos Python, 18 XML y referencias/ACL/botones. No se ejecutó una instancia Odoo real ni la base de producción.
