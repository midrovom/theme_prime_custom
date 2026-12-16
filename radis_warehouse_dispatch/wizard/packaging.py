from odoo import _
from odoo.exceptions import UserError
from ..models.packaging_logic import conversion, initial_packaging, PACKAGE_FIELDS, FACTOR_FIELDS, number


def factor_values(line):
    p,b,l = line._packaging_factors()
    return {'pack_pallet_factor':p,'pack_box_factor':b,'pack_plate_factor':l}


def initialize(vals,line,quantity):
    """Initialize a newly opened wizard, without overwriting explicit package edits."""
    factors=tuple(line._packaging_factors())
    vals.update(dict(zip(FACTOR_FIELDS,factors)))
    vals.setdefault('quantity',quantity)
    if line.requires_serial:
        vals['quantity_mode']='direct'
    else:
        vals.setdefault('quantity_mode','packages')
        if vals['quantity_mode']=='packages' and not any(k in vals for k in PACKAGE_FIELDS):
            try:
                vals.update(initial_packaging(vals['quantity'],factors))
            except ValueError as exc:
                raise UserError(str(exc)) from None
    return vals


def calculate(wizard, line, verify=False):
    """Recompute on server; the displayed total is never accepted as an input."""
    if wizard.quantity_mode != 'packages':
        return wizard.quantity
    if line.requires_serial:
        raise UserError(_('Los productos serializados se registran por serie, sin conversión de embalajes.'))
    factors = (wizard.pack_pallet_factor,wizard.pack_box_factor,wizard.pack_plate_factor)
    if verify and factors != line._packaging_factors():
        raise UserError(_('Cambió una equivalencia de embalaje. Cierre el asistente y vuelva a abrirlo.'))
    try:
        return float(conversion(wizard.pack_pallets,wizard.pack_boxes,wizard.pack_plates,wizard.pack_extra,factors))
    except ValueError as e:
        raise UserError(str(e)) from None


def preview(wizard, line):
    try:
        n=number(calculate(wizard,line))
        if line.requires_serial and n!=n.to_integral_value():
            raise ValueError('Ingrese una cantidad entera para productos con serie.')
        wizard.pack_total=float(n)
        wizard.pack_error = False
    except (UserError,ValueError) as e:
        wizard.pack_total = 0
        wizard.pack_error = str(e)


def description(wizard):
    if wizard.quantity_mode != 'packages':
        return ''
    return ('Pallets: %s × %s; cajas: %s × %s; placas: %s × %s; cantidad ERP suelta: %s' % (
        wizard.pack_pallets,wizard.pack_pallet_factor,wizard.pack_boxes,wizard.pack_box_factor,
        wizard.pack_plates,wizard.pack_plate_factor,wizard.pack_extra))
