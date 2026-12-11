# Aceptación en base de pruebas Odoo 18 + ERP de pruebas

- Instalar solo complemento; verificar que R1.7 mantiene su dashboard, ubicaciones múltiples y asignación compartida ABS/CDT.
- Crear usuarios preparador A/B, supervisor, administrador; autorizar bodegas explícitamente; validar que un usuario sin permiso no puede ver, abrir ni confirmar documentos o ZIP de esa bodega incluso por RPC/URL.
- Configurar empresa/HTTPS/token, probar ping, catálogo de chofer/vehículo independiente. Seleccionar mismo chofer y placa con dos transportes distintos en lotes separados.
- Consultar factura, iniciar simultáneamente desde dos sesiones para misma empresa/bodega/documento: solo una preparación activa. Probar reasignación del supervisor y auditoría. Probar bodega distinta, misma factura, con saldo ERP independiente.
- SKU en dos ubicaciones del mismo galpón: mostrar ambas rutas. SKU de otro galpón no aparece como ruta sugerida. SKU sin asignación/duplicado: aviso sin datos inventados.
- Cantidades: permitir 0 en una línea, parcial, total; bloquear negativos, superiores al saldo y despacho sin unidades. Cambiar saldo ERP entre consulta y guardado. Verificar que no altera ERP al guardar por confirmar.
- Series: escaneo válido, duplicado misma línea, duplicado otro despacho, SKU/bodega incorrectos, serie ya usada, caída API. Retirar y reescanear. Confirmación rechaza series que cambiaron de disponibilidad.
- Crear lote 3 facturas, dos bodegas de un mismo galpón, localidad ERP y datos transporte; bloquear mezcla empresa/galpón. Reservar secuenciales únicos incluso con VFP concurrente. Una guía por factura; comprobar clave 49 y módulo 11 con casos conocidos.
- Cambiar saldo de una factura después de preparar: otras deben continuar. ERP rechaza dentro de la transacción si saldo/series cambian entre preflight y registro.
- Simular timeout antes/después de reserva y antes/después de commit ERP. Reiniciar cron/Odoo. Comprobar un solo secuencial y un único despacho por UUID. No liberar operación incierta. Rechazo definitivo solo con garantías ERP.
- Confirmar parcial, consultar nuevo saldo e iniciar otro despacho de la factura; nueva guía. Abrir historial previo y comprobar que no se alteró.
- Verificar PDF individual, PDF multi-guía, ZIP, manifiesto, código de barras, texto preliminar, consulta de autorización y reimpresión sin nueva numeración. Probar factura con muchas líneas. Probar rendimiento de 100 guías y ajuste de timeouts.
- Revisar logs/cron y probar cierre/reintento de incidencia. Confirmar ausencia de movimientos Odoo stock. No autorizar producción hasta aceptación de ERP y formato de RIDE.
