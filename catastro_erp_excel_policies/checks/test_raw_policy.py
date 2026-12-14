"""Tests de lógica del importador real sin requerir una instalación Odoo.
Se extraen funciones y métodos de su AST; el catálogo se simula explícitamente.
"""
import ast
from collections import defaultdict
from pathlib import Path
from types import SimpleNamespace
import html
import math
import re
import unicodedata
import unittest
import importlib.util
import io
import zipfile

ROOT = Path(__file__).resolve().parents[1]
source = ast.parse((ROOT / 'wizard/import_wizard.py').read_text())
class ValidationError(Exception):
    pass

ns = dict(globals())
funcs = [n for n in source.body if (isinstance(n, ast.FunctionDef) or
         isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'HEADERS' for t in n.targets))]
cls = next(n for n in source.body if isinstance(n, ast.ClassDef))
methods = [n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name in (
    '_resolve_skus', '_is_policy_replace', '_is_group_policy', '_omitted_preview', '_validated')]
exec(compile(ast.Module(body=funcs + methods, type_ignores=[]), '<import_wizard.py>', 'exec'), ns)
parse = ns['_parse_rows']

def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'wizard' / (name + '.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod
plan = load('policy_plan')
reader = load('xlsx_reader')

class Catalog:
    def __init__(self, codes):
        self.products = [SimpleNamespace(id=i, default_code=code) for i, code in enumerate(codes, 1)]
    def with_company(self, company):
        return self
    def search(self, domain):
        return [p for p in self.products if p.default_code in domain[0][2]]

class EmptyPrograms(list):
    def with_context(self, **kwargs): return self
    def search(self, domain): return self
    def filtered(self, predicate): return self

class Wizard:
    import_kind = 'policy'
    policy_flow = 'group'
    group_operation = 'replace'
    allow_empty_policy = False
    campaign_key = 'SUR'
    update_mode = 'replace'
    _resolve_skus = ns['_resolve_skus']
    _is_policy_replace = ns['_is_policy_replace']
    _is_group_policy = ns['_is_group_policy']
    _omitted_preview = ns['_omitted_preview']
    _validated = ns['_validated']
    def __init__(self, codes):
        self.company_id = SimpleNamespace(id=1)
        self.env = {'product.product': Catalog(codes), 'loyalty.program': EmptyPrograms()}
    def _check_context(self, rows):
        pass

class RawPolicyTest(unittest.TestCase):
    def test_raw_percentages(self):
        bad = ['', '0', '-5', '101', 'N/A', '#DIV/0!', 'nan', 'inf', '0.00000001', '1%5', '15%%']
        matrix = [['SKU','descuento_pct','precio_fijo','cantidad_minima']]+[
            ['B%d'%i, val, '', ''] for i,val in enumerate(bad)]+[
            ['A','15%', 'no aplica', 'texto'], ['C','2,5', '', ''], ['', '10', '', '']]
        omitted = []
        rows = parse(matrix,'policy',omitted)
        self.assertEqual([(r['sku'],r['discount']) for r in rows],[('A',15),('C',2.5)])
        self.assertEqual(len(omitted),len(bad)+1)

    def test_unknown_repeated_and_valid_rows_replace(self):
        omitted=[]
        rows=parse([['SKU','descuento_pct'],['A','15'],['B','0'],['Z','5'],['Z','8'],['D','8']], 'policy', omitted)
        valid=Wizard(['A','B','C','D'])._resolve_skus(rows,omitted)
        incoming={r['product'].id:r['discount'] for r in valid}
        previous={1:10,2:20,3:5}; other_group={1:30,2:10}
        self.assertEqual(plan.plan_products(previous,incoming,'replace'),{1:15,4:8})
        self.assertEqual(plan.plan_products(previous,incoming,'update'),{1:15,2:20,3:5,4:8})
        self.assertEqual(other_group,{1:30,2:10})
        self.assertEqual(len(omitted),3)

    def test_duplicate_valid_blocks_and_ambiguous_blocks(self):
        for matrix,codes in [([['A','10'],['A','12']],['A']),([['A','10']],['A','A'])]:
            omitted=[]
            rows=parse([['SKU','descuento_pct']]+matrix,'policy',omitted)
            with self.assertRaises(ValidationError): Wizard(codes)._resolve_skus(rows,omitted)

    def test_empty_guard(self):
        wizard=Wizard(['A'])
        wizard._load_rows=lambda: ([],b'file',[(2,'A','invalid')])
        with self.assertRaises(ValidationError): wizard._validated()
        wizard.allow_empty_policy=True
        wizard.group_operation='update'
        with self.assertRaises(ValidationError): wizard._validated()
        wizard.group_operation='replace'
        self.assertEqual(wizard._validated(), ([], b'file', [(2,'A','invalid')]))
        self.assertEqual(plan.plan_products({1:10},{},'replace'),{})

    def test_structural_and_other_imports_strict(self):
        with self.assertRaises(ValueError): parse([['SKU'],['A']],'policy',[])
        with self.assertRaises(ValueError): parse([['SKU','descuento_pct'],['A','0']],'reward')
        with self.assertRaises(ValidationError):
            w=Wizard([]); w.import_kind='rule'; w._resolve_skus([{'sku':'Z','row':2}])
        self.assertEqual(parse([['SKU','precio_fijo'],['A','3']],'pricelist')[0]['fixed'],3)

    def test_physical_row_numbers(self):
        N=reader.N.strip('{}'); R=reader.REL.strip('{}'); P=reader.P.strip('{}')
        b=io.BytesIO()
        with zipfile.ZipFile(b,'w') as z:
            z.writestr('xl/workbook.xml',f'<workbook xmlns="{N}" xmlns:r="{R}"><sheets><sheet r:id="r1"/></sheets></workbook>')
            z.writestr('xl/_rels/workbook.xml.rels',f'<Relationships xmlns="{P}"><Relationship Id="r1" Target="worksheets/sheet1.xml"/></Relationships>')
            z.writestr('xl/worksheets/sheet1.xml',f'<worksheet xmlns="{N}"><sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>SKU</t></is></c><c r="B1" t="inlineStr"><is><t>descuento_pct</t></is></c></row><row r="8"><c r="A8" t="inlineStr"><is><t>A</t></is></c><c r="B8"><v>0</v></c></row></sheetData></worksheet>')
        nums=[]; matrix=reader.read_first_sheet(b.getvalue(),row_numbers=nums); omitted=[]
        self.assertEqual(parse(matrix,'policy',omitted,nums),[])
        self.assertEqual(omitted[0][0],8)

    def test_preview_escapes_and_warns(self):
        w=Wizard([])
        text=w._omitted_preview([],[(2,'<sku>','<error>')])
        self.assertIn('&lt;sku&gt;',text)
        self.assertIn('TODOS',text)
        self.assertNotIn('<error>',text)

if __name__=='__main__': unittest.main()
