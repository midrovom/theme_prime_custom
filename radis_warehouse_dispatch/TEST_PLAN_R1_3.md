# Pruebas de aceptación R1.3 (pendientes de ejecutar en servidor)

1. Instalar/actualizar sobre copia de Odoo 18 con R1.7, R1.2, Logística y Guías API. Verificar registro, vistas, ACL y cron. Confirmar que los registros históricos siguen accesibles.
2. Configurar ABS y CDT en un galpón, dos sectores con responsables, un usuario sin permiso CDT. Comprobar que no recibe ni puede abrir tareas CDT, incluso con RPC o URL directa. Verificar que un preparador no puede consultar el listado ERP, publicar, consolidar ni liberar salidas.
3. Preparar un documento con líneas de distintos sectores, uno multizona y otro sin ubicación. Crear borrador, verificar ausencia de tareas visibles. Ajustar cantidades y publicar. Comprobar tareas automáticas y excepción. Con cargas iniciales 9 y 4, verificar que el SKU multizona se asigna íntegro al responsable de 4. Verificar incremento de carga en asignación siguiente.
4. Preparar 35 de 100 y reportar faltante: 35 conservadas, 65 transferidas, total 100. Agotar sectores y verificar excepción. Corregir ubicación/responsable y reasignar. Confirmar que no se pierde auditoría.
5. Probar simultáneamente dos sesiones del mismo y distintos usuarios. Intentar sobreasignar o recoger más del pendiente ERP, repetir misma serie en tarea, otra tarea y preparación R1.2. Verificar transacción, bloqueos y reintentos Odoo con PostgreSQL real. Cambiar saldo ERP entre recogida y confirmación.
6. Registrar series y consolidar cantidades/series. Rechazar serie diferente, cantidad superior, ubicación no asignada. Corregir avance no consolidado con motivo; comprobar auditoría. Probar unidades decimales.
7. Preparar 100, consolidar 60, generar salida de 60; conservar 40 en orden. Confirmar por API y publicar guía en Logística, preparar/consolidar 40 y generar nueva salida. Verificar dos guías y cantidades correctas. Intentar segunda salida con primera incierta y verificar bloqueo.
8. Probar rechazo definitivo ERP, restitución de cantidades, series y nuevo identificador. Confirmar que una respuesta incierta nunca libera stock/series ni reserva otra guía. Reimprimir PDF y ZIP sin consumir secuencial.
9. Probar prioridades, fechas objetivo y planificación masiva. Verificar excepción si falta posición de consolidación o saldo cambia. Probar cierre parcial planificado sin mercadería física pendiente y replanificación del saldo ERP.
10. Verificar reporte de tiempos con eventos conocidos, grupos por usuario y sector y separación de unidades. Verificar que datos de auditoría no se modifican por edición directa.

Pruebas ejecutadas localmente: `python tests/check_package.py` y `python -m unittest discover -s tests -p 'test*.py'`. 57 pruebas unitarias puras, incluyendo 14 nuevas de balanceo, exclusión, cantidades, parciales y precisión. La ejecución no certifica vistas ORM, reportes QWeb, seguridad real, concurrencia real ni compatibilidad de API Administrator.

## Regresión R1.3.1
- Configurar un usuario con carga cero sin responsabilidad en sectores del SKU: no debe ser seleccionado.
- Configurar responsable solo en bloque/galpón, sin responsables de sector: tarea sin asignar.
- Configurar dos sectores del SKU con responsables autorizados, verificar asignación íntegra al de menor carga; excluirlo por faltante y transferir solo saldo al otro.
- Verificar que un responsable sin permiso de bodega no sea elegible.
- Verificar que tareas antiguas asignadas por herencia exijan configurar explícitamente el sector antes de registrar picking.
