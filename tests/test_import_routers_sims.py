"""Tests unitarios para la importación Fase 1 de Routers y SIMs (Freshservice -> NetBox)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from freshservice_sync.routers_sims_import import (
    FS_FIELD_FW,
    FS_FIELD_MAC,
    PHASE1_ROUTERS,
    PHASE1_SIMS,
    build_router_comments,
    map_fs_sim_status,
    normalize_iccid,
    normalize_ipv4_host,
    normalize_msisdn,
    resolve_provider_id,
)


def test_normalize_msisdn():
    assert normalize_msisdn("626888393") == "+34626888393"
    assert normalize_msisdn("663027619 - Milagros Comm Planta") == "+34663027619"
    assert normalize_msisdn("+34 608 498 399") == "+34608498399"


def test_normalize_iccid():
    assert normalize_iccid(8934076700158894531) == "8934076700158894531"
    assert normalize_iccid(" 34566032500228656 ") == "34566032500228656"
    assert normalize_iccid(None) == ""


def test_normalize_ipv4_host():
    assert normalize_ipv4_host("88.28.222.189 ") == "88.28.222.189/32"
    assert normalize_ipv4_host("81.60.210.108/32") == "81.60.210.108/32"
    assert normalize_ipv4_host("invalid-ip") is None
    assert normalize_ipv4_host(None) is None


def test_map_fs_sim_status():
    assert map_fs_sim_status("En uso") == "active"
    assert map_fs_sim_status("En revisión") == "under_review"
    assert map_fs_sim_status("Suspendida") == "suspended"
    assert map_fs_sim_status("Inactivo") == "retired"
    assert map_fs_sim_status("Baja provisional") == "retired"
    assert map_fs_sim_status(None) == "stock"


def test_resolve_provider_id():
    providers = {"telefonica-movistar": 1, "vodafone": 2, "orange": 3}
    assert resolve_provider_id("Telefónica", providers) == 1
    assert resolve_provider_id("Movistar", providers) == 1
    assert resolve_provider_id("Vodafone", providers) == 2
    assert resolve_provider_id("Desconocido", providers) is None


def test_build_router_comments_omits_secrets():
    tf = {FS_FIELD_FW: "7.54", FS_FIELD_MAC: "20:97:27:7F:56:E7"}
    comments = build_router_comments(tf, "Nota operativa")
    assert "Firmware: 7.54" in comments
    assert "MAC: 20:97:27:7F:56:E7" in comments
    assert "Nota operativa" in comments


def test_phase1_catalog_integrity():
    assert len(PHASE1_ROUTERS) == 10
    assert len(PHASE1_SIMS) == 9
    router_fs_ids = {r["fs_display_id"] for r in PHASE1_ROUTERS}
    assert len(router_fs_ids) == 10
    for s in PHASE1_SIMS:
        assert s["router_fs_id"] in router_fs_ids
    # Verificar overrides acordados
    r4404 = next(r for r in PHASE1_ROUTERS if r["fs_display_id"] == 4404)
    assert r4404["site_id"] == 118
    assert r4404["device_type_slug"] == "rutx11"
    s4036 = next(s for s in PHASE1_SIMS if s["fs_display_id"] == 4036)
    assert s4036["status_override"] == "under_review"
