#!/usr/bin/env python3
"""Script operativo Fase 1: Importación de Routers y SIMs asociadas desde Freshservice a NetBox."""

import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from freshservice_sync.client import FreshserviceClient
from freshservice_sync.routers_sims_import import run_phase1_import
from netbox_core.client import NetBoxClient


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Importa los 10 routers y sus 9 SIMs asociadas desde Freshservice hacia NetBox."
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Aplica los cambios reales en NetBox y enlaza netbox_id en Freshservice.",
    )
    parser.add_argument(
        "--json-out",
        type=str,
        default=None,
        help="Ruta opcional para exportar el reporte en JSON.",
    )
    args = parser.parse_args()

    dry_run = not args.apply
    mode = "DRY-RUN" if dry_run else "APPLY"

    nb = NetBoxClient()
    fs = FreshserviceClient()
    report = run_phase1_import(nb=nb, fs=fs, dry_run=dry_run)

    print(f"=== Importación Fase 1 Routers + SIMs [{mode}] ===")
    print(f"Device Types creados:        {len(report.device_types_created)}")
    print(f"Device Types enlazados FS:   {len(report.device_types_linked)}")
    print(f"Routers creados:             {len(report.routers_created)}")
    print(f"Routers ya existentes:       {len(report.routers_existing)}")
    print(f"IPs /32 creadas:             {len(report.ips_created)}")
    print(f"IPs /32 ya existentes:       {len(report.ips_existing)}")
    print(f"SIMs creadas:                {len(report.sims_created)}")
    print(f"SIMs ya existentes:          {len(report.sims_existing)}")
    print(f"Assets FS enlazados (NB ID): {len(report.fs_assets_linked)}")
    print(f"Errores:                     {len(report.errors)}")

    if report.device_types_created:
        print("\n--- Device Types creados ---")
        for dt in report.device_types_created:
            print(f"  - {dt}")

    if report.device_types_linked:
        print("\n--- Device Types enlazados ---")
        for dt in report.device_types_linked:
            print(f"  - {dt}")

    if report.routers_created:
        print("\n--- Routers creados ---")
        for r in report.routers_created:
            print(f"  - FS ASSET-{r['fs_display_id']} -> {r['name']} (NB ID={r.get('nb_id', 'dry-run')}, site={r['site_id']})")

    if report.sims_created:
        print("\n--- SIMs creadas ---")
        for s in report.sims_created:
            print(f"  - FS ASSET-{s['fs_display_id']} -> {s['msisdn']} (ICCID={s['iccid']}, status={s['status']}, NB ID={s.get('nb_id', 'dry-run')})")

    if report.errors:
        print("\n--- Errores ---")
        for e in report.errors:
            print(f"  - {e}")

    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as f:
            json.dump(asdict(report), f, ensure_ascii=False, indent=2)
        print(f"\nReporte guardado en: {args.json_out}")

    return 1 if report.errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
