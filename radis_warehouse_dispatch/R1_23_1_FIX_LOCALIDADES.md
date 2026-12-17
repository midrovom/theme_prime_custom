# R1.23.1 — Normalización de datos de localidades GET

Versión: 18.0.1.23.1; base R1.23.

La fila reportada CBA (establecimiento "001", punto_emision "001", ambiente "2") es válida. En R1.23, una sola fila con datos opcionales no ajustados al formato exacto (por ejemplo, " 001 ", 1, "01" o texto no numérico) podía impedir la sincronización completa.

Cambios:
- Establecimiento y punto de emisión: valores numéricos enteros positivos entre 1 y 999, como números JSON o textos con espacios/ceros de relleno, se normalizan a texto de tres dígitos. No se infieren códigos de texto alfanumérico ni se truncan códigos superiores a 999.
- Ambiente: acepta 1 o 2 como entero o texto sin espacios externos.
- Campos opcionales ausentes/vacíos: se almacenan vacíos. Si un valor no es interpretable, queda vacío y se registra una observación por localidad. No se inventa un valor de emisión.
- El catálogo continúa guardando localidades con código, nombre y estado válidos, aunque algún dato opcional tenga observación. Configuración ERP → Ver localidades muestra las observaciones; el resultado de sincronización indica cuántas filas las tienen.
- Si el código falta, se identifica la posición de fila; si el nombre o activo es inválido, se identifica el código de localidad. Las claves duplicadas y respuestas incompletas siguen rechazándose antes de guardar.
- La confirmación definitiva conserva todas sus validaciones mediante el POST guias/ultima. Nunca utiliza estos metadatos GET para reservar secuenciales ni cambia las guías existentes.

Actualizar el módulo radis_warehouse_dispatch sobre la instalación anterior (no desinstalar) y ejecutar Sincronizar localidades nuevamente. Si la carga muestra observaciones, abrir Ver localidades para identificar los datos de origen pendientes de revisar.

Pruebas: 336 pruebas Python, incluida la fila CBA exacta, formatos SQL rellenados y un catálogo mixto con datos opcionales inválidos; pruebas JS y verificación del paquete. Pendiente validación en el ERP/Odoo real con el catálogo completo.
