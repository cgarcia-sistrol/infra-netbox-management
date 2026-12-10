"""Script operativo para sincronización NetBox -> Freshservice CMDB (Roles, Products, Assets)."""

import argparse
from collections import Counter
from dataclasses import asdict
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from freshservice_sync.assets_sync import reconcile_assets
from freshservice_sync.client import FreshserviceClient
from netbox_core.client import NetBoxClient


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Sincroniza Roles, Products y Devices de NetBox hacia Freshservice CMDB."
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Aplica cambios reales en NetBox y Freshservice (sin este flag corre en dry-run).",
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
    fs_client = FreshserviceClient()
    report = reconcile_assets(
        nb_client=nb_client,
        fs_client=fs_client,
        dry_run=dry_run,
    )

    print(f"=== Sincronización NetBox -> Freshservice CMDB [{mode}] ===")
    print(f"Custom Fields creados:            {len(report.cfs_created)} {report.cfs_created or ''}")
    print(f"Roles enlazados:                  {len(report.roles_linked)}")
    print(f"Products enlazados (existentes):  {len(report.products_linked)}")
    print(f"Products creados en Fresh:        {len(report.products_created)}")
    print(f"Assets creados en Fresh:          {len(report.assets_created)}")
    print(f"Assets actualizados en Fresh:     {len(report.assets_updated)}")
    print(f"Assets solo enlazados en NetBox:  {len(report.assets_linked_only)}")
    print(f"Assets sin cambios:               {len(report.assets_unchanged)}")
    print(f"Huérfanos (Retired / detectados): {len(report.assets_retired_orphans)}")
    print(f"Devices omitidos:                 {len(report.devices_skipped)}")
    print(f"Errores:                          {len(report.errors)}")

    if report.roles_linked:
        print("\n--- Roles enlazados ---")
        for r in report.roles_linked:
            print(f"  - [{r['role_id']}] {r['role_name']} -> FS AssetType {r['asset_type_id']}")

    if report.products_linked:
        print("\n--- Products enlazados (ya existentes en Freshservice) ---")
        for p in report.products_linked:
            print(
                f"  - [{p['device_type_id']}] {p['manufacturer']} {p['model']} "
                f"-> FS Product {p['product_id']} ({p['product_name']})"
            )

    if report.products_created:
        print("\n--- Products a crear / creados en Freshservice ---")
        for p in report.products_created:
            print(
                f"  - [{p['device_type_id']}] {p['manufacturer']} {p['model']} "
                f"(AssetType {p['asset_type_id']}) -> FS Product {p['product_id']}"
            )

    if report.assets_created:
        print(f"\n--- Muestra Assets creados ({len(report.assets_created)}) ---")
        for a in report.assets_created[:15]:
            print(
                f"  - [{a['device_id']}] {a['device_name']} "
                f"(AssetType {a['asset_type_id']}, Loc {a['location_id']}) -> FS {a['display_id']}"
            )
        if len(report.assets_created) > 15:
            print(f"  ... y {len(report.assets_created) - 15} más.")

    if report.assets_updated:
        print(f"\n--- Assets actualizados ({len(report.assets_updated)}) ---")
        for a in report.assets_updated[:15]:
            print(
                f"  - [{a['device_id']}] {a['device_name']} (FS {a['display_id']}) "
                f"campos={a['changed_fields']}"
            )

    if report.assets_retired_orphans:
        print("\n--- Huérfanos en Freshservice (borrados de NetBox) ---")
        for o in report.assets_retired_orphans:
            estado = "ya Retired" if o["already_retired"] else f"{o['previous_state']} -> Retired"
            print(
                f"  - FS {o['display_id']} '{o['name']}' (netbox_id={o['netbox_id']}): {estado}"
            )

    if report.devices_skipped:
        reasons = Counter(d["reason"] for d in report.devices_skipped)
        print(f"\n--- Devices omitidos por motivo: {dict(reasons)} ---")
        for d in report.devices_skipped[:15]:
            print(f"  - [{d['device_id']}] {d['device_name']}: {d['reason']}")

    if report.errors:
        print("\n--- Errores ---")
        for e in report.errors:
            print(f"  - [{e['device_id']}] {e['device_name']}: {e['error']}")

    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as f:
            json.dump(asdict(report), f, ensure_ascii=False, indent=2)
        print(f"\nReporte guardado en: {args.json_out}")

    return 1 if report.errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
