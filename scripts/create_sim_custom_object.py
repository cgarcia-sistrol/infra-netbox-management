#!/usr/bin/env python3
"""Script de aprovisionamiento del Custom Object 'Tarjeta SIM' en NetBox."""

import sys
from netbox_core.client import NetBoxClient
from netbox_core.custom_objects import CustomObjectsManager


def main() -> int:
    print("Iniciando aprovisionamiento del objeto 'Tarjeta SIM' en NetBox...")
    client = NetBoxClient()
    manager = CustomObjectsManager(client)

    # 1. Proveedores habituales en circuits.provider
    habitual_providers = [
        {"name": "Telefónica / Movistar", "slug": "telefonica-movistar"},
        {"name": "Vodafone", "slug": "vodafone"},
        {"name": "Orange", "slug": "orange"},
        {"name": "MasOrange", "slug": "masorange"},
        {"name": "Sarenet", "slug": "sarenet"},
    ]
    print("\n--- 1. Proveedores en circuits.provider ---")
    for prov in habitual_providers:
        p = manager.get_or_create_provider(name=prov["name"], slug=prov["slug"])
        print(f"  [OK] Proveedor '{p.get('name')}' (ID: {p.get('id')})")

    # 2. ChoiceSet para Estados de SIM
    print("\n--- 2. ChoiceSet de Estados ---")
    status_choices = [
        ["active", "Activa"],
        ["stock", "En Almacén"],
        ["under_review", "En Revisión"],
        ["suspended", "Suspendida"],
        ["retired", "Baja"],
    ]
    status_cs = manager.get_or_create_choice_set(
        name="sim_status_choices",
        extra_choices=status_choices,
        description="Estados operativos de tarjetas SIM",
    )
    print(f"  [OK] ChoiceSet '{status_cs.get('name')}' (ID: {status_cs.get('id')})")

    # 3. CustomObjectType sim_card
    print("\n--- 3. Custom Object Type 'sim_card' ---")
    cot = manager.get_or_create_custom_object_type(
        name="sim_card",
        verbose_name="Tarjeta SIM",
        verbose_name_plural="Tarjetas SIM",
        slug="sim-cards",
        description="Inventario y gestión de tarjetas SIM asociadas a conectividad móvil y routers 4G",
        display_expression="{{ iccid }}{% if msisdn %} ({{ msisdn }}){% endif %}",
    )
    cot_id = cot.get("id")
    print(f"  [OK] Custom Object Type '{cot.get('name')}' (ID: {cot_id})")

    # 4. Campos del objeto
    print("\n--- 4. Custom Object Type Fields ---")
    fields_spec = [
        {
            "name": "iccid",
            "label": "ICCID",
            "field_type": "text",
            "required": True,
            "unique": True,
            "primary": True,
            "description": "Identificador numérico único de la tarjeta SIM (19-20 dígitos)",
        },
        {
            "name": "msisdn",
            "label": "Número de Teléfono (MSISDN)",
            "field_type": "text",
            "required": False,
            "unique": False,
            "primary": False,
            "description": "Número de abonado de la línea móvil (ej. +34600000000)",
        },
        {
            "name": "operator",
            "label": "Operador",
            "field_type": "object",
            "app_label": "circuits",
            "model": "provider",
            "on_delete_behavior": "set_null",
            "required": False,
            "description": "Proveedor / Operador de telecomunicaciones (circuits.provider)",
        },
        {
            "name": "apn",
            "label": "APN",
            "field_type": "text",
            "required": False,
            "description": "Punto de acceso (Access Point Name)",
        },
        {
            "name": "imsi",
            "label": "IMSI",
            "field_type": "text",
            "required": False,
            "description": "International Mobile Subscriber Identity (opcional)",
        },
        {
            "name": "pin",
            "label": "Código PIN",
            "field_type": "text",
            "required": False,
            "description": "Código PIN de desbloqueo",
        },
        {
            "name": "puk",
            "label": "Código PUK",
            "field_type": "text",
            "required": False,
            "description": "Código PUK de desbloqueo",
        },
        {
            "name": "status",
            "label": "Estado",
            "field_type": "select",
            "choice_set_id": status_cs.get("id"),
            "default": "active",
            "required": True,
            "description": "Estado operativo de la tarjeta SIM",
        },
        {
            "name": "device",
            "label": "Router 4G / Dispositivo",
            "field_type": "object",
            "app_label": "dcim",
            "model": "device",
            "on_delete_behavior": "set_null",
            "related_name": "sim_cards",
            "required": False,
            "description": "Dispositivo o router 4G al que está asociada la SIM",
        },
        {
            "name": "site",
            "label": "Sede",
            "field_type": "object",
            "app_label": "dcim",
            "model": "site",
            "on_delete_behavior": "set_null",
            "related_name": "sim_cards",
            "required": False,
            "description": "Sede / ubicación operativa de la tarjeta SIM",
        },
        {
            "name": "ip_address",
            "label": "IP Pública Fija",
            "field_type": "object",
            "app_label": "ipam",
            "model": "ipaddress",
            "on_delete_behavior": "set_null",
            "related_name": "sim_cards",
            "required": False,
            "description": "Dirección IP fija asociada a la línea 4G en IPAM",
        },
        {
            "name": "freshservice_asset_id",
            "label": "Freshservice Asset ID",
            "field_type": "integer",
            "required": False,
            "unique": True,
            "description": "display_id del Asset de línea/SIM en Freshservice CMDB",
        },
        {
            "name": "tariff",
            "label": "Tarifa / Plan",
            "field_type": "text",
            "required": False,
            "description": "Tarifa o plan de datos contratado con el operador",
        },
        {
            "name": "comments",
            "label": "Observaciones",
            "field_type": "longtext",
            "required": False,
            "description": "Notas técnicas, tarifa o plan de datos",
        },
    ]

    for fspec in fields_spec:
        f = manager.get_or_create_field(
            custom_object_type_id=cot_id,
            name=fspec["name"],
            label=fspec["label"],
            field_type=fspec["field_type"],
            required=fspec.get("required", False),
            unique=fspec.get("unique", False),
            primary=fspec.get("primary", False),
            description=fspec.get("description", ""),
            choice_set_id=fspec.get("choice_set_id"),
            app_label=fspec.get("app_label"),
            model=fspec.get("model"),
            on_delete_behavior=fspec.get("on_delete_behavior"),
            related_name=fspec.get("related_name"),
            default=fspec.get("default"),
        )
        print(f"  [OK] Campo '{f.get('name')}' ({f.get('type')}) ID: {f.get('id')}")

    # 5. Verificación de endpoints
    print("\n--- 5. Verificación de Endpoint de SIMs ---")
    endpoint_test = client.get("plugins/custom-objects/sim-cards")
    print(f"  [OK] Endpoint '/api/plugins/custom-objects/sim-cards/' responde HTTP 200 (Total actual: {endpoint_test.get('count', 0)})")

    # 6. Test de CRUD puntual (Crear, Validar, Eliminar)
    print("\n--- 6. Test de Instancia Temporal ---")
    test_payload = {
        "iccid": "8934000000000000001",
        "msisdn": "+34600112233",
        "status": "stock",
        "comments": "SIM de prueba para validación de aprovisionamiento",
    }
    test_sim = client.post("plugins/custom-objects/sim-cards", test_payload)
    test_sim_id = test_sim.get("id")
    print(f"  [OK] SIM de prueba creada con éxito (ID: {test_sim_id}, ICCID: {test_sim.get('iccid')})")

    client.delete("plugins/custom-objects/sim-cards", test_sim_id)
    print(f"  [OK] SIM de prueba eliminada limpiamente.")

    print("\n¡Aprovisionamiento de 'Tarjeta SIM' completado con éxito!")
    return 0


if __name__ == "__main__":
    sys.exit(main())
