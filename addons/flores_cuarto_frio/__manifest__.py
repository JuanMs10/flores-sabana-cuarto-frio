{
    "name": "Flores de la Sabana - Cuarto Frío",
    "version": "18.0.1.0.0",
    "summary": "Corte vertical API REST y registro de cajas en cuarto frío",
    "category": "Operations",
    "author": "Flores de la Sabana",
    "depends": ["base", "web"],
    "data": [
        "security/ir.model.access.csv",
        "views/cuarto_frio_templates.xml",
    ],
    "post_init_hook": "post_init_hook",
    "installable": True,
    "application": False,
    "license": "LGPL-3",
}
