import base64
import hashlib
import logging
from odoo import fields, models
from odoo.exceptions import UserError, AccessError
from .parser import parse, SPEC, MONEY, ImportErrorRdep

_logger = logging.getLogger(__name__)

class RdepImport(models.TransientModel):
    _name = 'radis.rdep.import'
    _description = 'Importar datos RADIS RDEP'
    period_id = fields.Many2one('radis.rdep.period',required=True)
    file = fields.Binary('Archivo XLSX / CSV',required=True,attachment=False)
    filename = fields.Char('Archivo',required=True)
    complete_snapshot = fields.Boolean('Confirmo que el archivo contiene todos los trabajadores del período',default=False)

    def action_import(self):
        self.ensure_one()
        if not self.env.user.has_group('radis_rdep_ec.group_rdep_manager'):
            raise AccessError('Solo los responsables RDEP pueden importar.')
        period = self.period_id
        period.check_access('write')
        if period.company_id not in self.env.companies:
            raise AccessError('La compañía no está habilitada para el usuario.')
        if not self.complete_snapshot:
            raise UserError('Confirme que se trata de una exportación completa, no parcial.')
        # Serializa importaciones del mismo período. Sin commit manual.
        self.env.cr.execute('SELECT id FROM radis_rdep_period WHERE id = %s FOR UPDATE', [period.id])
        period.invalidate_recordset()
        period._check_source()
        try:
            raw = base64.b64decode(self.file,validate=True)
            incoming = parse(raw,self.filename,period.source_company_code,period.year,period.source_ruc)
        except ImportErrorRdep as exc:
            raise UserError(str(exc)) from None
        except Exception:
            _logger.warning('Archivo RDEP no legible; usuario=%s período=%s',self.env.uid,period.id)
            raise UserError('No se pudo leer el archivo. Use XLSX válido o CSV UTF-8 con encabezados originales.') from None
        # Elevación limitada a registros del período autorizado; los usuarios no pueden editar origen por RPC.
        Employee = self.env['radis.rdep.employee'].sudo()
        Complement = self.env['radis.rdep.complement'].sudo()
        old = {e.codigo_persona:e for e in Employee.search([('period_id','=',period.id)])}
        now = fields.Datetime.now()
        created = changed = unchanged = missing = 0
        excluded = {'empresa','ejercicio','ruc','razon_social','version_esquema','codigo_persona'}
        new_vals = []
        for key,data in incoming.items():
            vals = {k:(float(v) if k in MONEY and v is not None else (False if v is None else v)) for k,v in data.items() if k not in excluded}
            vals.update(raw_data=data,missing_values=', '.join(k for k,v in data.items() if v is None),source_missing=False,imported_at=now)
            row = old.get(key)
            if not row:
                vals.update(period_id=period.id,codigo_persona=key)
                new_vals.append(vals)
                created += 1
            elif row.raw_data != data or row.source_missing:
                vals['source_changed'] = True
                row.write(vals)
                row.complement_ids.write({'state':'draft','amounts_confirmed':False,'family_confirmed':False,'utility_confirmed':False,'benefit_dec3_reviewed':False,'benefit_dec4_reviewed':False,'benefit_reserve_reviewed':False})
                changed += 1
            else:
                row.write({'imported_at':now})
                unchanged += 1
        if new_vals:
            Employee.create(new_vals)
        absent = Employee.browse([e.id for key,e in old.items() if key not in incoming])
        missing = len(absent)
        newly_absent = absent.filtered(lambda e:not e.source_missing)
        newly_absent.write({'source_missing':True,'source_changed':True})
        newly_absent.mapped('complement_ids').write({'state':'draft','amounts_confirmed':False,'family_confirmed':False,'utility_confirmed':False,'benefit_dec3_reviewed':False,'benefit_dec4_reviewed':False,'benefit_reserve_reviewed':False})
        all_rows = Employee.search([('period_id','=',period.id)])
        no_comp = all_rows.filtered(lambda e:not e.complement_ids)
        if no_comp:
            Complement.create([{'employee_id':e.id,'family_count':e.cargas_sri_candidatas,'utility_days':e.dias_nomina if 0 <= e.dias_nomina <= 366 else 0,'utility_loads':e.cargas_utilidades_candidatas} for e in no_comp])
        self.env['radis.rdep.sync.log'].sudo().create({'period_id':period.id,'filename':self.filename,'checksum':hashlib.sha256(raw).hexdigest(),'imported_by':self.env.uid,'imported_at':now,'created_count':created,'changed_count':changed,'unchanged_count':unchanged,'missing_count':missing})
        period.sudo().write({'last_import':now,'utility_roster_confirmed':False,'utility_payment_confirmed':False})
        return {'type':'ir.actions.act_window','name':'Período RDEP','res_model':'radis.rdep.period','res_id':period.id,'view_mode':'form','target':'current'}
