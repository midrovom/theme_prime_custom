# 18.0.1.5.37 — Forma de pago obligatoria y protección contra recarga por gesto

Base: 18.0.1.5.36. No se añaden campos de base de datos ni se cambia la lógica de descuentos, existencias, precios negociados, impresión o Radis.

- Tienda y Campo: seleccionar una forma de pago activa de la empresa antes de guardar una proforma nueva o editar un borrador, incluso en modo offline. La validación de servidor utiliza el acceso original de Odoo. No se modifica la obligatoriedad del campo en Ventas nativo.
- Duplicación Tienda: conserva la forma de pago válida de la original; si no tiene una, se impide crear una copia incompleta. Edite el borrador original o cree una proforma nueva.
- Operaciones antiguas sin forma de pago o con opción no disponible: desde Pendientes, elegir y guardar una forma de pago y sincronizar. Se conserva el UUID, los productos, las cantidades y demás datos. Los totales se recalculan en Odoo. No borrar pendientes.
- Recarga por gesto: CSS overscroll-behavior-y:none en la raíz y respaldo JS para navegadores sin soporte. Mantiene el scroll normal, zoom y botón Actualizar. Los gestos controlados exclusivamente por el sistema/navegador pueden no ser interceptables; verificar en los equipos reales.
- Caché de recursos v42 y versiones de servidor/cliente 18.0.1.5.37; IndexedDB sin cambios.

## Instalación
Respaldar, sincronizar pendientes si es posible, reemplazar el directorio del módulo, reiniciar todos los workers y actualizar el módulo. Cerrar y abrir la PWA después de guardar cualquier formulario en curso. No borrar datos del sitio.

## Pruebas
Sintaxis Python, JS y XML, siete pruebas aisladas de selección de pago con Odoo simulado, cinco pruebas de gestos simulados y verificación del ZIP. No se ha ejecutado Odoo ni un navegador móvil real.

En pruebas verificar: guardar con y sin forma de pago (Tienda/Campo, nueva/edición/offline); duplicación de proforma antigua; recuperar un pendiente sin forma de pago; arrastrar hacia abajo en el inicio de una pantalla; desplazamiento normal del catálogo; botón Actualizar; descuentos, PDF y Radis.
