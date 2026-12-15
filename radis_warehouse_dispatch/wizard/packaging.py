from odoo import _
from odoo.exceptions import UserError
from ..models.packaging_logic import conversion


def factor_values(line):
    p,b,l = line._packaging_factors()
    return {'pack_pallet_factor':p,'pack_box_factor':b,'pack_plate_factor':l}


def calculate(wizard, line, verify=False):
    """Recompute on server; the displayed total is never accepted as an input."""
    if wizard.quantity_mode != 'packages':
        return wizard.quantity
    if line.unit != 'm2' or line.requires_serial:
        raise UserError(_('La combinación de embalajes solo está disponible para productos no serializados en m².'))
    factors = (wizard.pack_pallet_factor,wizard.pack_box_factor,wizard.pack_plate_factor)
    if verify and factors != line._packaging_factors():
        raise UserError(_('Cambió una equivalencia de embalaje. Cierre el asistente y vuelva a abrirlo.'))
    try:
        return float(conversion(wizard.pack_pallets,wizard.pack_boxes,wizard.pack_plates,wizard.pack_extra,factors))
    except ValueError as e:
        raise UserError(str(e)) from None


def preview(wizard, line):
    try:
        wizard.pack_total = calculate(wizard,line)
        wizard.pack_error = False
    except UserError as e:
        wizard.pack_total = 0
        wizard.pack_error = str(e)


def description(wizard):
    if wizard.quantity_mode != 'packages':
        return ''
    return ('Pallets: %s × %s; cajas: %s × %s; placas: %s × %s; m² sueltos: %s' % (
        wizard.pack_pallets,wizard.pack_pallet_factor,wizard.pack_boxes,wizard.pack_box_factor,
        wizard.pack_plates,wizard.pack_plate_factor,wizard.pack_extra))
