"""NetBox Custom Script: Sincronización diaria de Tarjetas SIM (Freshservice <-> NetBox).

Ejecución programada (interval=1440 min) bajo usuario svc-freshservice-sync.
- Freshservice (4G Line Fixed IP) es maestro de altas/estado/tarifa/ICCID/sede/IP fija.
- NetBox conserva y protege sim_card.device (asignación técnica a router).
- PIN/PUK nunca se importan a NetBox.
- Complemento CMDB (NetBox -> Freshservice): asegura relación Router <-> SIM en Freshservice;
  si una SIM cambió de router en NetBox, crea la nueva relación, abre ticket en Freshservice
  y genera aviso incluyendo el identificador del ticket.
- Envía informe por AWS SESv2 solo si hubo cambios y commit=True.
"""

from collections import Counter
import ipaddress
import os
import re
import time
from typing import Any, Dict, List, Optional, Set, Tuple
import requests

try:
    from extras.scripts import BooleanVar, Script  # type: ignore
    from circuits.models import Provider  # type: ignore
    from dcim.models import Device, Site  # type: ignore
    from ipam.models import IPAddress  # type: ignore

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

    Provider = None  # type: ignore
    Device = None  # type: ignore
    Site = None  # type: ignore
    IPAddress = None  # type: ignore

try:
    from netbox_custom_objects.models import CustomObjectType  # type: ignore
except ImportError:  # pragma: no cover
    CustomObjectType = None  # type: ignore


FS_TYPE_4G_FIXED_IP = 53000955667
FS_TYPE_ROUTER = 53000444105
FS_REL_TYPE_ROUTER_SIM = 53000151687
EXCLUDED_FS_ASSET_IDS: Set[int] = {4405}
DEFAULT_TICKET_EMAIL = "carlos.garciapastor@edison.es"

CF_SITE_LOCATION = "freshservice_location_id"
CF_DEVICE_ASSET = "freshservice_asset_id"

FS_FIELD_SIM = "sim_53000955664"
FS_FIELD_PROVIDER = "proveedor_53000955664"
FS_FIELD_TARIFF = "tarifa_53000955664"
FS_FIELD_STATE_LINE = "estado_53000955664"
FS_FIELD_FIXED_IP = "direccin_ip_53000955667"


def _normalize_msisdn(raw_name: str) -> str:
    digits_match = re.search(r"(\+?\d{9,15})", (raw_name or "").replace(" ", ""))
    if not digits_match:
        return (raw_name or "").strip()
    num = digits_match.group(1)
    if num.startswith("+"):
        return num
    if len(num) == 9 and num[0] in ("6", "7", "8", "9"):
        return f"+34{num}"
    return num


def _normalize_iccid(raw_sim: Any) -> str:
    if raw_sim is None:
        return ""
    return re.sub(r"\s+", "", str(raw_sim).strip())


def _normalize_ipv4_host(raw_ip: Optional[str]) -> Optional[str]:
    if not raw_ip:
        return None
    text = str(raw_ip).strip().split("/")[0]
    try:
        addr = ipaddress.IPv4Address(text)
        return f"{addr}/32"
    except ValueError:
        return None


def _map_fs_sim_status(fs_state: Optional[str]) -> str:
    val = (fs_state or "").strip().casefold()
    if val in ("en uso", "in use", "activa", "active"):
        return "active"
    if val in ("en revisión", "en revision", "under_review"):
        return "under_review"
    if val in ("suspendida", "suspended"):
        return "suspended"
    if val in ("inactivo", "baja", "baja provisional", "retired"):
        return "retired"
    return "stock"


def _map_sim_status_to_ip_status(sim_status: str) -> str:
    if sim_status == "active":
        return "active"
    if sim_status == "stock":
        return "reserved"
    return "deprecated"


def _clean_html(raw_html: Optional[str]) -> str:
    if not raw_html:
        return ""
    text = re.sub(r"<[^>]+>", " ", str(raw_html))
    return re.sub(r"\s+", " ", text.replace("&nbsp;", " ")).strip()


def _resolve_provider_id(
    provider_name: Optional[str], providers_by_slug: Dict[str, int]
) -> Optional[int]:
    val = (provider_name or "").strip().casefold()
    if not val:
        return None
    if "telef" in val or "movistar" in val:
        return providers_by_slug.get("telefonica-movistar")
    if "vodafone" in val:
        return providers_by_slug.get("vodafone")
    if "masorange" in val:
        return providers_by_slug.get("masorange")
    if "orange" in val:
        return providers_by_slug.get("orange")
    if "sarenet" in val:
        return providers_by_slug.get("sarenet")
    return None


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


class SyncFreshserviceSimsDaily(Script):
    """Sincronización diaria Tarjetas SIM (Freshservice <-> NetBox) con complemento CMDB."""

    class Meta:
        name = "Sync Freshservice SIMs (Daily)"
        description = (
            "Sincroniza Tarjetas SIM (4G Line Fixed IP) desde Freshservice hacia NetBox (sin PIN/PUK, "
            "protegiendo device) y sincroniza relaciones CMDB Router <-> SIM hacia Freshservice."
        )
        commit_default = True

    only_with_ip = BooleanVar(
        description="Importar solo líneas 4G con IP pública fija válida.",
        default=True,
        required=False,
    )
    sync_cmdb_relationships = BooleanVar(
        description="Sincronizar relaciones CMDB Router <-> SIM hacia Freshservice (creando ticket si cambia de router).",
        default=True,
        required=False,
    )
    send_email_notification = BooleanVar(
        description="Enviar correo por AWS SES si se producen cambios, avisos o errores.",
        default=True,
        required=False,
    )

    def _get_site_model(self) -> Any:
        return Site

    def _get_device_model(self) -> Any:
        return Device

    def _get_ip_model(self) -> Any:
        return IPAddress

    def _get_provider_model(self) -> Any:
        return Provider

    def _get_sim_model(self) -> Any:
        cot = CustomObjectType.objects.get(name="sim_card")
        model = getattr(cot, "table_model", None)
        if model is None and hasattr(cot, "get_model"):
            model = cot.get_model()
        return model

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

    def _get_fs_assets_by_type(
        self, session: requests.Session, base_url: str, asset_type_id: int
    ) -> List[Dict[str, Any]]:
        assets: List[Dict[str, Any]] = []
        page = 1
        while True:
            data = self._fs_call(
                session,
                base_url,
                "GET",
                "assets",
                params={
                    "query": f'"asset_type_id:{asset_type_id}"',
                    "include": "type_fields",
                    "page": page,
                },
            )
            batch = data.get("assets", [])
            if not batch:
                break
            assets.extend(batch)
            if len(batch) < 30:
                break
            page += 1
        return assets

    def _get_fs_locations(self, session: requests.Session, base_url: str) -> Dict[int, str]:
        locs: Dict[int, str] = {}
        page = 1
        while True:
            data = self._fs_call(
                session, base_url, "GET", "locations", params={"per_page": 100, "page": page}
            )
            batch = data.get("locations", [])
            if not batch:
                break
            for loc in batch:
                locs[int(loc["id"])] = str(loc.get("name") or "")
            if len(batch) < 100:
                break
            page += 1
        return locs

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
        ticket_email = os.getenv("FRESHSERVICE_TICKET_EMAIL", DEFAULT_TICKET_EMAIL).strip()
        ses_region = os.getenv("SES_REGION", "eu-west-1").strip()
        ses_from = os.getenv("SES_FROM_EMAIL", "infra.it@edison.es").strip()
        ses_to = [
            e.strip()
            for e in os.getenv("SES_TO_EMAILS", "carlos.garciapastor@edison.es").split(",")
            if e.strip()
        ]

        only_with_ip = bool(data.get("only_with_ip", True))
        do_cmdb = bool(data.get("sync_cmdb_relationships", True))
        session = self._make_fs_session(api_key)

        sims_created: List[str] = []
        sims_updated: List[str] = []
        sims_retired: List[str] = []
        ips_created: List[str] = []
        ips_updated: List[str] = []
        cmdb_created: List[str] = []
        cmdb_alerts: List[str] = []
        errors: List[str] = []

        # 1. Catálogos locales NetBox
        providers_by_slug = {
            p.slug: p for p in self._get_provider_model().objects.all()
        }
        provider_ids_by_slug = {slug: int(p.id) for slug, p in providers_by_slug.items()}

        site_by_fs_loc: Dict[int, Any] = {}
        for s in self._get_site_model().objects.all():
            fid = (s.custom_field_data or {}).get(CF_SITE_LOCATION)
            if fid is not None:
                site_by_fs_loc[int(fid)] = s

        ip_model = self._get_ip_model()
        ip_by_host: Dict[str, Any] = {}
        for ip_obj in ip_model.objects.all():
            host = str(ip_obj.address).split("/")[0]
            if host not in ip_by_host:
                ip_by_host[host] = ip_obj

        sim_model = self._get_sim_model()
        existing_sims = list(sim_model.objects.all())
        sim_by_fs_id: Dict[int, Any] = {}
        sim_by_iccid: Dict[str, Any] = {}
        for sim in existing_sims:
            if getattr(sim, "freshservice_asset_id", None) is not None:
                sim_by_fs_id[int(sim.freshservice_asset_id)] = sim
            if getattr(sim, "iccid", None):
                sim_by_iccid[str(sim.iccid).strip()] = sim

        # 2. Leer líneas 4G y locations de Freshservice
        fs_assets = self._get_fs_assets_by_type(session, base_url, FS_TYPE_4G_FIXED_IP)
        fs_locs = self._get_fs_locations(session, base_url)

        active_assets = [
            a for a in fs_assets if int(a["display_id"]) not in EXCLUDED_FS_ASSET_IDS
        ]
        iccid_counts = Counter(
            _normalize_iccid((a.get("type_fields") or {}).get(FS_FIELD_SIM))
            for a in active_assets
        )
        colliding_iccids = {k for k, v in iccid_counts.items() if k and v > 1}

        seen_fs_ids: Set[int] = set()
        for asset in active_assets:
            did = int(asset["display_id"])
            tf = asset.get("type_fields") or {}
            cidr = _normalize_ipv4_host(tf.get(FS_FIELD_FIXED_IP))
            if only_with_ip and not cidr:
                continue

            seen_fs_ids.add(did)
            msisdn = _normalize_msisdn(asset.get("name", ""))
            base_iccid = _normalize_iccid(tf.get(FS_FIELD_SIM))
            iccid_note: Optional[str] = None
            if not base_iccid:
                iccid = f"PENDING-ICCID-FS{did}"
                iccid_note = f"Sin ICCID en Freshservice ASSET-{did}; asignado placeholder temporal."
            elif base_iccid in colliding_iccids:
                iccid = f"{base_iccid}-FS{did}"
                iccid_note = f"ICCID truncado/redondeado en Freshservice ({base_iccid}); desambiguado con sufijo -FS{did}."
            else:
                iccid = base_iccid

            loc_id = asset.get("location_id")
            site_obj: Any = None
            unmapped_loc_note: Optional[str] = None
            if loc_id is not None:
                site_obj = site_by_fs_loc.get(int(loc_id))
                if site_obj is None:
                    loc_name = fs_locs.get(int(loc_id), f"ID {loc_id}")
                    unmapped_loc_note = f"Ubicación FS sin Site en NetBox: {loc_name}"

            sim_status = _map_fs_sim_status(tf.get(FS_FIELD_STATE_LINE))
            prov_id = _resolve_provider_id(tf.get(FS_FIELD_PROVIDER), provider_ids_by_slug)
            prov_obj = next(
                (p for p in providers_by_slug.values() if int(p.id) == prov_id), None
            ) if prov_id is not None else None
            tariff = str(tf.get(FS_FIELD_TARIFF) or "").strip()

            # Asegurar IP en IPAM
            ip_obj: Any = None
            if cidr:
                host_ip = cidr.split("/")[0]
                desired_ip_status = _map_sim_status_to_ip_status(sim_status)
                if host_ip in ip_by_host:
                    ip_obj = ip_by_host[host_ip]
                    if str(ip_obj.address).endswith("/32") and str(ip_obj.status) != desired_ip_status:
                        old_ip_st = str(ip_obj.status)
                        if commit:
                            ip_obj.status = desired_ip_status
                            ip_obj.save()
                        msg = f"IP {ip_obj.address}: {old_ip_st} -> {desired_ip_status}"
                        ips_updated.append(msg)
                        self.log_info(msg)
                else:
                    if commit:
                        ip_obj = ip_model.objects.create(
                            address=cidr,
                            status=desired_ip_status,
                            description=f"SIM 4G {msisdn} (ASSET-{did})",
                        )
                        ip_by_host[host_ip] = ip_obj
                    msg = f"IP creada {cidr} ({desired_ip_status}) para {msisdn}"
                    ips_created.append(msg)
                    self.log_success(msg)

            existing = sim_by_fs_id.get(did) or sim_by_iccid.get(iccid)
            if existing is not None:
                changed: List[str] = []
                if str(existing.iccid or "") != iccid:
                    existing.iccid = iccid
                    changed.append("iccid")
                if str(existing.msisdn or "") != msisdn:
                    existing.msisdn = msisdn
                    changed.append("msisdn")
                if str(existing.status or "") != sim_status:
                    existing.status = sim_status
                    changed.append("status")
                if str(existing.tariff or "") != tariff:
                    existing.tariff = tariff
                    changed.append("tariff")
                if prov_obj is not None and getattr(existing, "operator_id", None) != prov_obj.id:
                    existing.operator = prov_obj
                    changed.append("operator")
                if site_obj is not None and getattr(existing, "site_id", None) != site_obj.id:
                    existing.site = site_obj
                    changed.append("site")
                if ip_obj is not None and getattr(existing, "ip_address_id", None) != ip_obj.id:
                    existing.ip_address = ip_obj
                    changed.append("ip_address")
                if getattr(existing, "freshservice_asset_id", None) != did:
                    existing.freshservice_asset_id = did
                    changed.append("freshservice_asset_id")

                if changed:
                    if commit:
                        existing.save()
                    msg = f"Actualizada SIM {msisdn} (ASSET-{did}): {changed}"
                    sims_updated.append(msg)
                    self.log_success(msg)
                continue

            # Nueva SIM
            comment_parts = [
                f"Importada desde Freshservice ASSET-{did} (PIN/PUK omitidos por seguridad)."
            ]
            if unmapped_loc_note:
                comment_parts.append(unmapped_loc_note)
            if iccid_note:
                comment_parts.append(iccid_note)
            fs_desc = _clean_html(asset.get("description"))
            if fs_desc:
                comment_parts.append(f"FS desc: {fs_desc}")

            if commit:
                new_sim = sim_model.objects.create(
                    iccid=iccid,
                    msisdn=msisdn,
                    operator=prov_obj,
                    status=sim_status,
                    site=site_obj,
                    ip_address=ip_obj,
                    freshservice_asset_id=did,
                    tariff=tariff,
                    comments="\n".join(comment_parts),
                )
                sim_by_fs_id[did] = new_sim
                sim_by_iccid[iccid] = new_sim
            msg = f"Creada SIM {msisdn} (ICCID={iccid}, ASSET-{did}, status={sim_status})"
            sims_created.append(msg)
            self.log_success(msg)

        # 3. Bajas: SIMs en NetBox ausentes en Freshservice
        for fid, sim in sorted(sim_by_fs_id.items()):
            if fid in seen_fs_ids or fid in EXCLUDED_FS_ASSET_IDS:
                continue
            cur_st = str(getattr(sim, "status", "") or "")
            if cur_st == "retired":
                continue
            if commit:
                sim.status = "retired"
                sim.save()
                ip_rel = getattr(sim, "ip_address", None)
                if ip_rel is not None and str(ip_rel.address).endswith("/32") and str(ip_rel.status) != "deprecated":
                    ip_rel.status = "deprecated"
                    ip_rel.save()
            msg = f"SIM retirada {getattr(sim, 'msisdn', '')} (ASSET-{fid}): {cur_st} -> retired"
            sims_retired.append(msg)
            self.log_warning(msg)

        # 4. Complemento CMDB Router <-> SIM (NetBox -> Freshservice)
        if do_cmdb:
            fs_routers = self._get_fs_assets_by_type(session, base_url, FS_TYPE_ROUTER)
            fs_router_ids: Set[int] = {int(r["display_id"]) for r in fs_routers}

            for sim in list(sim_by_fs_id.values()):
                sim_fs_id = getattr(sim, "freshservice_asset_id", None)
                dev = getattr(sim, "device", None)
                if sim_fs_id is None or dev is None:
                    continue
                router_fs_id = (getattr(dev, "custom_field_data", None) or {}).get(CF_DEVICE_ASSET)
                if router_fs_id is None:
                    continue
                sim_fs_id = int(sim_fs_id)
                router_fs_id = int(router_fs_id)

                try:
                    rels = self._fs_call(
                        session, base_url, "GET", f"assets/{sim_fs_id}/relationships"
                    ).get("relationships", [])
                except Exception as exc:
                    err = f"CMDB GET rels ASSET-{sim_fs_id}: {exc}"
                    errors.append(err)
                    self.log_failure(err)
                    continue

                already_linked = False
                other_router_ids: List[int] = []
                for rel in rels:
                    pid = int(rel.get("primary_id") or 0)
                    sid = int(rel.get("secondary_id") or 0)
                    peer = sid if pid == sim_fs_id else (pid if sid == sim_fs_id else 0)
                    if peer == router_fs_id:
                        already_linked = True
                    elif peer in fs_router_ids and peer not in other_router_ids:
                        other_router_ids.append(peer)

                if already_linked:
                    continue

                if commit:
                    try:
                        self._fs_call(
                            session,
                            base_url,
                            "POST",
                            "relationships/bulk-create",
                            json_data={
                                "relationships": [
                                    {
                                        "relationship_type_id": FS_REL_TYPE_ROUTER_SIM,
                                        "primary_id": router_fs_id,
                                        "primary_type": "asset",
                                        "secondary_id": sim_fs_id,
                                        "secondary_type": "asset",
                                    }
                                ]
                            },
                        )
                    except Exception as exc:
                        err = f"CMDB POST rel ASSET-{router_fs_id} <-> ASSET-{sim_fs_id}: {exc}"
                        errors.append(err)
                        self.log_failure(err)
                        continue

                rel_msg = f"Relación CMDB creada: {dev.name} (ASSET-{router_fs_id}) <-> {getattr(sim, 'msisdn', '')} (ASSET-{sim_fs_id})"
                cmdb_created.append(rel_msg)
                self.log_success(rel_msg)

                if other_router_ids:
                    old_list = ", ".join(f"ASSET-{rid}" for rid in other_router_ids)
                    ticket_id: Any = "dry-run"
                    if commit:
                        try:
                            t_res = self._fs_call(
                                session,
                                base_url,
                                "POST",
                                "tickets",
                                json_data={
                                    "email": ticket_email,
                                    "subject": f"Revisar cambio de router para SIM {getattr(sim, 'msisdn', '') or getattr(sim, 'iccid', '')} (ASSET-{sim_fs_id})",
                                    "description": (
                                        f"<p>En NetBox la tarjeta SIM <b>{getattr(sim, 'msisdn', '') or getattr(sim, 'iccid', '')}</b> "
                                        f"(<code>ASSET-{sim_fs_id}</code>) ha sido reasignada al router "
                                        f"<b>{dev.name}</b> (<code>ASSET-{router_fs_id}</code>).</p>"
                                        f"<p>Se ha creado automáticamente la nueva relación CMDB en Freshservice, pero "
                                        f"persiste una relación anterior con: <b>{old_list}</b>.</p>"
                                        f"<p>Revisar y eliminar la relación CMDB obsoleta si procede.</p>"
                                    ),
                                    "category": "Infraestructura",
                                    "status": 2,
                                    "priority": 1,
                                    "source": 2,
                                    "workspace_id": 2,
                                    "assets": [
                                        {"display_id": sim_fs_id},
                                        {"display_id": router_fs_id},
                                    ],
                                },
                            )
                            ticket_id = (t_res.get("ticket") or t_res).get("id")
                        except Exception as exc:
                            err = f"Ticket cambio router SIM ASSET-{sim_fs_id}: {exc}"
                            errors.append(err)
                            self.log_failure(err)
                    alert_msg = (
                        f"Cambio de router en SIM {getattr(sim, 'msisdn', '')} (ASSET-{sim_fs_id}) -> "
                        f"{dev.name} (ASSET-{router_fs_id}); relación previa con {old_list}. "
                        f"Ticket Freshservice: #{ticket_id}"
                    )
                    cmdb_alerts.append(alert_msg)
                    self.log_warning(alert_msg)

        total_changes = (
            len(sims_created)
            + len(sims_updated)
            + len(sims_retired)
            + len(ips_created)
            + len(ips_updated)
            + len(cmdb_created)
            + len(cmdb_alerts)
            + len(errors)
        )
        lines = [
            f"Sincronización Tarjetas SIM Freshservice <-> NetBox ({'COMMIT' if commit else 'DRY-RUN'})",
            f"- SIMs creadas:             {len(sims_created)}",
            f"- SIMs actualizadas:        {len(sims_updated)}",
            f"- SIMs retiradas (bajas):   {len(sims_retired)}",
            f"- IPs /32 creadas:          {len(ips_created)}",
            f"- IPs /32 estado act.:      {len(ips_updated)}",
            f"- Relaciones CMDB creadas:  {len(cmdb_created)}",
            f"- Avisos cambio de router:  {len(cmdb_alerts)}",
            f"- Errores:                  {len(errors)}",
        ]
        for title, items in (
            ("SIMs creadas", sims_created),
            ("SIMs actualizadas", sims_updated),
            ("SIMs retiradas", sims_retired),
            ("IPs creadas", ips_created),
            ("IPs actualizadas", ips_updated),
            ("Relaciones CMDB creadas", cmdb_created),
            ("Avisos cambio de router", cmdb_alerts),
            ("Errores", errors),
        ):
            if items:
                lines.append(f"\n{title}:\n" + "\n".join(f"  * {m}" for m in items))

        summary = "\n".join(lines)
        self.log_info(summary)

        should_notify = bool(data.get("send_email_notification", True))
        if total_changes > 0 and commit and should_notify and ses_to:
            self._send_email(
                subject=f"[NetBox Sync] Tarjetas SIM Freshservice <-> NetBox: {total_changes} cambio(s)",
                body=summary,
                from_email=ses_from,
                to_emails=ses_to,
                region=ses_region,
            )
            self.log_info(f"Informe enviado por AWS SES a {', '.join(ses_to)}.")

        return summary
