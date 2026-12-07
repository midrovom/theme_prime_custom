def uninstall_hook(env):
    menu = env.ref("conedera_odoo_census.menu_census_root", raise_if_not_found=False)
    if menu and menu.exists() and menu.web_icon == "catastro_custom_icon,static/description/icon.png":
        menu.sudo().write({"web_icon": False})
