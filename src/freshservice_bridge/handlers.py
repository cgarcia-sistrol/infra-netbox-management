"""Handlers y router de eventos NetBox -> Freshservice con control antibucles."""

from typing import Any, Dict, Optional

from freshservice_sync.locations_sync import CF_NAME, CF_SYNC_NAME

SYNCED_SITE_FIELDS = ("name", "physical_address", "shipping_address")


def _flatten_address(value: Any) -> Optional[str]:
    """Concatena direcciones multilínea en una sola línea separada por ', '."""
    if value is None:
        return None
    lines = [line.strip() for line in str(value).splitlines() if line.strip()]
    return ", ".join(lines) if lines else None


def _build_fs_location_payload(data: Dict[str, Any]) -> Dict[str, Any]:
    """Construye el payload de ubicación para Freshservice API v2."""
    payload: Dict[str, Any] = {"name": str(data["name"]).strip()}
    line1 = _flatten_address(data.get("physical_address"))
    line2 = _flatten_address(data.get("shipping_address"))
    address: Dict[str, str] = {}
    if line1 is not None:
        address["line1"] = line1
    if line2 is not None:
        address["line2"] = line2
    if address:
        payload["address"] = address
    return payload


def _is_only_fs_id_change(snapshots: Dict[str, Any]) -> bool:
    """True si prechange y postchange solo difieren en custom_fields.freshservice_location_id."""
    pre = snapshots.get("prechange")
    post = snapshots.get("postchange")
    if not isinstance(pre, dict) or not isinstance(post, dict):
        return False

    pre_copy = dict(pre)
    post_copy = dict(post)
    pre_cf = dict(pre_copy.pop("custom_fields", {}) or {})
    post_cf = dict(post_copy.pop("custom_fields", {}) or {})

    if pre_copy != post_copy:
        return False

    pre_id = pre_cf.pop(CF_NAME, None)
    post_id = post_cf.pop(CF_NAME, None)
    return pre_cf == post_cf and pre_id != post_id


def _relevant_site_fields_changed(snapshots: Dict[str, Any]) -> bool:
    """True si cambió al menos uno de name, physical_address o shipping_address."""
    pre = snapshots.get("prechange")
    post = snapshots.get("postchange")
    if not isinstance(pre, dict) or not isinstance(post, dict):
        return False
    return any(pre.get(field) != post.get(field) for field in SYNCED_SITE_FIELDS)


def _handle_site_event(
    data: Dict[str, Any],
    snapshots: Dict[str, Any],
    nb_client: Any,
    fs_client: Any,
) -> Dict[str, Any]:
    """Sincroniza alta o actualización de dirección/nombre de un Site en Freshservice."""
    cfs = data.get("custom_fields") or {}
    if cfs.get(CF_SYNC_NAME) is not True:
        return {"status": "ignored", "reason": "sync_disabled"}

    site_id = int(data["id"])
    site_name = str(data["name"]).strip()
    fs_payload = _build_fs_location_payload(data)

    existing_fs_id = cfs.get(CF_NAME)
    if existing_fs_id is None:
        created_loc = fs_client.create_location(fs_payload)
        new_fs_id = int(created_loc["id"])
        nb_client.patch(
            "dcim/sites",
            site_id,
            {"custom_fields": {CF_NAME: new_fs_id}},
        )
        return {
            "status": "created",
            "site_id": site_id,
            "site_name": site_name,
            "fs_id": new_fs_id,
        }

    fs_id = int(existing_fs_id)
    if not _relevant_site_fields_changed(snapshots):
        return {
            "status": "ignored",
            "reason": "no_relevant_fields_changed",
            "fs_id": fs_id,
        }

    fs_client.update_location(fs_id, fs_payload)
    return {
        "status": "updated",
        "site_id": site_id,
        "site_name": site_name,
        "fs_id": fs_id,
    }


def handle_netbox_event(
    payload: Dict[str, Any],
    nb_client: Any,
    fs_client: Any,
    service_username: str = "svc-freshservice-sync",
) -> Dict[str, Any]:
    """Router principal de webhooks de NetBox con antibucle por usuario y snapshot."""
    username = str(payload.get("username", "")).strip()
    if service_username and username.lower() == service_username.lower():
        return {"status": "ignored", "reason": "service_user_loop_guard"}

    snapshots = payload.get("snapshots") or {}
    if _is_only_fs_id_change(snapshots):
        return {"status": "ignored", "reason": "fs_id_only_snapshot_guard"}

    model = str(payload.get("object_type") or payload.get("model") or "").strip().lower()
    data = payload.get("data") or {}

    if model in ("site", "dcim.site"):
        return _handle_site_event(
            data=data,
            snapshots=snapshots,
            nb_client=nb_client,
            fs_client=fs_client,
        )

    return {"status": "ignored", "reason": f"unsupported_model:{model}"}
