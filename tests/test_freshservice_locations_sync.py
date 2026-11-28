"""Tests unitarios para la reconciliación NetBox Sites <-> Freshservice Locations."""

from typing import Any, Dict, List, Optional
from freshservice_sync.locations_sync import (
    CF_NAME,
    CF_SYNC_NAME,
    ensure_freshservice_location_cf,
    ensure_sync_flag_cf,
    initialize_sync_flags,
    is_root_agency,
    reconcile_locations,
    slugify_kebab,
)


class FakeNetBoxClient:
    def __init__(
        self,
        sites: List[Dict[str, Any]],
        regions: Optional[List[Dict[str, Any]]] = None,
        existing_cfs: Optional[set[str]] = None,
    ) -> None:
        self.sites = sites
        self.regions = regions or []
        self.existing_cfs = set(existing_cfs) if existing_cfs is not None else {CF_NAME, CF_SYNC_NAME}
        self.posts: List[Dict[str, Any]] = []
        self.patches: List[Dict[str, Any]] = []
        self._next_site_id = 1000

    def get(self, endpoint: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        if endpoint == "extras/custom-fields" and params:
            name = params.get("name")
            return {"results": [{"id": 1, "name": name}] if name in self.existing_cfs else []}
        return {"results": []}

    def post(self, endpoint: str, data: Dict[str, Any]) -> Dict[str, Any]:
        self.posts.append({"endpoint": endpoint, "data": data})
        if endpoint == "extras/custom-fields":
            self.existing_cfs.add(data["name"])
            return {"id": 99, **data}
        if endpoint == "dcim/sites":
            self._next_site_id += 1
            created = {"id": self._next_site_id, **data}
            self.sites.append(created)
            return created
        return {"id": 99, **data}

    def patch(self, endpoint: str, object_id: int, data: Dict[str, Any]) -> Dict[str, Any]:
        self.patches.append({"endpoint": endpoint, "id": object_id, "data": data})
        for site in self.sites:
            if site["id"] == object_id:
                if "name" in data:
                    site["name"] = data["name"]
                if "custom_fields" in data:
                    site.setdefault("custom_fields", {}).update(data["custom_fields"])
                return site
        return {}

    def get_all(self, endpoint: str, params: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        if endpoint == "dcim/sites":
            return self.sites
        if endpoint == "dcim/regions":
            return self.regions
        return []


class FakeFreshserviceClient:
    def __init__(self, locations: List[Dict[str, Any]]) -> None:
        self.locations = locations
        self.created: List[Dict[str, Any]] = []
        self._next_id = 500

    def get_locations(self, per_page: int = 100) -> List[Dict[str, Any]]:
        return self.locations

    def create_location(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        self._next_id += 1
        loc = {"id": self._next_id, **payload}
        self.created.append(loc)
        self.locations.append(loc)
        return loc


def test_ensure_cf_creates_when_missing() -> None:
    nb = FakeNetBoxClient(sites=[], existing_cfs=set())

    created_id = ensure_freshservice_location_cf(nb, dry_run=False)
    created_sync = ensure_sync_flag_cf(nb, dry_run=False)

    assert created_id is True
    assert created_sync is True
    assert {p["data"]["name"] for p in nb.posts} == {CF_NAME, CF_SYNC_NAME}


def test_slugify_kebab_normalizes_accents_and_symbols() -> None:
    assert slugify_kebab("Oficina Madrid - Velázquez") == "oficina-madrid-velazquez"
    assert slugify_kebab("ESE Las Gabias") == "ese-las-gabias"
    assert slugify_kebab("Delegación España / Ñ") == "delegacion-espana-n"


def test_is_root_agency_excludes_only_root_parents() -> None:
    agency = {"id": 10, "name": "Mid South Agency", "parent_location_id": None}
    almeria = {"id": 20, "name": "Delegación Almería", "parent_location_id": 10}
    gabias = {"id": 30, "name": "ESE Las Gabias", "parent_location_id": 20}
    parent_ids = {10, 20}

    assert is_root_agency(agency, parent_ids) is True
    assert is_root_agency(almeria, parent_ids) is False
    assert is_root_agency(gabias, parent_ids) is False


def test_initialize_sync_flags_sets_true_for_linked_and_false_for_unlinked() -> None:
    nb = FakeNetBoxClient(
        sites=[
            {"id": 1, "name": "Almería", "custom_fields": {CF_NAME: 20, CF_SYNC_NAME: None}},
            {"id": 82, "name": "Madrid CPD", "custom_fields": {CF_NAME: None, CF_SYNC_NAME: None}},
        ],
        existing_cfs={CF_NAME},
    )

    res = initialize_sync_flags(nb, dry_run=False)

    assert res["sync_cf_created"] is True
    assert len(res["updated"]) == 2
    assert nb.sites[0]["custom_fields"][CF_SYNC_NAME] is True
    assert nb.sites[1]["custom_fields"][CF_SYNC_NAME] is False


def test_reconcile_links_and_renames_preserving_slug() -> None:
    nb = FakeNetBoxClient(
        sites=[
            {
                "id": 1,
                "name": "madrid hq",
                "slug": "madrid-hq-original",
                "custom_fields": {CF_NAME: None},
            }
        ]
    )
    fs = FakeFreshserviceClient(locations=[{"id": 42, "name": "Madrid HQ", "parent_location_id": None}])

    report = reconcile_locations(nb, fs, dry_run=False, ignored_location_ids=set())

    assert len(report.linked) == 1
    assert len(report.renamed_in_netbox) == 1
    assert nb.sites[0]["name"] == "Madrid HQ"
    assert nb.sites[0]["slug"] == "madrid-hq-original"
    assert nb.sites[0]["custom_fields"][CF_NAME] == 42
    assert nb.sites[0]["custom_fields"][CF_SYNC_NAME] is True


def test_reconcile_imports_leaf_and_skips_root_agency_and_ignored() -> None:
    nb = FakeNetBoxClient(
        sites=[
            {
                "id": 1,
                "name": "Delegación Almería",
                "slug": "delegacion-almeria",
                "custom_fields": {CF_NAME: 20, CF_SYNC_NAME: True},
            }
        ],
        regions=[{"id": 6, "name": "Mid South"}],
    )
    fs = FakeFreshserviceClient(
        locations=[
            {"id": 10, "name": "Mid South Agency", "parent_location_id": None},
            {"id": 20, "name": "Delegación Almería", "parent_location_id": 10},
            {"id": 30, "name": "ESE Las Gabias", "parent_location_id": 20},
            {"id": 99, "name": "Tesiin", "parent_location_id": None},
        ]
    )

    report = reconcile_locations(
        nb,
        fs,
        dry_run=False,
        import_new_from_freshservice=True,
        ignored_location_ids={99},
    )

    assert len(report.skipped_freshservice_locations) == 2
    assert len(report.imported_to_netbox) == 1
    imported = nb.sites[1]
    assert imported["name"] == "ESE Las Gabias"
    assert imported["slug"] == "ese-las-gabias"
    assert imported["status"] == "active"
    assert imported["region"] == 6
    assert imported["custom_fields"][CF_NAME] == 30
    assert imported["custom_fields"][CF_SYNC_NAME] is True


def test_reconcile_blocks_collision_with_existing_netbox_site() -> None:
    nb = FakeNetBoxClient(
        sites=[
            {"id": 1, "name": "HQ Old", "slug": "hq-old", "custom_fields": {CF_NAME: 10}},
            {"id": 2, "name": "Madrid HQ", "slug": "madrid-hq", "custom_fields": {CF_NAME: None}},
        ]
    )
    fs = FakeFreshserviceClient(locations=[{"id": 10, "name": "Madrid HQ", "parent_location_id": None}])

    report = reconcile_locations(nb, fs, dry_run=False, ignored_location_ids=set())

    assert len(report.collisions) == 2
    assert nb.sites[0]["name"] == "HQ Old"
    assert len(nb.patches) == 0


def test_reconcile_dry_run_makes_no_writes() -> None:
    nb = FakeNetBoxClient(
        sites=[{"id": 1, "name": "Valencia", "slug": "valencia", "custom_fields": {CF_NAME: None}}],
        existing_cfs=set(),
    )
    fs = FakeFreshserviceClient(locations=[{"id": 77, "name": "Valencia", "parent_location_id": None}])

    report = reconcile_locations(nb, fs, dry_run=True, create_missing=True, ignored_location_ids=set())

    assert report.cf_created is True
    assert report.sync_cf_created is True
    assert len(report.linked) == 1
    assert len(nb.posts) == 0
    assert len(nb.patches) == 0
    assert len(fs.created) == 0
