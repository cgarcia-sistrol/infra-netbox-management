"""Reconciliación idempotente de Sites de NetBox con Locations de Freshservice."""

from dataclasses import dataclass, field
import re
import unicodedata
from typing import Any, Dict, List, Optional, Set

CF_NAME = "freshservice_location_id"
CF_SYNC_NAME = "sync_with_freshservice"
DEFAULT_IGNORED_LOCATION_IDS: Set[int] = {
    53000219539,  # Oficina Barcelona - Central
    53000219526,  # Oficina Madrid - Dr Esquerdo
    53000219543,  # Oficina Madrid - Velázquez
    53000219549,  # Tesiin
}


def normalize_name(name: str) -> str:
    """Normaliza nombres para comparación case-insensitive sin espacios extremos."""
    return name.strip().casefold()


def slugify_kebab(name: str) -> str:
    """Convierte un nombre a slug kebab-case ASCII seguro para NetBox."""
    normalized = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", normalized.lower()).strip("-")
    return slug or "site"


def unique_slug(base_slug: str, existing_slugs: Set[str]) -> str:
    """Devuelve un slug único añadiendo sufijo numérico si ya existe."""
    if base_slug not in existing_slugs:
        return base_slug
    suffix = 2
    while f"{base_slug}-{suffix}" in existing_slugs:
        suffix += 1
    return f"{base_slug}-{suffix}"


def is_root_agency(loc: Dict[str, Any], parent_ids: Set[int]) -> bool:
    """True si la Location es una agencia raíz (parent_location_id=None y con hijos)."""
    return loc.get("parent_location_id") is None and int(loc["id"]) in parent_ids


def resolve_region_name(
    loc: Dict[str, Any], fs_by_id: Dict[int, Dict[str, Any]]
) -> Optional[str]:
    """Sube por parent_location_id hasta el ancestro raíz y elimina sufijo ' Agency'."""
    visited: Set[int] = set()
    current = loc
    while current.get("parent_location_id") is not None:
        parent_id = int(current["parent_location_id"])
        if parent_id in visited or parent_id not in fs_by_id:
            break
        visited.add(parent_id)
        current = fs_by_id[parent_id]

    if current["id"] == loc["id"]:
        return None
    root_name = str(current.get("name", "")).strip()
    if root_name.lower().endswith(" agency"):
        return root_name[: -len(" agency")].strip()
    return root_name or None


@dataclass
class SyncReport:
    """Resumen estructurado de la reconciliación."""

    dry_run: bool
    cf_created: bool = False
    sync_cf_created: bool = False
    linked: List[Dict[str, Any]] = field(default_factory=list)
    renamed_in_netbox: List[Dict[str, Any]] = field(default_factory=list)
    imported_to_netbox: List[Dict[str, Any]] = field(default_factory=list)
    created_in_freshservice: List[Dict[str, Any]] = field(default_factory=list)
    sync_flags_updated: List[Dict[str, Any]] = field(default_factory=list)
    unchanged: List[Dict[str, Any]] = field(default_factory=list)
    collisions: List[Dict[str, Any]] = field(default_factory=list)
    unmatched_netbox_sites: List[Dict[str, Any]] = field(default_factory=list)
    missing_in_freshservice: List[Dict[str, Any]] = field(default_factory=list)
    unmatched_freshservice_locations: List[Dict[str, Any]] = field(default_factory=list)
    skipped_freshservice_locations: List[Dict[str, Any]] = field(default_factory=list)


def ensure_freshservice_location_cf(
    nb_client: Any, dry_run: bool = False
) -> bool:
    """Asegura la existencia del Custom Field freshservice_location_id en dcim.site."""
    res = nb_client.get("extras/custom-fields", params={"name": CF_NAME})
    if res.get("results"):
        return False

    if not dry_run:
        nb_client.post(
            "extras/custom-fields",
            {
                "name": CF_NAME,
                "label": "Freshservice Location ID",
                "type": "integer",
                "object_types": ["dcim.site"],
                "description": "ID de la ubicación correspondiente en Freshservice",
                "required": False,
            },
        )
    return True


def ensure_sync_flag_cf(nb_client: Any, dry_run: bool = False) -> bool:
    """Asegura la existencia del Custom Field booleano sync_with_freshservice en dcim.site."""
    res = nb_client.get("extras/custom-fields", params={"name": CF_SYNC_NAME})
    if res.get("results"):
        return False

    if not dry_run:
        nb_client.post(
            "extras/custom-fields",
            {
                "name": CF_SYNC_NAME,
                "label": "Sync with Freshservice",
                "type": "boolean",
                "object_types": ["dcim.site"],
                "description": "Habilita la sincronización de este Site con Freshservice",
                "default": False,
                "required": False,
            },
        )
    return True


def initialize_sync_flags(
    nb_client: Any, dry_run: bool = True
) -> Dict[str, Any]:
    """Inicializa sync_with_freshservice: True si tiene freshservice_location_id, False si no."""
    sync_cf_created = ensure_sync_flag_cf(nb_client, dry_run=dry_run)
    nb_sites = nb_client.get_all("dcim/sites")
    updated: List[Dict[str, Any]] = []
    unchanged = 0

    for site in nb_sites:
        cfs = site.get("custom_fields") or {}
        desired = cfs.get(CF_NAME) is not None
        current = cfs.get(CF_SYNC_NAME)
        if current is not desired:
            if not dry_run:
                nb_client.patch(
                    "dcim/sites",
                    site["id"],
                    {"custom_fields": {CF_SYNC_NAME: desired}},
                )
            updated.append(
                {
                    "site_id": site["id"],
                    "site_name": site["name"],
                    "old_value": current,
                    "new_value": desired,
                }
            )
        else:
            unchanged += 1

    return {
        "dry_run": dry_run,
        "sync_cf_created": sync_cf_created,
        "updated": updated,
        "unchanged": unchanged,
    }


def _can_rename_site(
    site_id: int,
    target_name: str,
    nb_by_norm: Dict[str, List[Dict[str, Any]]],
) -> bool:
    """Verifica que el nuevo nombre no colisione con otro Site distinto en NetBox."""
    conflicts = [
        s for s in nb_by_norm.get(normalize_name(target_name), []) if s["id"] != site_id
    ]
    return len(conflicts) == 0


def reconcile_locations(
    nb_client: Any,
    fs_client: Any,
    dry_run: bool = True,
    create_missing: bool = False,
    import_new_from_freshservice: bool = False,
    ignored_location_ids: Optional[Set[int]] = None,
) -> SyncReport:
    """Carga y reconcilia freshservice_location_id entre NetBox Sites y Freshservice Locations."""
    ignored_ids = (
        DEFAULT_IGNORED_LOCATION_IDS
        if ignored_location_ids is None
        else set(ignored_location_ids)
    )

    report = SyncReport(dry_run=dry_run)
    report.cf_created = ensure_freshservice_location_cf(nb_client, dry_run=dry_run)
    report.sync_cf_created = ensure_sync_flag_cf(nb_client, dry_run=dry_run)

    nb_sites = nb_client.get_all("dcim/sites")
    fs_locations = fs_client.get_locations()

    parent_ids: Set[int] = {
        int(loc["parent_location_id"])
        for loc in fs_locations
        if loc.get("parent_location_id") is not None
    }
    fs_by_id: Dict[int, Dict[str, Any]] = {int(loc["id"]): loc for loc in fs_locations}

    eligible_fs_locations: List[Dict[str, Any]] = []
    for loc in fs_locations:
        loc_id = int(loc["id"])
        if is_root_agency(loc, parent_ids):
            report.skipped_freshservice_locations.append(
                {"fs_id": loc_id, "fs_name": loc["name"], "reason": "root_agency"}
            )
            continue
        if loc_id in ignored_ids:
            report.skipped_freshservice_locations.append(
                {"fs_id": loc_id, "fs_name": loc["name"], "reason": "ignored_id"}
            )
            continue
        eligible_fs_locations.append(loc)

    fs_by_norm: Dict[str, List[Dict[str, Any]]] = {}
    for loc in eligible_fs_locations:
        fs_by_norm.setdefault(normalize_name(loc["name"]), []).append(loc)

    nb_by_norm: Dict[str, List[Dict[str, Any]]] = {}
    existing_slugs: Set[str] = set()
    used_fs_ids: Dict[int, int] = {}
    for site in nb_sites:
        nb_by_norm.setdefault(normalize_name(site["name"]), []).append(site)
        if site.get("slug"):
            existing_slugs.add(site["slug"])
        cf_val = (site.get("custom_fields") or {}).get(CF_NAME)
        if cf_val is not None:
            used_fs_ids[int(cf_val)] = site["id"]

    linked_fs_ids: Set[int] = set()

    for site in nb_sites:
        site_id = site["id"]
        site_name = site["name"]
        cfs = site.get("custom_fields") or {}
        cf_val = cfs.get(CF_NAME)

        if cf_val is not None:
            fs_id = int(cf_val)
            fs_loc = fs_by_id.get(fs_id)
            if not fs_loc:
                report.missing_in_freshservice.append(
                    {"site_id": site_id, "site_name": site_name, "fs_id": fs_id}
                )
                continue

            linked_fs_ids.add(fs_id)
            if site_name != fs_loc["name"]:
                if not _can_rename_site(site_id, fs_loc["name"], nb_by_norm):
                    report.collisions.append(
                        {
                            "site_id": site_id,
                            "site_name": site_name,
                            "fs_id": fs_id,
                            "fs_name": fs_loc["name"],
                            "reason": "Nombre de Freshservice ya existe en otro Site de NetBox",
                        }
                    )
                    continue
                if not dry_run:
                    nb_client.patch("dcim/sites", site_id, {"name": fs_loc["name"]})
                report.renamed_in_netbox.append(
                    {
                        "site_id": site_id,
                        "old_name": site_name,
                        "new_name": fs_loc["name"],
                        "fs_id": fs_id,
                    }
                )
            else:
                report.unchanged.append(
                    {"site_id": site_id, "site_name": site_name, "fs_id": fs_id}
                )
            continue

        matches = fs_by_norm.get(normalize_name(site_name), [])
        if len(matches) > 1:
            report.collisions.append(
                {
                    "site_id": site_id,
                    "site_name": site_name,
                    "reason": f"Múltiples ubicaciones en Freshservice coinciden con '{site_name}'",
                    "fs_ids": [m["id"] for m in matches],
                }
            )
            continue

        if len(matches) == 1:
            fs_loc = matches[0]
            fs_id = int(fs_loc["id"])
            if fs_id in used_fs_ids and used_fs_ids[fs_id] != site_id:
                report.collisions.append(
                    {
                        "site_id": site_id,
                        "site_name": site_name,
                        "fs_id": fs_id,
                        "reason": f"Freshservice ID {fs_id} ya asignado al Site {used_fs_ids[fs_id]}",
                    }
                )
                continue

            patch_data: Dict[str, Any] = {
                "custom_fields": {CF_NAME: fs_id, CF_SYNC_NAME: True}
            }
            renamed = False
            if site_name != fs_loc["name"]:
                if not _can_rename_site(site_id, fs_loc["name"], nb_by_norm):
                    report.collisions.append(
                        {
                            "site_id": site_id,
                            "site_name": site_name,
                            "fs_id": fs_id,
                            "fs_name": fs_loc["name"],
                            "reason": "Nombre de Freshservice ya existe en otro Site de NetBox",
                        }
                    )
                    continue
                patch_data["name"] = fs_loc["name"]
                renamed = True

            if not dry_run:
                nb_client.patch("dcim/sites", site_id, patch_data)

            used_fs_ids[fs_id] = site_id
            linked_fs_ids.add(fs_id)
            report.linked.append(
                {
                    "site_id": site_id,
                    "site_name": fs_loc["name"] if renamed else site_name,
                    "fs_id": fs_id,
                }
            )
            if renamed:
                report.renamed_in_netbox.append(
                    {
                        "site_id": site_id,
                        "old_name": site_name,
                        "new_name": fs_loc["name"],
                        "fs_id": fs_id,
                    }
                )
            continue

        if create_missing:
            payload: Dict[str, Any] = {"name": site_name}
            if site.get("description"):
                payload["description"] = site["description"]

            new_fs_id: Optional[int] = None
            if not dry_run:
                created_loc = fs_client.create_location(payload)
                new_fs_id = int(created_loc["id"])
                nb_client.patch(
                    "dcim/sites",
                    site_id,
                    {"custom_fields": {CF_NAME: new_fs_id, CF_SYNC_NAME: True}},
                )
                linked_fs_ids.add(new_fs_id)
                used_fs_ids[new_fs_id] = site_id

            report.created_in_freshservice.append(
                {"site_id": site_id, "site_name": site_name, "fs_id": new_fs_id}
            )
        else:
            report.unmatched_netbox_sites.append(
                {"site_id": site_id, "site_name": site_name}
            )

    regions_by_norm: Dict[str, int] = {}
    if import_new_from_freshservice:
        for reg in nb_client.get_all("dcim/regions"):
            regions_by_norm[normalize_name(reg["name"])] = int(reg["id"])

    for loc in eligible_fs_locations:
        loc_id = int(loc["id"])
        if loc_id in linked_fs_ids:
            continue

        if import_new_from_freshservice:
            slug = unique_slug(slugify_kebab(loc["name"]), existing_slugs)
            existing_slugs.add(slug)
            site_payload: Dict[str, Any] = {
                "name": loc["name"],
                "slug": slug,
                "status": "active",
                "custom_fields": {CF_NAME: loc_id, CF_SYNC_NAME: True},
            }
            region_name = resolve_region_name(loc, fs_by_id)
            if region_name and normalize_name(region_name) in regions_by_norm:
                site_payload["region"] = regions_by_norm[normalize_name(region_name)]

            new_site_id: Optional[int] = None
            if not dry_run:
                created_site = nb_client.post("dcim/sites", site_payload)
                new_site_id = int(created_site["id"])
            report.imported_to_netbox.append(
                {
                    "site_id": new_site_id,
                    "site_name": loc["name"],
                    "slug": slug,
                    "fs_id": loc_id,
                    "region": region_name,
                }
            )
        else:
            report.unmatched_freshservice_locations.append(
                {"fs_id": loc_id, "fs_name": loc["name"]}
            )

    return report
