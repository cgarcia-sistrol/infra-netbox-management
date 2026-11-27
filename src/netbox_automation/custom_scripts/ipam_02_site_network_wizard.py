"""Asistente de Aprovisionamiento de Red de Sede (SiteNetworkWizard) en NetBox.

Crea de forma atómica y estandarizada la estructura de red para una sede:
- Contenedor /16 (Supernet Container)
- VLAN Group de la sede
- 9 VLANs corporativas estándar (10, 11, 20, 30, 40, 50, 60, 80, 90)
- 9 Prefijos/subredes activos vinculados a sus respectivas VLANs y roles
"""

from typing import Any, Dict, List

try:
    from extras.scripts import (
        Script,
        ObjectVar,
        IntegerVar,
        BooleanVar,
        ChoiceVar,
    )
    from dcim.models import Site
    from ipam.models import Prefix, VLAN, VLANGroup, Role
    from utilities.exceptions import AbortScript
except ImportError:
    from netbox_automation.custom_scripts.base import (
        Script,
        ObjectVar,
        IntegerVar,
        BooleanVar,
        ChoiceVar,
        Site,
        Prefix,
        VLAN,
        VLANGroup,
        Role,
        AbortScript,
    )


# Catálogo estándar idéntico a producción (ADH, ZNF, CPD)
STANDARD_NETWORKS: List[Dict[str, Any]] = [
    {
        "vid": 10,
        "name": "LAN_Datos_Cable",
        "role_slug": "lan-datos-cable",
        "third_octet": 10,
        "mask": "/24",
        "gateway_offset": 254,
        "description": "Puestos de trabajo físicos cableados (802.1X)",
        "alias": "LAN",
    },
    {
        "vid": 11,
        "name": "LAN_WiFi_Corp",
        "role_slug": "lan-wifi-corp",
        "third_octet": 11,
        "mask": "/24",
        "gateway_offset": 254,
        "description": "Portátiles y móviles corporativos (SSID EDISON_NEXT)",
        "alias": "WIFI",
    },
    {
        "vid": 20,
        "name": "LAN_Invitados",
        "role_slug": "lan-invitados",
        "third_octet": 12,
        "mask": "/24",
        "gateway_offset": 254,
        "description": "Wi-Fi de visitas con salida directa DIA",
        "alias": "GUEST",
    },
    {
        "vid": 30,
        "name": "LAN_Impresoras",
        "role_slug": "lan-impresoras",
        "third_octet": 13,
        "mask": "/24",
        "gateway_offset": 254,
        "description": "Impresoras de red multifunción y servidores de impresión",
        "alias": "PRINT",
    },
    {
        "vid": 40,
        "name": "LAN_CCTV_Seguridad",
        "role_slug": "lan-cctv-seguridad",
        "third_octet": 14,
        "mask": "/24",
        "gateway_offset": 254,
        "description": "Cámaras de videovigilancia IP, NVRs y control de accesos",
        "alias": "CCTV",
    },
    {
        "vid": 50,
        "name": "LAN_Restringida_RSTD",
        "role_slug": "lan-restringida-rstd",
        "third_octet": 15,
        "mask": "/24",
        "gateway_offset": 254,
        "description": "Red de comunicaciones restringidas, VoIP y tráfico segregado",
        "alias": "RSTD",
    },
    {
        "vid": 60,
        "name": "LAN_OT_Industrial",
        "role_slug": "lan-ot-industrial",
        "third_octet": 16,
        "mask": "/24",
        "gateway_offset": 254,
        "description": "Autómatas industriales, PLCs, telecontrol y SCADA",
        "alias": "IOT",
    },
    {
        "vid": 80,
        "name": "LAN_Gestion_Infra",
        "role_slug": "lan-gestion-infra",
        "third_octet": 17,
        "mask": "/25",
        "gateway_offset": 126,
        "description": "Gestión interna de firewalls, switches y electrónica",
        "alias": "MGMT",
    },
    {
        "vid": 90,
        "name": "LAN_Servidores",
        "role_slug": "lan-servidores",
        "third_octet": 18,
        "mask": "/24",
        "gateway_offset": 254,
        "description": "Servidores locales de sucursal, NAS y controladores",
        "alias": "SERVER",
    },
]


class SiteNetworkWizard(Script):
    """Asistente de Aprovisionamiento de Red de Sede."""

    class Meta:
        name = "[IPAM] Aprovisionamiento de Red de Sede (Site Network Wizard)"
        description = (
            "Crea de forma atómica el contenedor /16, VLAN Group, VLANs y subredes estándar "
            "corporativas asociadas a una sede siguiendo el estándar de red corporativo."
        )
        commit_default = False

    site = ObjectVar(
        model=Site,
        label="Sede de Destino",
        description="Sede para la cual se aprovisionará la topología y direccionamiento de red.",
    )
    second_octet = IntegerVar(
        min_value=1,
        max_value=254,
        label="Segundo Octeto IPv4 (10.X.0.0/16)",
        description="Segundo octeto numérico asignado a la sede (ejemplo: 155 para Almería, 157 para Alcalá).",
    )
    create_container = BooleanVar(
        default=True,
        label="Crear Contenedor /16",
        description="Crea el prefijo supernet 10.X.0.0/16 con rol 'Supernet Container' y estado 'container'.",
    )
    create_vlan_group = BooleanVar(
        default=True,
        label="Crear VLAN Group",
        description="Crea el VLAN Group local (ej. VLAN-GROUP-DELEGACION-ALMERIA).",
    )
    mgmt_mask = ChoiceVar(
        choices=[
            ("/25", "/25 (Estándar corporativo GW .126)"),
            ("/24", "/24 (Máscara completa GW .254)"),
        ],
        default="/25",
        label="Máscara VLAN 80 (Gestión)",
        description="Formato de máscara para la red de gestión de electrónica.",
    )

    def run(self, data: Dict[str, Any], commit: bool) -> str:
        site = data["site"]
        second_octet = data["second_octet"]
        create_container = data.get("create_container", True)
        create_vlan_group = data.get("create_vlan_group", True)
        mgmt_mask = data.get("mgmt_mask", "/25")

        site_name = getattr(site, "name", str(site))
        site_slug = getattr(site, "slug", str(site).lower().replace(" ", "-"))

        mode_str = "PRODUCCIÓN" if commit else "SIMULACIÓN (DRY-RUN)"
        self.log_info(
            f"Iniciando SiteNetworkWizard en modo [{mode_str}] para sede '{site_name}' "
            f"con prefijo base 10.{second_octet}.0.0/16..."
        )

        supernet_prefix = f"10.{second_octet}.0.0/16"

        # 1. Obtener o validar rol de supernet
        supernet_role = None
        if hasattr(Role, "objects"):
            supernet_role = Role.objects.filter(slug="supernet-container").first()

        # 2. Contenedor Supernet /16
        container_obj = None
        if create_container:
            if hasattr(Prefix, "objects"):
                existing = Prefix.objects.filter(prefix=supernet_prefix).first()
                if existing:
                    self.log_warning(f"El prefijo contenedor {supernet_prefix} ya existe en NetBox (ID: {existing.id}).")
                    container_obj = existing
                elif commit:
                    container_obj = Prefix(
                        prefix=supernet_prefix,
                        status="container",
                        role=supernet_role,
                        site=site if hasattr(site, "id") else None,
                        description=f"Contenedor Sede: {site_name} (Bloque /16)",
                    )
                    container_obj.save()
                    self.log_success(f"Contenedor {supernet_prefix} creado con éxito.")
                else:
                    self.log_info(f"[DRY-RUN] Se crearía contenedor {supernet_prefix} (status=container).")
            else:
                container_obj = Prefix(
                    prefix=supernet_prefix,
                    status="container",
                    role=supernet_role,
                    site=site,
                    description=f"Contenedor Sede: {site_name} (Bloque /16)",
                )
                if commit:
                    container_obj.save()
                    self.log_success(f"Contenedor {supernet_prefix} creado con éxito.")
                else:
                    self.log_info(f"[DRY-RUN] Se crearía contenedor {supernet_prefix}.")

        # 3. VLAN Group
        vlan_group_name = f"VLAN-GROUP-{site_slug.upper()}"
        vlan_group_slug = f"vlan-group-{site_slug}"
        vlan_group_obj = None

        if create_vlan_group:
            if hasattr(VLANGroup, "objects"):
                existing_vg = VLANGroup.objects.filter(slug=vlan_group_slug).first()
                if existing_vg:
                    self.log_warning(f"VLAN Group '{vlan_group_name}' ya existe (ID: {existing_vg.id}).")
                    vlan_group_obj = existing_vg
                elif commit:
                    vlan_group_obj = VLANGroup(
                        name=vlan_group_name,
                        slug=vlan_group_slug,
                        description=f"Dominio L2 local para {site_name} (Bloque 10.{second_octet}.0.0/16)",
                    )
                    if hasattr(vlan_group_obj, "scope"):
                        vlan_group_obj.scope = site
                    vlan_group_obj.save()
                    self.log_success(f"VLAN Group '{vlan_group_name}' creado con éxito.")
                else:
                    self.log_info(f"[DRY-RUN] Se crearía VLAN Group '{vlan_group_name}'.")
            else:
                vlan_group_obj = VLANGroup(
                    name=vlan_group_name,
                    slug=vlan_group_slug,
                    site=site,
                    description=f"Dominio L2 local para {site_name} (Bloque 10.{second_octet}.0.0/16)",
                )
                if commit:
                    vlan_group_obj.save()
                    self.log_success(f"VLAN Group '{vlan_group_name}' creado con éxito.")
                else:
                    self.log_info(f"[DRY-RUN] Se crearía VLAN Group '{vlan_group_name}'.")

        # 4. Crear VLANs y Subredes estándar
        created_vlans = []
        created_subnets = []

        for item in STANDARD_NETWORKS:
            vid = item["vid"]
            role_slug = item["role_slug"]
            third = item["third_octet"]
            mask = mgmt_mask if vid == 80 else item.get("mask", "/24")
            gw_offset = 126 if (vid == 80 and mask == "/25") else 254
            gw_ip = f"10.{second_octet}.{third}.{gw_offset}"
            net_mask_str = "255.255.255.128" if mask == "/25" else "255.255.255.0"
            alias = item.get("alias", "")

            vlan_name = f"{item['name']}_{site_slug.upper()}"
            vlan_desc = f"GW: {gw_ip} | Máscara: {net_mask_str} | Alias: {alias}"

            subnet_prefix = f"10.{second_octet}.{third}.0{mask}"
            subnet_desc = f"Subred {vlan_name} (GW: {gw_ip})"

            # Resolver Role de IPAM
            role_obj = None
            if hasattr(Role, "objects"):
                role_obj = Role.objects.filter(slug=role_slug).first()

            # 4.1 Aprovisionar VLAN
            vlan_obj = None
            if hasattr(VLAN, "objects"):
                vlan_filter = {"vid": vid}
                if vlan_group_obj:
                    vlan_filter["group"] = vlan_group_obj
                else:
                    vlan_filter["site"] = site
                existing_vlan = VLAN.objects.filter(**vlan_filter).first()
                if existing_vlan:
                    self.log_warning(f"VLAN {vid} ({vlan_name}) ya existe.")
                    vlan_obj = existing_vlan
                elif commit:
                    vlan_obj = VLAN(
                        vid=vid,
                        name=vlan_name,
                        group=vlan_group_obj,
                        site=site if hasattr(site, "id") else None,
                        role=role_obj,
                        description=vlan_desc,
                    )
                    vlan_obj.save()
                    self.log_success(f"VLAN {vid} ({vlan_name}) creada.")
                else:
                    self.log_info(f"[DRY-RUN] Se crearía VLAN {vid} ({vlan_name}) [GW: {gw_ip}].")
            else:
                vlan_obj = VLAN(
                    vid=vid,
                    name=vlan_name,
                    site=site,
                    group=vlan_group_obj,
                    role=role_obj,
                    description=vlan_desc,
                )
                if commit:
                    vlan_obj.save()
                    self.log_success(f"VLAN {vid} ({vlan_name}) creada.")
                else:
                    self.log_info(f"[DRY-RUN] Se crearía VLAN {vid} ({vlan_name}).")

            created_vlans.append(vlan_name)

            # 4.2 Aprovisionar Subred/Prefijo
            if hasattr(Prefix, "objects"):
                existing_prefix = Prefix.objects.filter(prefix=subnet_prefix).first()
                if existing_prefix:
                    self.log_warning(f"Subred {subnet_prefix} ya existe en NetBox.")
                elif commit:
                    subnet_obj = Prefix(
                        prefix=subnet_prefix,
                        status="active",
                        site=site if hasattr(site, "id") else None,
                        vlan=vlan_obj,
                        role=role_obj,
                        description=subnet_desc,
                    )
                    subnet_obj.save()
                    self.log_success(f"Subred {subnet_prefix} (VLAN {vid}) creada.")
                else:
                    self.log_info(f"[DRY-RUN] Se crearía subred {subnet_prefix} vinculada a VLAN {vid}.")
            else:
                subnet_obj = Prefix(
                    prefix=subnet_prefix,
                    status="active",
                    site=site,
                    vlan=vlan_obj,
                    role=role_obj,
                    description=subnet_desc,
                )
                if commit:
                    subnet_obj.save()
                    self.log_success(f"Subred {subnet_prefix} (VLAN {vid}) creada.")
                else:
                    self.log_info(f"[DRY-RUN] Se crearía subred {subnet_prefix}.")

            created_subnets.append(subnet_prefix)

        summary_msg = (
            f"Aprovisionamiento completado para '{site_name}' [{mode_str}]: "
            f"Contenedor={supernet_prefix}, VLAN Group={vlan_group_name}, "
            f"VLANs={len(created_vlans)}, Subredes={len(created_subnets)}."
        )
        self.log_info(summary_msg)
        return summary_msg
