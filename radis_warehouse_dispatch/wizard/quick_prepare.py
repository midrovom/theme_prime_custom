"""One modal: date and (for a single document) quantities by packaging."""
from odoo import api, fields, models, _
from odoo.exceptions import UserError
from ..models.config import SUP, require
from ..models.planning import amount, company_lock
from ..models.workflow import local_today
from ..models.packaging_logic import compact_quantity, decompose, conversion
from .operations import open_wizard

PRIORITIES=[('0','Normal'),('1','Alta'),('2','Urgente')]

class QuickPrepare(models.TransientModel):
    _name='radis.pick.quick.prepare'
    _description='Enviar a preparar'
    document_ids=fields.Many2many('radis.dispatch.pending.document',required=True,readonly=True)
    document_count=fields.Integer(readonly=True)
    mode=fields.Selection([('bulk','Completo'),('partial','Por producto')],required=True,readonly=True)
    document_label=fields.Char(readonly=True)
    task_date=fields.Date('Fecha de preparación',required=True,default=lambda self:local_today())
    task_priority=fields.Selection(PRIORITIES,string='Prioridad',required=True,default='0')
    line_ids=fields.One2many('radis.pick.quick.prepare.line','wizard_id',string='Productos')
    has_pallet=fields.Boolean(compute='_columns')
    has_box=fields.Boolean(compute='_columns')
    has_plate=fields.Boolean(compute='_columns')
    has_available=fields.Boolean(compute='_columns')
    has_plan=fields.Boolean(readonly=True)
    replaces_draft=fields.Boolean(readonly=True)
    done=fields.Boolean(readonly=True,copy=False)
    result=fields.Text(readonly=True)
    result_warning=fields.Boolean(readonly=True)

    @api.depends('line_ids.pack_pallet_factor','line_ids.pack_box_factor','line_ids.pack_plate_factor','line_ids.available')
    def _columns(self):
        for w in self:
            w.has_pallet=any(w.line_ids.mapped('pack_pallet_factor'))
            w.has_box=any(w.line_ids.mapped('pack_box_factor'))
            w.has_plate=any(w.line_ids.mapped('pack_plate_factor'))
            w.has_available=any(w.line_ids.mapped('available'))

    @api.model
    def _open_for_documents(self, docs, partial=False):
        require(self.env,SUP)
        if not docs or (partial and len(docs)!=1):
            raise UserError(_('Seleccione los documentos a preparar.'))
        for d in docs: d._quick_guard()
        vals={'document_ids':[fields.Command.set(docs.ids)],'document_count':len(docs),'mode':'partial' if partial else 'bulk'}
        if partial:
            doc=docs[0]
            order, rows=doc._quick_snapshot()
            vals['has_plan']=bool(order)
            vals['replaces_draft']=bool(order and order.state=='draft' and any(order.task_ids.mapped('assigned')))
            selectable=sum(r['free']>0 for r in rows.values())
            vals['document_label']='%s · %s' % (doc.document_number,doc.customer or '')
            entries=[]
            for key,r in rows.items():
                f=r['factors']
                counts=decompose(r['free'],f)
                entries.append(fields.Command.create(dict(line_key=key,sku=r['sku'],description=r['descripcion'],
                    unit=r['unidad'],requires_serial=r['requiere_serie'],pending=r['cantidad_pendiente'],covered=r['covered'],
                    available=r['free'],include=r['free']>0 and selectable==1,pack_pallet_factor=f[0],pack_box_factor=f[1],pack_plate_factor=f[2],
                    pack_pallets=float(counts[0]),pack_boxes=float(counts[1]),pack_plates=float(counts[2]),pack_extra=float(counts[3]))))
            vals['line_ids']=entries
        return open_wizard(self.create(vals))

    def _selection(self, select):
        self.ensure_one(); require(self.env,SUP); self.check_access('write')
        if self.done or self.mode!='partial':
            raise UserError(_('Este asistente ya no es editable.'))
        for doc in self.document_ids: doc._quick_guard()
        self.line_ids.write({'include':False})
        if select:
            self.line_ids.filtered(lambda r:r.available>0).write({'include':True})
        return open_wizard(self)

    def action_select_all(self):
        return self._selection(True)

    def action_select_none(self):
        return self._selection(False)

    def action_view_plan(self):
        self.ensure_one(); require(self.env,SUP); self.check_access('read')
        if len(self.document_ids)!=1:
            raise UserError(_('Seleccione un documento.'))
        return self.document_ids.action_open_preparation()

    def action_send(self):
        self.ensure_one(); require(self.env,SUP); self.check_access('write')
        # Same mutex as all other preparation creation / splitting operations.
        company_lock(self.env,self.env.company)
        self.invalidate_recordset(['done','document_ids','line_ids'])
        if self.done:
            return {'type':'ir.actions.act_window_close'}
        docs=self.document_ids.exists()
        if len(docs)!=self.document_count or not docs:
            raise UserError(_('Cambió la selección. Vuelva a seleccionar los documentos.'))
        for doc in docs: doc._quick_guard()
        if not self.task_date or self.task_date<local_today():
            raise UserError(_('Seleccione hoy o una fecha futura.'))
        if self.mode=='partial':
            if len(docs)!=1: raise UserError(_('Seleccione un único documento.'))
            selected=self.line_ids.filtered('include')
            if len(selected)!=len(set(selected.mapped('line_key'))):
                raise UserError(_('Hay productos duplicados.'))
            chosen={}
            for row in selected:
                n=row._entry()
                if n:
                    chosen[row.line_key]={'quantity':n,'identity':(row.sku,row.unit,row.requires_serial),
                        'factors':row._factors()}
            if not chosen:
                raise UserError(_('Marque al menos un producto con cantidad a preparar mayor a cero.'))
            tasks,unassigned=docs._quick_send(self.task_date,self.task_priority,chosen)
            completed=int(bool(tasks)); skipped=[]; errors=[]; responsible_review=[docs.document_number] if unassigned else []
        elif self.mode=='bulk':
            completed=tasks=unassigned=0; skipped=[]; errors=[]; responsible_review=[]
            for doc in docs.sorted(lambda d:(d.control_id.id,d.document_date,d.id)):
                try:
                    with self.env.cr.savepoint():
                        n,u=doc._quick_send(self.task_date,self.task_priority)
                    unassigned+=u
                    if u: responsible_review.append(doc.document_number)
                    if n:
                        completed+=1; tasks+=n
                    elif not u:
                        skipped.append(doc.document_number)
                except UserError as exc:
                    errors.append('%s: %s' % (doc.document_number,str(exc)))
        else:
            raise UserError(_('Operación inválida.'))
        msg=_('%s documento(s) enviado(s) a preparación · %s tarea(s).') % (completed,tasks)
        if unassigned:
            msg+='\n'+_('%s tarea(s) requieren responsable elegible: %s. Revise Preparaciones en curso.') % (unassigned,', '.join(responsible_review))
        if skipped:
            msg+='\n'+_('Ya programados, sin saldo nuevo: %s') % ', '.join(skipped)
        if errors:
            msg+='\n'+_('Documentos no enviados:')+'\n'+'\n'.join(errors)
        warning=bool(skipped or errors or unassigned)
        self.write({'done':True,'result':msg,'result_warning':warning})
        if warning:
            return open_wizard(self)
        return {'type':'ir.actions.client','tag':'display_notification','params':{
            'title':_('Preparación programada'),'message':msg,'type':'success',
            'next':{'type':'ir.actions.act_window_close'}}}

class QuickPrepareLine(models.TransientModel):
    _name='radis.pick.quick.prepare.line'
    _description='Producto a enviar a preparación'
    wizard_id=fields.Many2one('radis.pick.quick.prepare',required=True,ondelete='cascade')
    line_key=fields.Char(required=True,readonly=True)
    sku=fields.Char(readonly=True)
    description=fields.Char('Producto',readonly=True)
    unit=fields.Char(readonly=True)
    requires_serial=fields.Boolean(readonly=True)
    pending=fields.Float(readonly=True,digits=(18,6))
    covered=fields.Float(readonly=True,digits=(18,6))
    available=fields.Float(readonly=True,digits=(18,6))
    include=fields.Boolean('Enviar',default=True)
    pack_pallet_factor=fields.Float(readonly=True,digits=(18,6))
    pack_box_factor=fields.Float(readonly=True,digits=(18,6))
    pack_plate_factor=fields.Float(readonly=True,digits=(18,6))
    pack_pallets=fields.Float('Pallets',digits=(18,6))
    pack_boxes=fields.Float('Cajas',digits=(18,6))
    pack_plates=fields.Float('Placas',digits=(18,6))
    pack_extra=fields.Float('Sueltas / unidad base',digits=(18,6))
    pending_summary=fields.Char('Pendiente ERP',compute='_preview')
    covered_summary=fields.Char('Ya comprometido',compute='_preview')
    available_summary=fields.Char('Por enviar',compute='_preview')
    entry_summary=fields.Char('A preparar',compute='_preview')
    after_summary=fields.Char('Queda por enviar',compute='_preview')
    entry_error=fields.Char(compute='_preview')

    def _factors(self):
        return (self.pack_pallet_factor,self.pack_box_factor,self.pack_plate_factor)

    def _entry(self):
        self.ensure_one()
        if not self.include: return 0
        try:
            qty=float(conversion(self.pack_pallets,self.pack_boxes,self.pack_plates,self.pack_extra,self._factors()))
            return amount(qty,self.unit,self.requires_serial)
        except ValueError as exc:
            raise UserError(str(exc)) from None

    @api.depends('include','pack_pallets','pack_boxes','pack_plates','pack_extra','pack_pallet_factor','pack_box_factor',
                 'pack_plate_factor','pending','covered','available','unit','requires_serial')
    def _preview(self):
        for row in self:
            f=row._factors()
            row.pending_summary=compact_quantity(row.pending,f,row.unit)
            row.covered_summary=compact_quantity(row.covered,f,row.unit)
            row.available_summary=compact_quantity(row.available,f,row.unit)
            row.entry_error=False
            row.entry_summary=row.after_summary=False
            try:
                n=row._entry()
                row.entry_summary=compact_quantity(n,f,row.unit,counts=(row.pack_pallets,row.pack_boxes,row.pack_plates,row.pack_extra) if row.include else None)
                if n>row.available:
                    raise UserError(_('Supera lo disponible.'))
                row.after_summary=compact_quantity(round(row.available-n,6),f,row.unit)
            except (UserError,ValueError) as exc:
                row.entry_error=str(exc)
                row.entry_summary=(row.entry_summary or _('Cantidad inválida'))+' · '+row.entry_error
