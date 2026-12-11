{
    'name': 'RADIS Warehouse - Despachos',
    'summary': 'Planificación y picking por sectores, consolidación y Logística',
    'version': '18.0.1.3.1',
    'category': 'Inventory/Inventory',
    'author': 'RADIS',
    'license': 'LGPL-3',
    'depends': ['radis_smart_warehouse', 'logistica_transcash', 'transcash_guias_api', 'web'],
    'data': ['security/groups.xml', 'security/ir.model.access.csv', 'security/rules.xml',
             'data/sequence.xml', 'views/config.xml', 'views/dispatch.xml', 'views/wizards.xml',
             'views/logistics_link.xml', 'report/guide.xml', 'data/cron.xml', 'views/menu.xml', 'views/planning.xml'],
    'application': False,
    'installable': True,
}
