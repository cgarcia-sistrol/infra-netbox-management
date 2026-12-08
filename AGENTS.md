# Reglas Operativas — Workspace NetBox

## Servicio NetBox Portal (`../netbox-portal`)
- Para iniciar, detener o reiniciar NetBox Portal, ejecutar **siempre** los scripts en `../netbox-portal/scripts/`:
  - Iniciar: `/home/carlos/projects-ag/netbox-portal/scripts/start.sh`
  - Detener: `/home/carlos/projects-ag/netbox-portal/scripts/stop.sh`
- **Prohibido** arrancar `netbox_portal.app` como proceso daemon manual o matarlo con `fuser`/`kill`.
