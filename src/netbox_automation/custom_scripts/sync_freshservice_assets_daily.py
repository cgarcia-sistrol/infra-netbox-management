"""NetBox Custom Script: Sincronización diaria NetBox -> Freshservice CMDB (Roles, Products, Assets).

Ejecución programada (interval=1440 min) bajo usuario svc-freshservice-sync.
- NetBox es la fuente de verdad única (maestro).
- Enlaza Roles -> Asset Types y Device Types -> Products (crea faltantes).
- Crea/actualiza Assets para Devices de Sites con sync_with_freshservice=True.
- Marca como Retired en Freshservice los Assets con netbox_id que ya no existen en NetBox.
- Envía informe por AWS SESv2 solo si hubo cambios y commit=True.
"""

import ipaddress
import os
import re
import time
from typing import Any, Dict, List, Optional, Set, Tuple
import requests

try:
    from extras.scripts import BooleanVar, Script  # type: ignore
    from dcim.models import Device, DeviceRole, DeviceType  # type: ignore

    IS_NETBOX_ENV = True
except ImportError:  # pragma: no cover - shim para tests locales fuera de NetBox
    IS_NETBOX_ENV = False

    class BooleanVar:  # type: ignore
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

    class Script:  # type: ignore
        def log_info(self, msg: str) -> None:
            pass

        def log_success(self, msg: str) -> None:
            pass

        def log_warning(self, msg: str) -> None:
            pass

        def log_failure(self, msg: str) -> None:
            pass

    Device = None  # type: ignore
    DeviceRole = None  # type: ignore
    DeviceType = None  # type: ignore


CF_ROLE_ASSET_TYPE = "freshservice_asset_type_id"
CF_DTYPE_PRODUCT = "freshservice_product_id"
CF_DEVICE_ASSET = "freshservice_asset_id"
CF_SITE_LOCATION = "freshservice_location_id"
CF_SITE_SYNC = "sync_with_freshservice"
DEFAULT_FS_MANAGED_GROUP_ID = 53000176041

FS_FIELD_PRODUCT = "product_53000444092"
FS_FIELD_STATE = "asset_state_53000444092"
FS_FIELD_SERIAL = "serial_number_53000444092"
FS_FIELD_NETBOX_ID = "netbox_id_53000444092"

FS_TYPE_FIREWALL = 53000444108
FS_TYPE_SWITCH = 53000444106
FS_TYPE_AP = 53000444107
FS_TYPE_ROUTER = 53000444105
FS_TYPE_SERVER = 53000444136

DEFAULT_ROLE_ASSET_TYPE_MAP: Dict[str, int] = {
    "Firewall / UTM": FS_TYPE_FIREWALL,
    "Switch": FS_TYPE_SWITCH,
    "Wireless Access Point": FS_TYPE_AP,
    "Hypervisor / Server": FS_TYPE_SERVER,
    "Router Celular / IoT": FS_TYPE_ROUTER,
    "Wireless Router": FS_TYPE_ROUTER,
}

STATUS_TO_FS_STATE: Dict[str, str] = {
    "active": "In Use",
    "staged": "In Stock",
    "planned": "In Stock",
    "inventory": "In Stock",
    "offline": "In Stock",
    "failed": "In Stock",
    "decommissioning": "Retired",
}

NETWORK_FIELDS_BY_ASSET_TYPE: Dict[int, Dict[str, str]] = {
    FS_TYPE_FIREWALL: {
        "ip": "ip_address_53000444108",
        "mask": "subnet_mask_53000444108",
        "firmware": "firmware_53000444108",
    },
    FS_TYPE_SWITCH: {
        "ip": "ip_address_53000444106",
        "mask": "subnet_mask_53000444106",
        "firmware": "firmware_53000444106",
    },
    FS_TYPE_AP: {
        "ip": "ip_address_53000444107",
        "mask": "subnet_mask_53000444107",
        "firmware": "firmware_53000444107",
        "mac": "mac_address_53000444107",
        "firmware_version": "firmware_version_53000444107",
    },
    FS_TYPE_ROUTER: {
        "ip": "ip_address_53000444105",
        "mask": "subnet_mask_53000444105",
        "firmware": "firmware_53000444105",
    },
    FS_TYPE_SERVER: {
        "ip": "computer_ip_address_53000444097",
        "firmware": "os_53000444097",
    },
}

_MAC_RE = re.compile(r"^([0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}$")
_FW_RE = re.compile(r"Firmware:\s*(\S+)")


def _normalize_product(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (name or "").casefold())


def _parse_ipv4(cidr: Optional[str]) -> Tuple[Optional[str], Optional[str]]:
    if not cidr:
        return None, None
    try:
        iface = ipaddress.IPv4Interface(str(cidr).strip())
        return str(iface.ip), str(iface.netmask)
    except ValueError:
        return None, None


def _extract_fw(comments: str) -> Optional[str]:
    if not comments:
        return None
    m = _FW_RE.search(comments)
    return m.group(1).strip() if m else None


def _fs_request(
    session: requests.Session,
    base_url: str,
    method: str,
    endpoint: str,
    params: Optional[Dict[str, Any]] = None,
    json_data: Optional[Dict[str, Any]] = None,
    timeout: int = 30,
) -> Dict[str, Any]:
    url = f"{base_url}/api/v2/{endpoint.lstrip('/')}"
    resp = None
    for attempt in range(4):
        resp = session.request(
            method=method,
            url=url,
            params=params,
            json=json_data,
            timeout=timeout,
        )
        if resp.status_code == 429 and attempt < 3:
            retry_after = int(resp.headers.get("Retry-After", 2 ** (attempt + 1)))
            time.sleep(retry_after)
            continue
        break
    if resp is None or not resp.ok:
        status = resp.status_code if resp is not None else "N/A"
        body = resp.text if resp is not None else ""
        raise RuntimeError(f"Error Freshservice API {method} {url} ({status}): {body}")
    return resp.json() if resp.content else {}


def send_ses_report(
    subject: str,
    body_text: str,
    from_email: str,
    to_emails: List[str],
    region: str = "eu-west-1",
    ses_client: Any = None,
) -> Dict[str, Any]:
    """Envía informe de sincronización mediante AWS SESv2 (IAM Task Role)."""
    if ses_client is None:
        import boto3  # type: ignore

        ses_client = boto3.client("sesv2", region_name=region)

    return ses_client.send_email(
        FromEmailAddress=from_email,
        Destination={"ToAddresses": to_emails},
        Content={
            "Simple": {
                "Subject": {"Data": subject, "Charset": "UTF-8"},
                "Body": {"Text": {"Data": body_text, "Charset": "UTF-8"}},
            }
        },
    )


class SyncFreshserviceAssetsDaily(Script):
    """Sincronización diaria NetBox -> Freshservice CMDB con notificación SES."""

    class Meta:
        name = "Sync Freshservice Assets (Daily)"
        description = (
            "Sincroniza Roles, Products y Devices desde NetBox (maestro) hacia Freshservice CMDB. "
            "Marca como Retired los huérfanos y envía informe por AWS SES solo cuando hay cambios."
        )
        commit_default = True

    send_email_notification = BooleanVar(
        description="Enviar correo por AWS SES si se producen cambios o errores.",
        default=True,
        required=False,
    )

    def _get_role_model(self) -> Any:
        return DeviceRole

    def _get_dtype_model(self) -> Any:
        return DeviceType

    def _get_device_model(self) -> Any:
        return Device

    def _make_fs_session(self, api_key: str) -> requests.Session:
        session = requests.Session()
        session.auth = (api_key, "X")
        session.headers.update(
            {"Accept": "application/json", "Content-Type": "application/json"}
        )
        return session

    def _fs_call(
        self,
        session: requests.Session,
        base_url: str,
        method: str,
        endpoint: str,
        params: Optional[Dict[str, Any]] = None,
        json_data: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        return _fs_request(
            session=session,
            base_url=base_url,
            method=method,
            endpoint=endpoint,
            params=params,
            json_data=json_data,
        )

    def _send_email(
        self, subject: str, body: str, from_email: str, to_emails: List[str], region: str
    ) -> Any:
        return send_ses_report(
            subject=subject,
            body_text=body,
            from_email=from_email,
            to_emails=to_emails,
            region=region,
        )

    def run(self, data: Dict[str, Any], commit: bool) -> str:
        domain = os.getenv("FRESHSERVICE_DOMAIN", "").strip()
        api_key = os.getenv("FRESHSERVICE_API_KEY", "").strip()
        if not domain or not api_key:
            raise RuntimeError(
                "Faltan variables de entorno FRESHSERVICE_DOMAIN o FRESHSERVICE_API_KEY."
            )

        base_url = (
            domain if domain.startswith(("http://", "https://")) else f"https://{domain}"
        ).rstrip("/")
        nb_url = os.getenv("NETBOX_URL", "https://netbox.infra.edison.es").strip().rstrip("/")
        managed_group_id = int(
            os.getenv("FRESHSERVICE_MANAGED_GROUP_ID", str(DEFAULT_FS_MANAGED_GROUP_ID))
        )
        ses_region = os.getenv("SES_REGION", "eu-west-1").strip()
        ses_from = os.getenv("SES_FROM_EMAIL", "infra.it@edison.es").strip()
        ses_to = [
            e.strip()
            for e in os.getenv("SES_TO_EMAILS", "carlos.garciapastor@edison.es").split(",")
            if e.strip()
        ]

        session = self._make_fs_session(api_key)

        roles_linked: List[str] = []
        products_linked: List[str] = []
        products_created: List[str] = []
        assets_created: List[str] = []
        assets_updated: List[str] = []
        assets_retired: List[str] = []
        errors: List[str] = []

        # 1. Roles
        role_at_by_id: Dict[int, Optional[int]] = {}
        for role in self._get_role_model().objects.all():
            cfs = dict(role.custom_field_data or {})
            cur_at = cfs.get(CF_ROLE_ASSET_TYPE)
            if cur_at is not None:
                role_at_by_id[int(role.id)] = int(cur_at)
                continue
            mapped = DEFAULT_ROLE_ASSET_TYPE_MAP.get(role.name.strip())
            if mapped is not None:
                cfs[CF_ROLE_ASSET_TYPE] = mapped
                role.custom_field_data = cfs
                if commit:
                    role.save()
                role_at_by_id[int(role.id)] = mapped
                msg = f"Rol '{role.name}' -> FS AssetType {mapped}"
                roles_linked.append(msg)
                self.log_success(msg)
            else:
                role_at_by_id[int(role.id)] = None

        # 2. Devices elegibles
        all_devices = list(
            self._get_device_model().objects.select_related(
                "site", "role", "device_type", "device_type__manufacturer", "platform", "primary_ip4"
            ).all()
        )
        all_nb_ids: Set[int] = {int(d.id) for d in all_devices}
        eligible: List[Tuple[Any, int, int]] = []
        for dev in all_devices:
            if not dev.site:
                continue
            scfs = dev.site.custom_field_data or {}
            if scfs.get(CF_SITE_SYNC) is not True or scfs.get(CF_SITE_LOCATION) is None:
                continue
            at_id = role_at_by_id.get(int(dev.role.id)) if dev.role else None
            if at_id is None:
                continue
            eligible.append((dev, int(at_id), int(scfs[CF_SITE_LOCATION])))

        # 3. Products
        fs_products: List[Dict[str, Any]] = []
        page = 1
        while True:
            pdata = self._fs_call(
                session, base_url, "GET", "products", params={"per_page": 100, "page": page}
            )
            batch = pdata.get("products", [])
            if not batch:
                break
            fs_products.extend(batch)
            if len(batch) < 100:
                break
            page += 1
        fs_prod_ids: Set[int] = {int(p["id"]) for p in fs_products}

        dtype_to_prod: Dict[Tuple[int, int], Optional[int]] = {}
        seen_pairs: Set[Tuple[int, int]] = set()
        for dev, at_id, _ in eligible:
            if not dev.device_type:
                continue
            pair = (int(dev.device_type.id), at_id)
            if pair in seen_pairs:
                continue
            seen_pairs.add(pair)
            dt = dev.device_type
            dcfs = dict(dt.custom_field_data or {})
            cur_pid = dcfs.get(CF_DTYPE_PRODUCT)
            if cur_pid is not None and int(cur_pid) in fs_prod_ids:
                dtype_to_prod[pair] = int(cur_pid)
                continue

            mfr_name = dt.manufacturer.name.strip() if dt.manufacturer else ""
            candidates = {
                _normalize_product(dt.model),
                _normalize_product(f"{mfr_name} {dt.model}"),
            }
            match = next(
                (
                    p
                    for p in fs_products
                    if int(p.get("asset_type_id") or 0) == at_id
                    and _normalize_product(str(p.get("name", ""))) in candidates
                ),
                None,
            )
            if match is not None:
                pid = int(match["id"])
                dcfs[CF_DTYPE_PRODUCT] = pid
                dt.custom_field_data = dcfs
                if commit:
                    dt.save()
                dtype_to_prod[pair] = pid
                msg = f"Product enlazado '{mfr_name} {dt.model}' -> FS {pid}"
                products_linked.append(msg)
                self.log_success(msg)
            else:
                pid = None
                if commit:
                    created_p = self._fs_call(
                        session,
                        base_url,
                        "POST",
                        "products",
                        json_data={
                            "name": dt.model.strip(),
                            "asset_type_id": at_id,
                            "manufacturer": mfr_name,
                            "status": "In Production",
                            "mode_of_procurement": "Both",
                        },
                    ).get("product", {})
                    pid = int(created_p["id"])
                    fs_products.append(created_p)
                    fs_prod_ids.add(pid)
                    dcfs[CF_DTYPE_PRODUCT] = pid
                    dt.custom_field_data = dcfs
                    dt.save()
                dtype_to_prod[pair] = pid
                msg = f"Product creado '{mfr_name} {dt.model}' (AssetType {at_id}) -> FS {pid}"
                products_created.append(msg)
                self.log_success(msg)

        # 4. Assets existentes en Freshservice
        managed_types = {at for at in role_at_by_id.values() if at is not None}
        fs_by_display: Dict[int, Dict[str, Any]] = {}
        for at_id in sorted(managed_types):
            apage = 1
            while True:
                adata = self._fs_call(
                    session,
                    base_url,
                    "GET",
                    "assets",
                    params={
                        "query": f'"asset_type_id:{at_id}"',
                        "page": apage,
                        "include": "type_fields",
                    },
                )
                abatch = adata.get("assets", [])
                if not abatch:
                    break
                for a in abatch:
                    if a.get("display_id") is not None:
                        fs_by_display[int(a["display_id"])] = a
                if len(abatch) < 30:
                    break
                apage += 1

        fs_by_nb: Dict[int, Dict[str, Any]] = {}
        fs_by_serial: Dict[Tuple[int, str], Dict[str, Any]] = {}
        for a in fs_by_display.values():
            tf = a.get("type_fields") or {}
            if tf.get(FS_FIELD_NETBOX_ID) is not None:
                try:
                    fs_by_nb[int(tf[FS_FIELD_NETBOX_ID])] = a
                except (TypeError, ValueError):
                    pass
            ser = str(tf.get(FS_FIELD_SERIAL) or "").strip()
            if ser and a.get("asset_type_id") is not None:
                fs_by_serial[(int(a["asset_type_id"]), ser.casefold())] = a

        # 5. Upsert Devices -> Assets
        for dev, at_id, loc_id in eligible:
            dev_id = int(dev.id)
            prod_id = dtype_to_prod.get((int(dev.device_type.id), at_id)) if dev.device_type else None
            fs_state = STATUS_TO_FS_STATE.get(str(dev.status or "active").lower(), "In Stock")
            tf_payload: Dict[str, Any] = {
                FS_FIELD_NETBOX_ID: dev_id,
                FS_FIELD_STATE: fs_state,
            }
            if prod_id is not None:
                tf_payload[FS_FIELD_PRODUCT] = prod_id
            serial = str(dev.serial or "").strip()
            if serial:
                tf_payload[FS_FIELD_SERIAL] = serial

            fmap = NETWORK_FIELDS_BY_ASSET_TYPE.get(at_id, {})
            cidr = str(dev.primary_ip4.address) if dev.primary_ip4 else None
            ip_addr, mask = _parse_ipv4(cidr)
            if ip_addr and "ip" in fmap:
                tf_payload[fmap["ip"]] = ip_addr
            if mask and "mask" in fmap:
                tf_payload[fmap["mask"]] = mask
            if dev.platform and "firmware" in fmap:
                tf_payload[fmap["firmware"]] = dev.platform.name.strip()
            if at_id == FS_TYPE_AP:
                if serial and _MAC_RE.match(serial) and "mac" in fmap:
                    tf_payload[fmap["mac"]] = serial
                fw_ver = _extract_fw(str(dev.comments or ""))
                if fw_ver and "firmware_version" in fmap:
                    tf_payload[fmap["firmware_version"]] = fw_ver

            clean_desc = str(dev.description or "").strip()
            url_line = f"NetBox: {nb_url}/dcim/devices/{dev_id}/"
            payload = {
                "name": dev.name.strip(),
                "asset_type_id": at_id,
                "location_id": loc_id,
                "group_id": managed_group_id,
                "description": f"{clean_desc}\n{url_line}" if clean_desc else url_line,
                "type_fields": tf_payload,
            }

            dcfs = dict(dev.custom_field_data or {})
            cf_aid = dcfs.get(CF_DEVICE_ASSET)
            existing = fs_by_display.get(int(cf_aid)) if cf_aid is not None else None
            if existing is None:
                existing = fs_by_nb.get(dev_id)
            if existing is None and serial:
                existing = fs_by_serial.get((at_id, serial.casefold()))

            try:
                if existing is None:
                    new_did = None
                    if commit:
                        created_a = self._fs_call(
                            session, base_url, "POST", "assets", json_data=payload
                        ).get("asset", {})
                        new_did = int(created_a["display_id"])
                        dcfs[CF_DEVICE_ASSET] = new_did
                        dev.custom_field_data = dcfs
                        dev.save()
                    msg = f"Creado Asset '{dev.name}' (NB {dev_id}) -> FS {new_did}"
                    assets_created.append(msg)
                    self.log_success(msg)
                    continue

                did = int(existing["display_id"])
                changed: List[str] = []
                for k in ("name", "asset_type_id", "location_id", "group_id", "description"):
                    cur_v = existing.get(k)
                    if k in ("asset_type_id", "location_id", "group_id") and cur_v is not None:
                        cur_v = int(cur_v)
                    if (cur_v or "") != (payload.get(k) or ""):
                        changed.append(k)
                cur_tf = existing.get("type_fields") or {}
                for k, v in tf_payload.items():
                    cv = cur_tf.get(k)
                    if isinstance(v, int) and cv is not None:
                        try:
                            cv = int(cv)
                        except (TypeError, ValueError):
                            pass
                    if cv != v:
                        changed.append(k)

                if changed:
                    if commit:
                        self._fs_call(
                            session, base_url, "PUT", f"assets/{did}", json_data=payload
                        )
                    msg = f"Actualizado Asset '{dev.name}' (FS {did}): {changed}"
                    assets_updated.append(msg)
                    self.log_success(msg)
                if cf_aid is None or int(cf_aid) != did:
                    if commit:
                        dcfs[CF_DEVICE_ASSET] = did
                        dev.custom_field_data = dcfs
                        dev.save()
            except Exception as exc:
                err_msg = f"Error en '{dev.name}' (NB {dev_id}): {exc}"
                errors.append(err_msg)
                self.log_failure(err_msg)

        # 6. Huérfanos -> Retired
        for did, asset in sorted(fs_by_display.items()):
            tf = asset.get("type_fields") or {}
            nb_val = tf.get(FS_FIELD_NETBOX_ID)
            if nb_val is None:
                continue
            try:
                nb_id = int(nb_val)
            except (TypeError, ValueError):
                continue
            if nb_id in all_nb_ids:
                continue
            cur_state = str(tf.get(FS_FIELD_STATE) or "")
            if cur_state not in ("Retired", "Destruido"):
                if commit:
                    self._fs_call(
                        session,
                        base_url,
                        "PUT",
                        f"assets/{did}",
                        json_data={"type_fields": {FS_FIELD_STATE: "Retired"}},
                    )
                msg = f"Huérfano retirado FS {did} '{asset.get('name')}' (NB {nb_id}): {cur_state} -> Retired"
                assets_retired.append(msg)
                self.log_warning(msg)

        total_changes = (
            len(roles_linked)
            + len(products_linked)
            + len(products_created)
            + len(assets_created)
            + len(assets_updated)
            + len(assets_retired)
            + len(errors)
        )
        lines = [
            f"Sincronización NetBox -> Freshservice CMDB ({'COMMIT' if commit else 'DRY-RUN'})",
            f"- Roles enlazados:      {len(roles_linked)}",
            f"- Products enlazados:   {len(products_linked)}",
            f"- Products creados:     {len(products_created)}",
            f"- Assets creados:       {len(assets_created)}",
            f"- Assets actualizados:  {len(assets_updated)}",
            f"- Huérfanos -> Retired: {len(assets_retired)}",
            f"- Errores:              {len(errors)}",
        ]
        for title, items in (
            ("Roles", roles_linked),
            ("Products enlazados", products_linked),
            ("Products creados", products_created),
            ("Assets creados", assets_created),
            ("Assets actualizados", assets_updated),
            ("Huérfanos retirados", assets_retired),
            ("Errores", errors),
        ):
            if items:
                lines.append(f"\n{title}:\n" + "\n".join(f"  * {m}" for m in items))

        summary = "\n".join(lines)
        self.log_info(summary)

        should_notify = bool(data.get("send_email_notification", True))
        if total_changes > 0 and commit and should_notify and ses_to:
            self._send_email(
                subject=f"[NetBox Sync] NetBox -> Freshservice CMDB: {total_changes} cambio(s)",
                body=summary,
                from_email=ses_from,
                to_emails=ses_to,
                region=ses_region,
            )
            self.log_info(f"Informe enviado por AWS SES a {', '.join(ses_to)}.")

        return summary
