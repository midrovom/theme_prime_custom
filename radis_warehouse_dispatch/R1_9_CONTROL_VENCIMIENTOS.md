# RADIS Despachos R1.9 — control de vencimientos y antigüedad

Versión 18.0.1.9.0, basada en R1.8. Actualizar únicamente `radis_warehouse_dispatch`, no desinstalar. Reiniciar Odoo, actualizar módulo, recargar navegador y sincronizar pendientes. No requiere nuevas dependencias ni POST.

## Operación

- Operador: Mis pendientes de preparación (todos mis pendientes, mis atrasadas, mis tareas hoy, mis futuras, mis aplazadas). Los accesos directos limitan por usuario y compañía activa, con las reglas de bodega existentes. Fecha futura sigue siendo una sugerencia, no bloqueo de recogida. Prioridad urgente/alta/normal y luego fecha e ID. Aplazadas requieren reactivación por supervisor.
- Control despachos: vencimiento de tareas, antigüedad ERP, salidas programadas y saldo operativo de planes, además de los indicadores R1.8. Cada contador abre el conjunto correspondiente recalculado al pulsarlo. El filtro de bodega aplica a todo; responsable/sector a vencimientos de tareas y productividad; rango de fechas a métricas y confirmaciones históricas, no al saldo actual. Pulse Actualizar indicadores tras cambiar filtros o para refrescar. No hay refresco automático de un panel dejado abierto.
- Los días se calculan en calendario de Ecuador continental (America/Guayaquil). Documento de hoy: 0; tarea de ayer aún pendiente: atraso de 1. Las tareas sin saldo no son atrasadas. Aplazadas vencidas y sin responsable son alertas de subconjuntos, no cifras para sumar al total. El documento/bodega es la unidad de conteo de antigüedad; una factura en varias bodegas se cuenta en cada bodega correspondiente.
- Antigüedad: 0–2, 3–7, 8–15, 16–30 y 31+ días desde fecha de emisión; promedio y máximo. No equivale a incumplimiento de fecha de entrega pactada. El detalle se ordena por fecha original (más antigua primero). Saldo de ERP abarca todos los documentos sincronizados, no solo los que aún no están planificados.
- Salidas: atrasadas, hoy, futuras, listas sin fecha; planes con saldo operativo y salida prevista vencida/hoy/futura, incluso cuando tienen una salida parcial creada. No sumar estos indicadores de distinto nivel. Confirmación ERP no prueba entrega al cliente.
- Salud de carga: última carga completa y aviso si excede 30 minutos, si la última consulta registrada falló o si existen bodegas sin vincular. Umbral informativo fijo, no SLA ni bloqueo.

## Complemento opcional SQL/PHP para identificar documentos nunca despachados

El endpoint `getdocumentospendientes` conserva su contrato. R1.9 funciona con la respuesta actual. Sin embargo, el SELECT filtra líneas con `Pendiente > 0`: un SKU totalmente despachado ya no aparece. `cantidad_despachada` también puede incluir ajustes de devolución. Por eso no se debe declarar una factura como nunca despachada solamente porque las filas pendientes tengan cero despacho.

Estados en Odoo:

- Con despacho físico y saldo pendiente: hay evidencia positiva en `cantidad_despacho_fisico` de alguna línea visible o el nuevo indicador global es positivo.
- Sin despacho (confirmado por ERP): todas las filas pendientes incluyen el indicador global negativo explícito.
- Historial no concluyente: falta evidencia global y ninguna línea visible tiene despacho físico positivo. No significa sin despacho.

Para completar la clasificación, añadir a la consulta existente (alias `v` de `vw_EstadoDespachoFacturas`), antes del WHERE:

```sql
LEFT JOIN (
    SELECT tip_aplic AS tipo,
           num_aplic AS numero,
           bodega,
           MAX(Fecha_Despacho) AS ultimo_despacho
    FROM dbo.LVI_DETALLE_DESPACHOS
    WHERE tip_aplic = 'FA'
      AND ISNULL(cantidad, 0) > 0
    GROUP BY tip_aplic, num_aplic, bodega
) dh
    ON dh.tipo = v.TipoFactura
   AND dh.numero = v.NumeroFactura
   AND dh.bodega = v.CodBodega
```

Agregar dos columnas al SELECT (mantener las demás y `WHERE v.Pendiente > 0`):

```sql
CAST(CASE WHEN dh.numero IS NULL THEN 0 ELSE 1 END AS BIT)
    AS documento_con_despacho_fisico,
CONVERT(VARCHAR(19), dh.ultimo_despacho, 126)
    AS ultimo_despacho_documento
```

En el `foreach` del controlador PHP existente:

```php
$tmp["documento_con_despacho_fisico"] =
    ((int)$Despacho["documento_con_despacho_fisico"] == 1);
$tmp["ultimo_despacho_documento"] =
    $Despacho["ultimo_despacho_documento"];
```

El indicador representa la existencia histórica de un movimiento de despacho positivo registrado por documento y bodega (no entrega al cliente). La consulta se basa en los campos de LVI_DETALLE_DESPACHOS ya compartidos; verificar con el ERP si existen movimientos anulados/invalidables y aplicar su filtro oficial antes de utilizar como KPI de producción. No se ha ejecutado contra SQL Server real. No cambiar el PHP hasta incorporar los alias en el SELECT. Sin ese complemento Odoo seguirá operando con clasificación conservadora. La fecha de último despacho mostrada puede corresponder solo a filas pendientes si no llega la fecha global. No se modifica la validación de saldo definitiva ni company_registry.

## Pruebas de aceptación en Odoo

1. Publicar tres tareas propias con fecha ayer, hoy y mañana (para ayer usar una tarea que ya venció; el planificador no permite programar en pasado). Verificar cada acceso y el orden por prioridad.
2. Preparar anticipadamente la futura: su fecha prevista no cambia; la salida no se adelanta automáticamente.
3. Aplazar una tarea vencida, comprobar que sale de la cola activa y aparece en aplazadas vencidas. Completar una tarea y comprobar que sale del atraso activo.
4. Revisar Control despachos con dos usuarios/sectores y bodegas distintas; abrir cada contador. Verificar que no aparezcan bodegas no autorizadas.
5. Comparar facturas pendientes de 0, 2, 3, 7, 8, 15, 16, 30 y 31 días con ERP. Probar una factura con un SKU totalmente despachado y otro sin despacho; debe ser parcial si llega el nuevo indicador positivo, desconocida si no hay evidencia global ni en filas visibles.
6. Programar salida hoy y futura; comprobar una vencida pendiente de confirmar y una confirmada (no cuenta en atraso actual). Probar orden parcialmente liberada con más tareas pendientes.
7. Verificar indicadores con última sincronización antigua y permisos limitados. Confirmación ERP sigue bloqueada sin POST.

No se agrega un SLA histórico de entrega OTIF: requiere fecha de entrega comprometida, entregas efectivas y tratamiento de anulaciones. No se suman unidades heterogéneas. Los indicadores miden preparación y confirmación ERP, no llegada al destino. Pruebas aisladas y estáticas, no instalación real en Odoo.
