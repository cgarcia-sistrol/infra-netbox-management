"""Script operativo para carga inicial y sincronización de Sites NetBox <-> Freshservice Locations."""

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Set

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from freshservice_sync.client import FreshserviceClient
from freshservice_sync.locations_sync import (
    DEFAULT_IGNORED_LOCATION_IDS,
    initialize_sync_flags,
    reconcile_locations,
)
from netbox_core.client import NetBoxClient


def _parse_ignored_ids(raw: str) -> Set[int]:
    return {int(tok.strip()) for tok in raw.split(",") if tok.strip()}


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Sincroniza freshservice_location_id y sync_with_freshservice entre NetBox Sites y Freshservice Locations."
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Aplica cambios reales en NetBox/Freshservice (sin este flag corre en dry-run).",
    )
    parser.add_argument(
        "--init-sync-flags",
        action="store_true",
        help="Crea sync_with_freshservice e inicializa True en sites enlazados y False en no enlazados.",
    )
    parser.add_argument(
        "--create-missing",
        action="store_true",
        help="Crea en Freshservice los Sites de NetBox que no tengan ubicación coincidente.",
    )
    parser.add_argument(
        "--import-from-freshservice",
        action="store_true",
        help="Importa en NetBox las ubicaciones elegibles de Freshservice que no tengan Site.",
    )
    parser.add_argument(
        "--ignored-ids",
        type=str,
        default=",".join(str(i) for i in sorted(DEFAULT_IGNORED_LOCATION_IDS)),
        help="Lista CSV de IDs de Freshservice a ignorar.",
    )
    parser.add_argument(
        "--json-out",
        type=str,
        default=None,
        help="Ruta opcional para exportar el reporte completo en JSON.",
    )
    args = parser.parse_args()

    dry_run = not args.apply
    mode = "DRY-RUN" if dry_run else "APPLY"
    nb_client = NetBoxClient()

    if args.init_sync_flags:
        res = initialize_sync_flags(nb_client=nb_client, dry_run=dry_run)
        print(f"=== Inicialización sync_with_freshservice [{mode}] ===")
        print(f"Custom Field creado: {res['sync_cf_created']}")
        print(f"Actualizados:        {len(res['updated'])}")
        print(f"Sin cambios:         {res['unchanged']}")
        true_count = sum(1 for u in res["updated"] if u["new_value"] is True)
        false_count = sum(1 for u in res["updated"] if u["new_value"] is False)
        print(f"  -> True:  {true_count}")
        print(f"  -> False: {false_count}")
        if args.json_out:
            with open(args.json_out, "w", encoding="utf-8") as f:
                json.dump(res, f, ensure_ascii=False, indent=2)
        return 0

    fs_client = FreshserviceClient()
    ignored_ids = _parse_ignored_ids(args.ignored_ids)

    report = reconcile_locations(
        nb_client=nb_client,
        fs_client=fs_client,
        dry_run=dry_run,
        create_missing=args.create_missing,
        import_new_from_freshservice=args.import_from_freshservice,
        ignored_location_ids=ignored_ids,
    )

    print(f"=== Sincronización NetBox Sites <-> Freshservice Locations [{mode}] ===")
    print(f"Custom Field ID creado:           {report.cf_created}")
    print(f"Custom Field Sync creado:         {report.sync_cf_created}")
    print(f"Enlazados (ID asignado):          {len(report.linked)}")
    print(f"Renombrados en NetBox:            {len(report.renamed_in_netbox)}")
    print(f"Importados a NetBox:              {len(report.imported_to_netbox)}")
    print(f"Creados en Freshservice:          {len(report.created_in_freshservice)}")
    print(f"Sin cambios:                      {len(report.unchanged)}")
    print(f"Colisiones bloqueadas:            {len(report.collisions)}")
    print(f"Sites NetBox sin match FS:        {len(report.unmatched_netbox_sites)}")
    print(f"IDs rotos (no existen en FS):     {len(report.missing_in_freshservice)}")
    print(f"Locations FS omitidas (regla):    {len(report.skipped_freshservice_locations)}")
    print(f"Locations FS sin Site en NetBox:  {len(report.unmatched_freshservice_locations)}")

    if report.collisions:
        print("\n--- Colisiones bloqueadas ---")
        for item in report.collisions:
            print(f"  - {item}")

    if report.unmatched_netbox_sites:
        print("\n--- Sites NetBox sin ubicación en Freshservice ---")
        for item in report.unmatched_netbox_sites:
            print(f"  - [{item['site_id']}] {item['site_name']}")

    if report.unmatched_freshservice_locations:
        print("\n--- Locations Freshservice elegibles sin Site en NetBox ---")
        for item in report.unmatched_freshservice_locations:
            print(f"  - [{item['fs_id']}] {item['fs_name']}")

    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as f:
            json.dump(asdict(report), f, ensure_ascii=False, indent=2)
        print(f"\nReporte guardado en: {args.json_out}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
