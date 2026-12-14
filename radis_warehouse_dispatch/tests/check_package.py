"""Static smoke checks; does not replace installation in Odoo."""
import ast
import csv
import pathlib
import re
import xml.etree.ElementTree as ET

root=pathlib.Path(__file__).resolve().parents[1]
manifest=ast.literal_eval((root/'__manifest__.py').read_text())
assert manifest['version'].startswith('18.0.')
assert 'radis_smart_warehouse' in manifest['depends']
ids=set(); refs=[]; models=set(); methods=set()
for file in root.rglob('*.py'):
    tree=ast.parse(file.read_text(),filename=str(file))
    compile(tree,str(file),'exec')
    for node in ast.walk(tree):
        if isinstance(node,ast.FunctionDef): methods.add(node.name)
        if isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='_name' for t in node.targets) and isinstance(node.value,ast.Constant): models.add('model_'+node.value.value.replace('.','_'))
for file in manifest['data']:
    p=root/file
    assert p.is_file(),file
    if p.suffix=='.xml':
        for node in ET.parse(p).iter():
            if node.get('id'):
                assert node.get('id') not in ids,node.get('id')
                ids.add(node.get('id'))
            for key in ('ref','parent','action'):
                if node.get(key): refs.append((file,node.get(key)))
            for ref in re.findall(r"ref\(['\"]([^'\"]+)['\"]\)",node.get('eval','')): refs.append((file,ref))
            if node.tag=='button' and node.get('type') and node.get('type')!='edit' and not node.get('special'):
                assert node.get('name'), (file, 'Button must have a name', node.get('type'), node.get('string'))
            if node.tag=='button' and node.get('type')=='object': assert node.get('name') in methods,(file,node.get('name'))
for f,ref in refs:
    if '.' not in ref: assert ref in ids or ref in models,(f,ref)
with (root/'security/ir.model.access.csv').open() as f:
    for row in csv.DictReader(f):
        assert row['model_id:id'] in models or row['model_id:id'].startswith('transcash_guias_api.model_tc_'),row
        assert row['group_id:id'] in ids,row
print(f'OK: {len(list(root.rglob("*.py")))} archivos Python, {len(list(root.rglob("*.xml")))} XML, {len(ids)} identificadores y referencias, ACL y botones.')
