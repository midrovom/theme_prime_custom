# R1.23 — Localidades de emisión de guías (GET)

Versión inicial Odoo 18: 18.0.1.23.0. Base: R1.22.1. Para la tolerancia de formatos opcionales desde R1.23.1 consulte R1_23_1_FIX_LOCALIDADES.md. 
**Contrato propuesto, no verificado contra un servicio RADIS real.** El servicio debe construirse o adaptarse de acuerdo con la estructura real del ERP. No se requieren credenciales nuevas dentro del módulo de despachos.

## 1. Servicio de consulta de RADIS

Método GET; nombre por defecto en API Administrator: `getlocalidades`.

Ruta sugerida con la misma estructura de pendientes:
`/inventory_odoo/consulta_odoo/getlocalidades/{empresa}`

La empresa se obtiene de `res.company.company_registry`; por ejemplo, si es `2`, la ruta termina en `/getlocalidades/2`.

El ERP debe consultar las localidades **habilitadas para emitir guías de remisión de esa empresa**, no el catálogo de destinos de los clientes. El código debe ser estable, único dentro de la empresa solicitada y enviado como texto para preservar ceros. Si la consulta no es completa, debe devolver un error o `carga_completa:false`; no devolver una carga vacía exitosa cuando exista un error.

Ejemplo de respuesta ficticia:

```json
{
  "success": true,
  "carga_completa": true,
  "total_registros": 2,
  "data": [
    {
      "codigo": "001",
      "nombre": "Centro de distribución",
      "direccion": "Dirección de origen del establecimiento",
      "establecimiento": "001",
      "punto_emision": "005",
      "ambiente": "2",
      "activo": true
    },
    {
      "codigo": "002",
      "nombre": "Bodega secundaria",
      "direccion": "Dirección de origen de la bodega",
      "establecimiento": "002",
      "punto_emision": "001",
      "ambiente": "2",
      "activo": true
    }
  ]
}
```

Campos:

- `success`, `carga_completa`: booleanos verdaderos para una carga válida.
- `total_registros`: entero, debe coincidir exactamente con el número de filas de `data`.
- `codigo`, `nombre`: texto obligatorio. Código máximo 80, nombre máximo 250.
- `direccion`: texto opcional, recomendado para precargar la dirección de origen. De no existir, el coordinador registra la dirección.
- `establecimiento`, `punto_emision`: texto opcional de 3 dígitos; únicamente informativo.
- `ambiente`: opcional, `"1"` pruebas, `"2"` producción.
- `activo`: booleano opcional, por defecto verdadero. También se admite que el ERP devuelva únicamente localidades activas.
- No se requiere RUC, razón social, ni último secuencial en el catálogo; no se utilizan datos de numeración devueltos por GET para emitir una guía.
- El ámbito del catálogo corresponde a la compañía de la petición, no a un campo empresa de la respuesta. La validación definitiva del emisor se realiza por separado, al confirmar.

El servicio es solo lectura y no debe reservar números, emitir documentos ni actualizar existencias.

## 2. API Administrator

Crear **un GET activo por compañía**:

| Parámetro | Valor |
|---|---|
| Nombre | getlocalidades |
| Tipo | get |
| Estado | A |
| Empresa | La compañía Odoo correspondiente |
| URL base | La misma utilizada por getdocumentospendientes |
| End Point | inventory_odoo/consulta_odoo/getlocalidades/{empresa} |
| Usuario / contraseña | Los correspondientes a la conexión RADIS |

Se usa el mismo esquema de autenticación/encabezados de `getdocumentospendientes`: `version`, `framework`, `userid`, `password`, `deviceid`, `sessionid`. No compartir secretos en el chat. Se admite un nombre GET configurable en Conexión ERP y una ruta con `{empresa}`; también se admite que el End Point para getlocalidades ya termine con el código exacto de la empresa. No se siguen redirecciones.

## 3. Odoo

Despachos → Configuración → Conexión ERP, sección Localidades de emisión GET.
- Sincronizar localidades: carga completa manual, sin activar POST.
- Ver localidades: comprensión de código, nombre, origen, establecimiento/punto y estado. Catálogo de solo lectura para usuarios.
- Sincronización automática: opcional por empresa, cada 60 minutos (deshabilitada por defecto).
- Se actualizan filas por empresa y código, sin duplicados. Las retiradas pasan a inactivas. Una carga inválida no reemplaza la última carga correcta. Un resultado vacío completo sí desactiva las localidades de esa empresa.
- Supervisor: en Transporte y programación de guías, seleccionar localidad de emisión por código/nombre, o pulsar Actualizar localidades ERP. Si se informó dirección, se precarga automáticamente y se mantiene editable como dirección real de salida.
- Se recupera el código de localidad previamente programado. Una localidad retirada obliga a seleccionar una vigente. Antes de una primera carga se conserva el ingreso manual anterior, para no bloquear preparaciones ya operativas.
- La operación de guardar transporte o planificar sigue siendo local, sin POST. Al confirmar guía, Odoo consulta `guias/ultima`, valida RUC/emisor/establecimiento/punto/ambiente/código en el contrato definitivo, reserva un secuencial idempotente y ejecuta el flujo de confirmación existente. No se modifica el cálculo de claves, reservas o guías ya emitidas.

## 4. Pruebas reales pendientes

1. Configurar el GET y llamar con una empresa de prueba. Verificar JSON con datos y caso de error.
2. Sincronizar dos veces; la cantidad de localidades no debe duplicarse.
3. Retirar una localidad y sincronizar; no debe poder seleccionarse en una nueva salida.
4. Probar con dos compañías y códigos iguales, verificando aislamiento.
5. Abrir un despacho individual y un lote. Elegir localidad, verificar dirección, guardar transporte sin habilitar POST. Volver a abrir el despacho y comprobar selección persistente.
6. Si no existe una carga válida, comprobar la ruta manual anterior; si existe una carga exitosa vacía, no permitir código desconocido.
7. Simular fallo de GET y verificar conservación de la última carga.
8. Confirmar una salida únicamente en ambiente de prueba una vez implementados los POST definitivos.

Validación local: 333 pruebas automatizadas Python (incluidos nuevos casos de contrato, autenticación GET, aislamiento, configuración y selección) y 7 pruebas JavaScript, validación estática de manifiesto, XML, ACL y referencias. No hay acceso a un servidor ERP/Odoo real desde este entorno para validar la respuesta efectiva.
