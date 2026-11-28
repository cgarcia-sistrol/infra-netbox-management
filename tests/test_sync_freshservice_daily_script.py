"""Tests unitarios para el Custom Script diario Freshservice -> NetBox."""

from typing import Any, Dict, List, Optional
import pytest

from netbox_automation.custom_scripts.sync_freshservice_locations_daily import (
    CF_ID,
    CF_SYNC,
    SyncFreshserviceLocationsDaily,
)


class FakeRegion:
    def __init__(self, region_id: int, name: str) -> None:
        self.id = region_id
        self.name = name


class FakeSite:
    _seq = 100

    def __init__(
        self,
        name: str,
        slug: str,
        status: str = "active",
        region: Optional[FakeRegion] = None,
        custom_field_data: Optional[Dict[str, Any]] = None,
        site_id: Optional[int] = None,
    ) -> None:
        if site_id is None:
            FakeSite._seq += 1
            site_id = FakeSite._seq
        self.id = site_id
        self.name = name
        self.slug = slug
        self.status = status
        self.region = region
        self.custom_field_data = dict(custom_field_data or {})
        self.saved = False

    def save(self) -> None:
        self.saved = True


class FakeManager:
    def __init__(self, items: List[Any]) -> None:
        self._items = items

    def all(self) -> List[Any]:
        return list(self._items)


class FakeSiteModel:
    def __init__(self, items: List[FakeSite]) -> None:
        self.objects = FakeManager(items)
        self.created_instances: List[FakeSite] = []

    def __call__(self, **kwargs: Any) -> FakeSite:
        inst = FakeSite(**kwargs)
        self.created_instances.append(inst)
        return inst


class FakeRegionModel:
    def __init__(self, items: List[FakeRegion]) -> None:
        self.objects = FakeManager(items)


class TestableDailyScript(SyncFreshserviceLocationsDaily):
    def __init__(
        self,
        fs_locations: List[Dict[str, Any]],
        site_model: FakeSiteModel,
        region_model: FakeRegionModel,
    ) -> None:
        super().__init__()
        self._fs_locations = fs_locations
        self._site_model = site_model
        self._region_model = region_model
        self.sent_emails: List[Dict[str, Any]] = []

    def _get_site_model(self) -> Any:
        return self._site_model

    def _get_region_model(self) -> Any:
        return self._region_model

    def _fetch_locations(self, domain: str, api_key: str) -> List[Dict[str, Any]]:
        return self._fs_locations

    def _send_email(
        self, subject: str, body: str, from_email: str, to_emails: List[str], region: str
    ) -> Any:
        self.sent_emails.append(
            {"subject": subject, "body": body, "from": from_email, "to": to_emails, "region": region}
        )
        return {"MessageId": "fake-msg-id"}


def test_daily_script_imports_leaf_renames_and_sends_email_on_changes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FRESHSERVICE_DOMAIN", "edisonnextspain.freshservice.com")
    monkeypatch.setenv("FRESHSERVICE_API_KEY", "dummy")
    monkeypatch.setenv("FRESHSERVICE_IGNORED_LOCATION_IDS", "99")
    monkeypatch.setenv("SES_TO_EMAILS", "carlos.garciapastor@edison.es")

    existing_site = FakeSite(
        site_id=1,
        name="Delegacion Almeria Old",
        slug="delegacion-almeria",
        custom_field_data={CF_ID: 20, CF_SYNC: True},
    )
    site_model = FakeSiteModel([existing_site])
    region_model = FakeRegionModel([FakeRegion(6, "Mid South")])
    fs_locs = [
        {"id": 10, "name": "Mid South Agency", "parent_location_id": None},
        {"id": 20, "name": "Delegación Almería", "parent_location_id": 10},
        {"id": 30, "name": "ESE Las Gabias", "parent_location_id": 20},
        {"id": 99, "name": "Tesiin", "parent_location_id": None},
    ]

    script = TestableDailyScript(fs_locs, site_model, region_model)
    script.run(data={"send_email_notification": True}, commit=True)

    assert existing_site.name == "Delegación Almería"
    assert existing_site.slug == "delegacion-almeria"
    assert existing_site.saved is True
    assert len(site_model.created_instances) == 1
    new_site = site_model.created_instances[0]
    assert new_site.name == "ESE Las Gabias"
    assert new_site.slug == "ese-las-gabias"
    assert new_site.status == "active"
    assert new_site.region.name == "Mid South"
    assert new_site.custom_field_data == {CF_ID: 30, CF_SYNC: True}
    assert len(script.sent_emails) == 1


def test_daily_script_does_not_send_email_when_no_changes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FRESHSERVICE_DOMAIN", "edisonnextspain.freshservice.com")
    monkeypatch.setenv("FRESHSERVICE_API_KEY", "dummy")
    monkeypatch.setenv("FRESHSERVICE_IGNORED_LOCATION_IDS", "")

    existing_site = FakeSite(
        site_id=1,
        name="Delegación Almería",
        slug="delegacion-almeria",
        custom_field_data={CF_ID: 20, CF_SYNC: True},
    )
    site_model = FakeSiteModel([existing_site])
    region_model = FakeRegionModel([])
    fs_locs = [{"id": 20, "name": "Delegación Almería", "parent_location_id": None}]

    script = TestableDailyScript(fs_locs, site_model, region_model)
    script.run(data={"send_email_notification": True}, commit=True)

    assert len(script.sent_emails) == 0
    assert existing_site.saved is False


def test_daily_script_skips_site_with_sync_flag_false(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FRESHSERVICE_DOMAIN", "edisonnextspain.freshservice.com")
    monkeypatch.setenv("FRESHSERVICE_API_KEY", "dummy")
    monkeypatch.setenv("FRESHSERVICE_IGNORED_LOCATION_IDS", "")

    opt_out_site = FakeSite(
        site_id=1,
        name="Nombre Local NetBox",
        slug="nombre-local-netbox",
        custom_field_data={CF_ID: 20, CF_SYNC: False},
    )
    site_model = FakeSiteModel([opt_out_site])
    region_model = FakeRegionModel([])
    fs_locs = [{"id": 20, "name": "Nombre Distinto en Fresh", "parent_location_id": None}]

    script = TestableDailyScript(fs_locs, site_model, region_model)
    script.run(data={"send_email_notification": True}, commit=True)

    assert opt_out_site.name == "Nombre Local NetBox"
    assert opt_out_site.saved is False
    assert len(script.sent_emails) == 0


def test_daily_script_unlinks_orphan_when_deleted_in_freshservice(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FRESHSERVICE_DOMAIN", "edisonnextspain.freshservice.com")
    monkeypatch.setenv("FRESHSERVICE_API_KEY", "dummy")
    monkeypatch.setenv("FRESHSERVICE_IGNORED_LOCATION_IDS", "")
    monkeypatch.setenv("SES_TO_EMAILS", "carlos.garciapastor@edison.es")

    orphan_site = FakeSite(
        site_id=85,
        name="NemertMinds Algete",
        slug="nemertminds-algete",
        custom_field_data={CF_ID: 53000266019, CF_SYNC: True},
    )
    active_site = FakeSite(
        site_id=1,
        name="Delegación Almería",
        slug="delegacion-almeria",
        custom_field_data={CF_ID: 20, CF_SYNC: True},
    )
    site_model = FakeSiteModel([orphan_site, active_site])
    region_model = FakeRegionModel([])
    fs_locs = [{"id": 20, "name": "Delegación Almería", "parent_location_id": None}]

    script = TestableDailyScript(fs_locs, site_model, region_model)
    script.run(data={"send_email_notification": True}, commit=True)

    assert orphan_site.saved is True
    assert orphan_site.custom_field_data[CF_ID] is None
    assert orphan_site.custom_field_data[CF_SYNC] is False
    assert active_site.saved is False
    assert len(script.sent_emails) == 1
    assert "Desenlazado Site [85]" in script.sent_emails[0]["body"]
