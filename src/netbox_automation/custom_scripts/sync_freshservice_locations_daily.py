"""NetBox Custom Script: Sincronización diaria Freshservice Locations -> NetBox Sites.

Ejecución programada (interval=1440 min) bajo usuario svc-freshservice-sync.
- Excluye automáticamente agencias raíz (parent_location_id=None con hijos).
- Excluye IDs en FRESHSERVICE_IGNORED_LOCATION_IDS.
- Crea Sites nuevos (status='active', slug kebab-case, sync_with_freshservice=True).
- Actualiza Site.name si cambió en Freshservice (preservando slug, sin sobrescribir colisiones).
- Envía informe por AWS SESv2 solo si hubo cambios y commit=True.
"""

import os
import re
import time
import unicodedata
from typing import Any, Dict, List, Optional, Set
import requests

try:
    from extras.scripts import BooleanVar, Script  # type: ignore
    from dcim.models import Region, Site  # type: ignore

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

    Site = None  # type: ignore
    Region = None  # type: ignore


CF_ID = "freshservice_location_id"
CF_SYNC = "sync_with_freshservice"
DEFAULT_IGNORED_IDS = "53000219539,53000219526,53000219543,53000219549"


def _normalize(name: str) -> str:
    return name.strip().casefold()


def _slugify_kebab(name: str) -> str:
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")
    return slug or "site"


def _unique_slug(base_slug: str, existing_slugs: Set[str]) -> str:
    if base_slug not in existing_slugs:
        return base_slug
    idx = 2
    while f"{base_slug}-{idx}" in existing_slugs:
        idx += 1
    return f"{base_slug}-{idx}"


def _parse_csv_ints(raw: str) -> Set[int]:
    return {int(tok.strip()) for tok in raw.split(",") if tok.strip()}


def _resolve_region_name(loc: Dict[str, Any], fs_by_id: Dict[int, Dict[str, Any]]) -> Optional[str]:
    visited: Set[int] = set()
    cur = loc
    while cur.get("parent_location_id") is not None:
        pid = int(cur["parent_location_id"])
        if pid in visited or pid not in fs_by_id:
            break
        visited.add(pid)
        cur = fs_by_id[pid]
    if cur["id"] == loc["id"]:
        return None
    root_name = str(cur.get("name", "")).strip()
    if root_name.lower().endswith(" agency"):
        return root_name[: -len(" agency")].strip()
    return root_name or None


def fetch_freshservice_locations(domain: str, api_key: str, timeout: int = 30) -> List[Dict[str, Any]]:
    """Obtiene todas las ubicaciones de Freshservice API v2 con paginación y backoff 429."""
    base_url = domain if domain.startswith(("http://", "https://")) else f"https://{domain}"
    base_url = base_url.rstrip("/")
    session = requests.Session()
    session.auth = (api_key, "X")
    session.headers.update({"Accept": "application/json"})

    locations: List[Dict[str, Any]] = []
    page = 1
    while True:
        url = f"{base_url}/api/v2/locations"
        resp = None
        for attempt in range(4):
            resp = session.get(url, params={"per_page": 100, "page": page}, timeout=timeout)
            if resp.status_code == 429 and attempt < 3:
                retry_after = int(resp.headers.get("Retry-After", 2 ** (attempt + 1)))
                time.sleep(retry_after)
                continue
            break
        if resp is None or not resp.ok:
            status = resp.status_code if resp is not None else "N/A"
            raise RuntimeError(f"Error consultando Freshservice API ({status})")
        batch = resp.json().get("locations", [])
        if not batch:
            break
        locations.extend(batch)
        if len(batch) < 100:
            break
        page += 1
    return locations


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


class SyncFreshserviceLocationsDaily(Script):
    """Sincronización diaria Freshservice Locations -> NetBox Sites con notificación SES."""

    class Meta:
        name = "Sync Freshservice Locations (Daily)"
        description = (
            "Importa ubicaciones nuevas y actualiza nombres desde Freshservice hacia NetBox. "
            "Envía informe por AWS SES solo cuando hay cambios."
        )
        commit_default = True

    send_email_notification = BooleanVar(
        description="Enviar correo por AWS SES si se producen cambios o colisiones.",
        default=True,
        required=False,
    )

    def _get_site_model(self) -> Any:
        return Site

    def _get_region_model(self) -> Any:
        return Region

    def _fetch_locations(self, domain: str, api_key: str) -> List[Dict[str, Any]]:
        return fetch_freshservice_locations(domain=domain, api_key=api_key)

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
            raise RuntimeError("Faltan variables de entorno FRESHSERVICE_DOMAIN o FRESHSERVICE_API_KEY.")

        ignored_ids = _parse_csv_ints(os.getenv("FRESHSERVICE_IGNORED_LOCATION_IDS", DEFAULT_IGNORED_IDS))
        ses_region = os.getenv("SES_REGION", "eu-west-1").strip()
        ses_from = os.getenv("SES_FROM_EMAIL", "infra.it@edison.es").strip()
        ses_to = [e.strip() for e in os.getenv("SES_TO_EMAILS", "carlos.garciapastor@edison.es").split(",") if e.strip()]

        fs_locations = self._fetch_locations(domain, api_key)
        fs_by_id: Dict[int, Dict[str, Any]] = {int(loc["id"]): loc for loc in fs_locations}
        parent_ids: Set[int] = {
            int(loc["parent_location_id"])
            for loc in fs_locations
            if loc.get("parent_location_id") is not None
        }

        site_model = self._get_site_model()
        region_model = self._get_region_model()

        nb_sites = list(site_model.objects.all())
        nb_regions = {_normalize(r.name): r for r in region_model.objects.all()}

        sites_by_fs_id: Dict[int, Any] = {}
        sites_by_norm: Dict[str, List[Any]] = {}
        existing_slugs: Set[str] = set()

        for s in nb_sites:
            existing_slugs.add(s.slug)
            sites_by_norm.setdefault(_normalize(s.name), []).append(s)
            fs_id = (s.custom_field_data or {}).get(CF_ID)
            if fs_id is not None:
                sites_by_fs_id[int(fs_id)] = s

        created: List[str] = []
        renamed: List[str] = []
        linked: List[str] = []
        unlinked_orphans: List[str] = []
        collisions: List[str] = []

        for loc in fs_locations:
            loc_id = int(loc["id"])
            loc_name = str(loc["name"]).strip()

            if loc.get("parent_location_id") is None and loc_id in parent_ids:
                continue
            if loc_id in ignored_ids:
                continue

            if loc_id in sites_by_fs_id:
                site = sites_by_fs_id[loc_id]
                if (site.custom_field_data or {}).get(CF_SYNC) is False:
                    continue
                if site.name != loc_name:
                    other_conflicts = [s for s in sites_by_norm.get(_normalize(loc_name), []) if s.id != site.id]
                    if other_conflicts:
                        msg = f"Colisión renombrando Site [{site.id}] '{site.name}' -> '{loc_name}' (ya existe en NetBox)."
                        collisions.append(msg)
                        self.log_warning(msg)
                        continue
                    old_name = site.name
                    site.name = loc_name
                    if commit:
                        site.save()
                    msg = f"Renombrado Site [{site.id}]: '{old_name}' -> '{loc_name}' (FS ID {loc_id}, slug preservado: {site.slug})"
                    renamed.append(msg)
                    self.log_success(msg)
                continue

            norm_matches = sites_by_norm.get(_normalize(loc_name), [])
            if len(norm_matches) == 1:
                site = norm_matches[0]
                existing_fs_id = (site.custom_field_data or {}).get(CF_ID)
                if existing_fs_id is not None and int(existing_fs_id) != loc_id:
                    msg = f"Colisión: Site [{site.id}] '{site.name}' ya enlazado a FS ID {existing_fs_id}, no a {loc_id}."
                    collisions.append(msg)
                    self.log_warning(msg)
                    continue
                site.custom_field_data = dict(site.custom_field_data or {})
                site.custom_field_data[CF_ID] = loc_id
                site.custom_field_data[CF_SYNC] = True
                old_name = site.name
                if site.name != loc_name:
                    site.name = loc_name
                    renamed.append(f"Renombrado al enlazar Site [{site.id}]: '{old_name}' -> '{loc_name}' (FS ID {loc_id})")
                if commit:
                    site.save()
                sites_by_fs_id[loc_id] = site
                msg = f"Enlazado Site [{site.id}] '{site.name}' -> FS ID {loc_id}"
                linked.append(msg)
                self.log_success(msg)
                continue

            if len(norm_matches) > 1:
                msg = f"Colisión: múltiples Sites en NetBox coinciden con '{loc_name}' (FS ID {loc_id})."
                collisions.append(msg)
                self.log_warning(msg)
                continue

            slug = _unique_slug(_slugify_kebab(loc_name), existing_slugs)
            existing_slugs.add(slug)
            region_name = _resolve_region_name(loc, fs_by_id)
            region_obj = nb_regions.get(_normalize(region_name)) if region_name else None

            new_site = site_model(
                name=loc_name,
                slug=slug,
                status="active",
                region=region_obj,
                custom_field_data={CF_ID: loc_id, CF_SYNC: True},
            )
            if commit:
                new_site.save()
            sites_by_fs_id[loc_id] = new_site
            sites_by_norm.setdefault(_normalize(loc_name), []).append(new_site)
            msg = f"Creado Site '{loc_name}' (slug={slug}, region={region_name or 'None'}, FS ID {loc_id})"
            created.append(msg)
            self.log_success(msg)

        if fs_by_id:
            for fs_id, site in list(sites_by_fs_id.items()):
                if fs_id not in fs_by_id:
                    site.custom_field_data = dict(site.custom_field_data or {})
                    site.custom_field_data[CF_ID] = None
                    site.custom_field_data[CF_SYNC] = False
                    if commit:
                        site.save()
                    msg = f"Desenlazado Site [{site.id}] '{site.name}' (FS ID {fs_id} ya no existe en Freshservice; sync=False)"
                    unlinked_orphans.append(msg)
                    self.log_warning(msg)

        total_changes = len(created) + len(renamed) + len(linked) + len(unlinked_orphans) + len(collisions)
        lines = [
            f"Sincronización Freshservice -> NetBox ({'COMMIT' if commit else 'DRY-RUN'})",
            f"- Creados en NetBox:  {len(created)}",
            f"- Enlazados:          {len(linked)}",
            f"- Renombrados:        {len(renamed)}",
            f"- Desenlazados (baja FS): {len(unlinked_orphans)}",
            f"- Colisiones:         {len(collisions)}",
        ]
        if created:
            lines.append("\nAltas:\n" + "\n".join(f"  * {m}" for m in created))
        if linked:
            lines.append("\nEnlazados:\n" + "\n".join(f"  * {m}" for m in linked))
        if renamed:
            lines.append("\nRenombrados:\n" + "\n".join(f"  * {m}" for m in renamed))
        if unlinked_orphans:
            lines.append("\nDesenlazados (eliminados en Freshservice):\n" + "\n".join(f"  * {m}" for m in unlinked_orphans))
        if collisions:
            lines.append("\nColisiones:\n" + "\n".join(f"  * {m}" for m in collisions))

        summary = "\n".join(lines)
        self.log_info(summary)

        should_notify = bool(data.get("send_email_notification", True))
        if total_changes > 0 and commit and should_notify and ses_to:
            subject = f"[NetBox Sync] Freshservice -> NetBox: {total_changes} cambio(s)"
            self._send_email(
                subject=subject,
                body=summary,
                from_email=ses_from,
                to_emails=ses_to,
                region=ses_region,
            )
            self.log_info(f"Informe enviado por AWS SES a {', '.join(ses_to)}.")

        return summary
