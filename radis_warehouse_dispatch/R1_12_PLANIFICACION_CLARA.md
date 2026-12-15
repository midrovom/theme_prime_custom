# R1.12 — Planificación clara y responsables

Actualización desde R1.11. Solo reemplazar el addon `radis_warehouse_dispatch`; reiniciar Odoo, actualizar el módulo y recargar el navegador. No desinstalar. No modificar PHP, SQL Server ni los demás módulos.

## Responsables

En Ubicaciones → Responsables, un administrador de Despachos puede ver todos los usuarios internos activos autorizados en las bodegas del espacio físico y con acceso a la compañía, incluso sin el grupo Preparador. Al confirmar explícitamente una asignación, se añade solo ese grupo básico (incluido su grupo de visor de Ubicaciones). La selección se comprueba en servidor. Los usuarios no seleccionados no cambian; los permisos de bodega, compañía y sector siguen siendo obligatorios al trabajar. No se conceden roles de supervisor ni administrador ni nuevas bodegas. El rol básico es global en Odoo: permitirá operar también en otras bodegas para las que el usuario ya tenga autorización y sector asignado. No se revoca automáticamente al quitar una asignación. Usuarios inactivos, portal o de otra compañía no son candidatos. En el listado Configuración → Responsables por sector se aplica el mismo criterio para nuevos responsables.

## Planificación y salida

- Pedidos por despachar → abrir documento: equivalencia sugerida por línea del saldo pendiente de la última sincronización.
- Planificar pedidos → Planificación: equivalencia del saldo de la orden y de la cantidad planificada, junto a la cantidad original. El saldo de origen de una orden existente no sustituye la consulta del saldo ERP actualizado; la ampliación valida la última carga.
- Cantidad a preparar: el formulario propone pallets, cajas, placas y saldo suelto correspondientes a la cantidad que ya estaba planificada. Cambiar cantidades y guardar. Agregar tarea permite distribuir el saldo libre por sector, responsable, fecha y prioridad. El formulario propone la combinación del saldo libre; corregirla si se desea una fracción.
- Publicar preparación: asignación automática del saldo no distribuido a los candidatos elegibles.
- Tareas y recogida: revisar avance y consolidar; Crear salida / dividir despacho: seleccionar cantidades consolidadas y consultar sus equivalencias. En Salidas por confirmar, consultar la equivalencia de la cantidad incluida en el despacho y asignar transporte.

Los factores `factor_caja`, `factor_pallet` y, si existe, `factor_placa` deben representar cantidad base ERP por embalaje. Si falta el último, usar Configuración → Equivalencias por placa; para unidades diferentes de m² confirmar explícitamente la equivalencia. No se deducen factores de dimensiones, nombres ni de la unidad vacía. No se crean conversiones ficticias. No se muestran equivalencias para productos serializados. El desglose usa pallets completos, cajas adicionales, placas adicionales y resto en la unidad ERP. Es una propuesta matemática, no stock físico por embalaje ni evidencia de la combinación realmente cargada. Las referencias se calculan con los factores disponibles de la carga actual; pueden desaparecer tras retirar una línea de la carga ERP. El historial previo de recogida mantiene los factores registrados en los eventos.

## Menú

Principales: Control despachos, Pedidos por despachar, Planificar pedidos, Mis pendientes, Salidas por confirmar, Guías confirmadas. Agendas, Indicadores e historial, Operaciones adicionales y Configuración reúnen las funciones de soporte. El preparador ve únicamente Mis pendientes dentro del menú Despachos; los permisos de otros módulos no se cambian. Acciones excepcionales de cierre y recuperación se mantienen en la pestaña Otras acciones de la planificación.

## Prueba en Odoo

1. Autorizar dos usuarios internos activos en una bodega, uno sin perfil Preparador; abrir el mapa como administrador Despachos. Seleccionar sector y usuario, guardar y comprobar el rol básico y acceso a su cola; comprobar que no recibe permisos sobre bodegas no autorizadas.
2. Sincronizar y abrir un SKU con factores conocidos. Verificar las equivalencias pendientes y el total propuesto en Cantidad a preparar. Por ejemplo 179,28 con factores 57,6 / 1,44 / 0,36 = 3 pallets + 4 cajas + 2 placas.
3. Agregar tarea para una fracción y comprobar cantidades y saldo restante. Publicar, recoger, consolidar y crear salida parcial. Verificar que el desglose corresponde únicamente a esa salida.
4. Probar producto sin factores y otro serializado; comprobar entrada directa y escaneo respectivamente.

Validación local: 201 pruebas aisladas, 58 Python y 18 XML comprobados por script estático, JavaScript analizado por Node. No se ejecutó el registro de Odoo 18, ni se probó contra la base de datos de producción. POST definitivos permanecen pendientes.
