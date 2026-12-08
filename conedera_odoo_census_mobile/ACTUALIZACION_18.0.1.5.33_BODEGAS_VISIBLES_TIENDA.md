# 18.0.1.5.33 — Bodegas visibles para Tienda

- Menú **Catastro > Configuración > Bodegas visibles para Tienda** (administradores).
- Selección por empresa; la lista vacía deja el catálogo de Tienda sin productos.
- Tienda solo ve productos con saldo físico positivo en al menos una de esas bodegas.
- El detalle de bodegas y ubicaciones solo incluye las seleccionadas.
- Bodegas para crear proformas siguen gestionándose independientemente por usuario.
- Los usuarios de Campo mantienen el filtro original de la bodega seleccionada.
- El caché offline de productos antiguos no se muestra si no coincide con el conjunto de bodegas configuradas según el último bootstrap. Para ver un cambio reciente de configuración, sincronice con conexión.
- No se elimina IndexedDB ni operaciones pendientes.
- Antes de habilitar usuarios de Tienda, configurar explícitamente al menos una bodega.
- Actualizar el módulo, reiniciar Odoo y refrescar la PWA.
