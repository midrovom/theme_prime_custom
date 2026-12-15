"""Flat PHP response: validate the entire snapshot before touching local data."""
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from datetime import date


def code(value, field):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > 120:
        raise ValueError('Código inválido: '+field)
    return value.strip()


def quantity(value):
    if isinstance(value, bool): raise ValueError('Cantidad inválida')
    try:
        n=Decimal(str(value))
        if not n.is_finite() or n<0 or n!=n.quantize(Decimal('0.000001')) or n>2147483647:
            raise ValueError('Cantidad fuera de rango o precisión')
        return n
    except (InvalidOperation, TypeError):
        raise ValueError('Cantidad inválida') from None


def snapshot(response, company):
    if not isinstance(response,dict) or response.get('success') is not True or response.get('carga_completa') is not True:
        raise ValueError('El ERP no confirmó una carga completa')
    rows=response.get('data')
    if not isinstance(rows,list) or type(response.get('total_registros')) is not int or response['total_registros']!=len(rows):
        raise ValueError('Cantidad de registros no coincide')
    grouped=defaultdict(list); seen=set(); heads={}
    for r in rows:
        if not isinstance(r,dict): raise ValueError('Fila inválida')
        # The configured request company is authoritative; ignore the ERP row's empresa.
        kind=code(r.get('tipo_documento'),'tipo_documento')
        if kind!='FA' or r.get('bodega_destino') not in ('',None):
            raise ValueError('Primera fase admite exclusivamente facturas FA')
        key=(kind,code(r.get('documento_id'),'documento_id'),code(r.get('bodega'),'bodega'),'')
        line=code(r.get('linea_id'),'linea_id'); sku=code(r.get('sku'),'sku')
        if (*key,line) in seen: raise ValueError('Línea duplicada: '+line)
        seen.add((*key,line))
        sold,sent,pending=[quantity(r.get(k)) for k in ('cantidad_documento','cantidad_despachada','cantidad_pendiente')]
        if pending<=0 or sent+pending!=sold: raise ValueError('Saldo inconsistente: '+line)
        if r.get('requiere_serie') is not None and type(r['requiere_serie']) is not bool: raise ValueError('Indicador de serie inválido')
        number=code(r.get('numero_documento'),'numero_documento')
        day=date.fromisoformat(r['fecha']).isoformat()
        header=(number,day,r.get('codigo_cliente'),r.get('identificacion'),r.get('destinatario'),r.get('direccion'),r.get('ciudad'),r.get('clave_documento'),r.get('destino_codigo'))
        if key in heads and heads[key]!=header: raise ValueError('Cabecera inconsistente: '+key[1])
        heads[key]=header
        grouped[key].append(dict(r,empresa=company,documento_id=key[1],bodega=key[2],linea_id=line,sku=sku,numero_documento=number,fecha=day,
            cantidad_documento=float(sold),cantidad_despachada=float(sent),cantidad_pendiente=float(pending)))
    return dict(grouped)


def warehouse_summary(groups, controls):
    """Count grouped documents (not ERP detail rows), by exact control code."""
    counts=defaultdict(int)
    for key in groups:
        counts[key[2]]+=1
    return [(code,count,code in controls) for code,count in sorted(counts.items())]
