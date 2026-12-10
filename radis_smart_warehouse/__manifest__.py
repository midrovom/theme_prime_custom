{
    'name': 'RADIS Smart Warehouse',
    'summary': 'Localizador visual de productos en galpones, sin modificar stock',
    'version': '18.0.1.5.0',
    'category': 'Inventory/Inventory',
    'author': 'RADIS',
    'license': 'LGPL-3',
    'depends': ['web', 'product'],
    'data': ['security/groups.xml', 'security/ir.model.access.csv', 'views/warehouse_views.xml', 'views/product_views.xml'],
    'assets': {'web.assets_backend': ['radis_smart_warehouse/static/src/js/warehouse.js', 'radis_smart_warehouse/static/src/xml/warehouse.xml', 'radis_smart_warehouse/static/src/scss/warehouse.scss']},
    'application': True,
    'installable': True,
}
