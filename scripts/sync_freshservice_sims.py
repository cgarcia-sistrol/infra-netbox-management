#!/usr/bin/env python3
"""Script operativo Fase 2: Sincronización de Tarjetas SIM (4G Line Fixed IP) Freshservice <-> NetBox."""

import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from freshservice_sync.client import FreshserviceClient
from freshservice_sync.sims_sync import reconcile_sims
from netbox_core.client import NetBoxClient


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Importa y reconcilia Tarjetas SIM (4G Line Fixed IP) desde Freshservice hacia NetBox."
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Aplica los cambios reales en NetBox y Freshservice (por defecto corre en dry-run).",
    )
    parser.add_argument(
        "--only-with-ip",
        action="store_true",
        default=True,
        help="Importa solo SIMs con IP fija válida (comportamiento por defecto).",
    )
    parser.add_argument(
        "--include-without-ip",
        action="store_true",
        help="Incluye también las líneas 4G sin IP fija asignada.",
    )
    parser.add_argument(
        "--sync-cmdb",
        action="store_true",
        help="Sincroniza además relaciones CMDB Router <-> SIM (NetBox -> Freshservice).",
    )
    parser.add_argument(
        "--json-out",
        type=str,
        default=None,
        help="Ruta opcional para exportar el reporte completo en JSON.",
    )
    args = parser.parse_args()

    dry_run = not args.apply
    only_with_ip = not args.include_without_ip
    mode = "DRY-RUN" if dry_run else "APPLY"

    nb = NetBoxClient()
    fs = FreshserviceClient()
    report = reconcile_sims(
        nb=nb,
        fs=fs,
        dry_run=dry_run,
        only_with_ip=only_with_ip,
        sync_cmdb_relationships=args.sync_cmdb,
    )

    print(f"=== Sincronización Tarjetas SIM Freshservice <-> NetBox [{mode}] ===")
    print(f"Total assets 4G en Freshservice: {report.total_fs_assets}")
    print(f"Duplicados excluidos:            {len(report.excluded_duplicates)} {report.excluded_duplicates or ''}")
    print(f"Omitidas sin IP fija:            {report.skipped_without_ip}")
    print(f"SIMs sin cambios en NetBox:      {len(report.sims_existing)}")
    print(f"SIMs creadas en NetBox:          {len(report.sims_created)}")
    print(f"SIMs actualizadas en NetBox:     {len(report.sims_updated)}")
    print(f"SIMs marcadas retired (bajas):   {len(report.sims_retired)}")
    print(f"IPs /32 creadas en IPAM:         {len(report.ips_created)}")
    print(f"IPs existentes reutilizadas:     {len(report.ips_reused)}")
    print(f"IPs /32 estado actualizado:      {len(report.ips_status_updated)}")
    print(f"Relaciones CMDB creadas en FS:   {len(report.cmdb_relationships_created)}")
    print(f"Avisos cambio de router (CMDB):  {len(report.cmdb_router_change_alerts)}")
    print(f"Anomalías de ICCID resueltas:    {len(report.iccid_anomalies)}")
    print(f"Ubicaciones FS sin Site NB:      {len(report.unmapped_locations)}")
    print(f"Errores:                         {len(report.errors)}")

    if report.sims_updated:
        print("\n--- SIMs actualizadas ---")
        for u in report.sims_updated:
            print(f"  - FS ASSET-{u['fs_display_id']} ({u['msisdn']}): {u['changed_fields']}")

    if report.cmdb_relationships_created:
        print("\n--- Relaciones CMDB Router <-> SIM creadas ---")
        for r in report.cmdb_relationships_created:
            print(f"  - {r['router_name']} (ASSET-{r['router_fs_id']}) <-> {r['msisdn']} (ASSET-{r['sim_fs_id']})")

    if report.cmdb_router_change_alerts:
        print("\n--- Avisos cambio de router ---")
        for a in report.cmdb_router_change_alerts:
            print(f"  - {a['message']}")

    if report.errors:
        print("\n--- Errores ---")
        for err in report.errors:
            print(f"  - {err}")

    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as f:
            json.dump(asdict(report), f, ensure_ascii=False, indent=2)
        print(f"\nReporte guardado en: {args.json_out}")

    return 1 if report.errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
