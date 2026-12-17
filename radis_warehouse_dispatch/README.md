# R1.26 · Impresión de guías de remisión

Consulte [cómo actualizar, reimprimir y leer el desglose por producto](R1_26_IMPRESION_GUIAS.md). Las guías existentes conservan su numeración.

# R1.25 · Generación de guías por documento

Consulte [el flujo y la actualización de R1.25](R1_25_GENERACION_POR_DOCUMENTO.md). Los documentos sin saldo se muestran al final y el resto del lote continúa.

# R1.24 · Generar guías en Odoo

La numeración y el contrato del ERP se describen en [Guías numeradas en Odoo](R1_24_GUIAS_ODOO.md). El GET de localidades proporciona `ultimo_secuencial`. Solo se requieren los POST para el registro en RADIS y las consultas posteriores. Las secciones anteriores describen versiones históricas.

# R1.5.2 — Preparación local sin POST

Ver `OPERACION_LOCAL_R1_5_2.md` para el flujo vigente. La preparación usa el snapshot GET y la validación en tiempo real se exige antes de reservar/confirmar. Esta sección prevalece sobre las referencias anteriores a la obligatoriedad de POST durante picking.

# Actualización R1.5.1 — corrección de instalación Kanban

Se sustituyen cuatro botones `type="open"` sin nombre por enlaces Kanban nativos `a type="open" role="button"`, conservando sus etiquetas y tamaño táctil. Sin cambios de modelos, datos, API ni permisos.

# Actualización R1.5

Consulte `OPERACION_MOVIL_R1_5.md` para la nueva pantalla de pendientes, diagnóstico de bodegas y vistas móviles. Las instrucciones históricas de R1.4 y anteriores se mantienen como referencia.

# RADIS Warehouse Dispatch R1.3.1 — Planificación y picking por sectores

Versión 18.0.1.3.1. Actualiza únicamente `radis_warehouse_dispatch`. No modifica Smart Warehouse R1.7, Logística Transcash ni Guías API.

**Corrección R1.3.1:** solo se asigna picking a responsables explícitos de sectores con ubicación del SKU y permiso sobre la bodega de origen. No se heredan responsables de bloque/galpón. Revisar tareas abiertas antes de actualizar.

**Alcance R1.3:** planificación y picking por zonas, asignación por carga, traspaso de faltantes, consolidación y salidas parciales; conserva confirmación ERP e integración directa R1.2. El contrato de facturas R1.2 sigue vigente. No se habilitan transferencias ERP en esta entrega; falta confirmar su código real, destinatario, destino, sustento y recepción. Los traspasos entre responsables no son transferencias de inventario.

Consulte `OPERACION_R1_3.md` y `TEST_PLAN_R1_3.md` para instalación y pruebas. Los apartados R1.2 siguientes son antecedentes de integración; las reglas de picking de R1.3 prevalecen.

---

# RADIS Warehouse – Despachos R1.2 · Integración directa

Odoo 18 Community. Nombre técnico: `radis_warehouse_dispatch`. Versión: `18.0.1.2.0`. Complemento de `radis_smart_warehouse`, `logistica_transcash` y `transcash_guias_api`. Los archivos de los tres módulos originales no se modifican; las extensiones ORM y vistas heredadas se cargan al instalar/actualizar exclusivamente este complemento.

## Cambio principal

Despachos Odoo genera la guía y mantiene el documento y cantidades confirmados; el ERP registra la salida y entrega las referencias reales del registro; Logística recibe directamente la guía desde Odoo en `transcash.guia` y continúa su flujo de rutas, embarques, evidencias, roturas, entregas y liquidación. No se utiliza el staging de importación para las nuevas guías locales. `transcash.guia.linea` se conserva por compatibilidad con los controles de roturas, notas de crédito, evidencias y reportes. Cada línea publicada apunta al renglón de despacho (`radis_dispatch_line_id`) y al producto de Odoo (`product_id`); los nombres/cantidades históricos son snapshots, no un nuevo catálogo. El vínculo de cliente es `res.partner`. No se generan cuentas de usuario ni contraseñas nuevas desde el despacho. Se reutilizan transportistas, choferes y vehículos `tc.*` existentes de la empresa activa, de selección independiente.

## Instalación en pruebas

1. Verificar que Smart Warehouse R1.7, Logística Transcash 18.0.5.33.0, Transcash Guías API 18.0.2.44.0 y el addon que define `api.administrator` estén instalados y funcionando. Respaldar base PostgreSQL y filestore.
2. Descomprimir el ZIP solo en el directorio `addons_path` correspondiente. Si se instaló R1.0 o R1.1, reemplazar solo la carpeta `radis_warehouse_dispatch` por la nueva. Reiniciar/actualizar exclusivamente este addon. No reemplazar ni actualizar los tres originales.
3. Aplicaciones → Actualizar lista → buscar RADIS Warehouse - Despachos → instalar o actualizar. Alternativa CLI (ajustar rutas, detener primero el servicio):

```bash
sudo -u odoo /ruta/venv/bin/python /ruta/odoo/odoo-bin \
  -c /etc/odoo.conf -d BASE_PRUEBAS -u radis_warehouse_dispatch --stop-after-init
```

Usar `-i` en instalación nueva. No ejecutar `-u all`. Se preservan los registros anteriores y campos históricos. No se realiza una migración destructiva de los productos/guías de importación antiguos.

## Corte por compañía

- Completar la última importación histórica de guías ERP. Cerrar o confirmar las preparaciones R1.0/R1.1 y revisar operaciones pendientes/errores. Comprobar que todas las guías anteriores están publicadas. Durante el corte suspender temporalmente nuevas preparaciones de esa compañía.
- En Smart Warehouse → Despachos → Configuración → Conexión ERP, seleccionar **Origen de nuevas guías logísticas: Despachos Odoo**. El valor inicial se conserva en Importación ERP por seguridad: cambiarlo explícitamente por empresa después de instalar y probar. La extensión desactiva importación GET/cron/manual y push legacy de esa compañía; otras empresas pueden seguir utilizando el modo ERP. El cambio se bloquea con preparaciones abiertas o despachos antiguos sin publicar. No se reactiva la importación después de crear despachos locales sin revisión técnica.
- Los permisos por bodega se asignan como antes. Usar los grupos de Logística existentes para la operación posterior; no se amplían automáticamente derechos Portal.
- Configurar diez servicios POST por compañía en API Administrator según `API_ERP.md`, probar conexión y habilitar. La implementación real de `api.administrator.call_api` no estaba incluida: sigue pendiente comprobar su argumento de cuerpo POST. No activar en producción hasta verificar transacciones ERP, reserva idempotente y referencias devueltas.

## Operación

1. Consultar facturas pendientes y preparar por bodega. Homologar cliente con el mismo algoritmo fiscal/ref de Logística. Resolver cada SKU con catálogo Odoo por código exacto. Si SKU duplicado, ausente o archivado, no crear otro producto ni preparar una guía local incorrecta. Mostrar ubicaciones reales del galpón compartido según el producto existente.
2. Recoger cantidades por unidad (hasta 6 decimales para no serializados; series en cantidades enteras), escanear series obligatorias y guardar por confirmar. Bloqueo exclusivo por empresa, bodega y documento.
3. Seleccionar facturas preparadas, localidad ERP, transportista, chofer y vehículo; generar lote. Validar saldos, destino y referencias antes de reservar. El ERP reserva secuencial y registra despacho/guía atómicamente; Odoo genera la clave de 49 dígitos y mantiene el payload congelado.
4. Al confirmar ERP, publicar automáticamente en Logística (sin GET `getguiaslogistica`). Se crea exactamente una guía operativa por despacho; las líneas enlazan el mismo producto y detalle de picking. La ruta, embarque, aprobación de carga, evidencias, recepción, pagos y devoluciones continúan por sus mecanismos existentes. La guía comienza registrada, no se crea ruta/embarque automáticamente. El estado de autorización SRI es independiente.
5. Si publicación local falla, el ERP sigue confirmado; cron local reintenta sin registrar otra salida. Supervisor puede pulsar Reintentar publicación o Conciliar referencias ERP si faltan IDs reales (consulta de estado, no importación). Si existe una guía histórica con igual número/ID, se bloquea la publicación y se revisa manualmente. No se modifican guías en operación.
6. PDF individual, PDF consolidado, ZIP, manifiesto por unidades y reimpresión mantienen numeración y clave originales. Plantilla RIDE provisional hasta recibir el formato real.

## Límites que requieren verificación

- No se recibió el módulo de devoluciones separado, ni el código de API Administrator, ni un servidor de pruebas. El catálogo estándar `product.product` se confirmó en Smart Warehouse y Despachos; debe verificarse si devoluciones añade códigos/atributos específicos. Las guías importadas anteriormente conservan `tc.product`, `tc.guide.line` y sus vínculos comerciales; migración histórica opcional tras auditar SKU duplicados, referencias y daños existentes. Los indicadores comerciales de marca/fabricante/proveedor de producto actualmente apoyados en staging no incorporarán los nuevos despachos hasta mapear atributos reales y sus permisos desde el catálogo común. El dashboard operativo usa `transcash.guia` y `transcash.guia.linea`, que sí se alimentan directamente.
- No se inventan pesos, conversiones, precios ni proveedores. Solo se representa peso/pallet/caja directamente cuando esa es la unidad; los demás equivalentes se dejan sin cuantificar (los campos numéricos existentes muestran cero por defecto). La fecha prevista inicial toma fin de traslado. Validar con el usuario los datos de carga adicionales.
- La relación con notas de crédito utiliza referencias ERP reales y cliente existente; si `res.partner.ref` difiere del código de cliente congelado, se bloquea el envío de NC hasta conciliar. No se reescribe un partner histórico ni se altera la API de NC original. No se automatiza creación de cuentas nuevas. No se incluyen reversión/anulación definitiva, transferencias ni XML/firma SRI en esta versión.
- Pruebas estáticas y unitarias no sustituyen instalación, migración real de tipos numéricos, vistas heredadas, reglas de acceso, portal, cron, generación PDF, concurrencia PostgreSQL y llamadas ERP. Ejecutar `python -m unittest discover -s tests -p 'test_*.py'` y `python tests/check_package.py`; luego `TEST_PLAN.md` en un entorno de pruebas. No habilitar producción sin aceptación.
