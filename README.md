# infra-netbox-management

Gestión automatizada e ingesta de la estructura organizativa y componentes de infraestructura en NetBox.

## Requisitos y Ejecución

Gestionado mediante `uv`:

```bash
# Ejecutar tests
uv run pytest

# Ingesta en modo dry-run
uv run python src/ingest_organization.py --dry-run
```

## Documentación y Playbooks (`docs/`)

Este repositorio actúa como **fuente de verdad documental** del workspace multi-repositorio definido en `infra-netbox-management.code-workspace` (`infra-netbox-management`, `netbox-deployment` y `netbox-portal`):

- [Guía del Workspace de los Tres Repositorios](docs/guias/INFRA.NETBOX.Guia_Workspace_Repositorios.md)
- [Arquitectura del Sistema (LLD)](docs/arquitectura/INFRA.NETBOX.Arquitectura_Sistema.md)
- [Arquitectura de Acceso Privado a NetBox y Portal](docs/arquitectura/INFRA.NETBOX.Arquitectura_Acceso_Privado_NetBox_Portal.md)
- [Manual Operativo del Equipo](docs/guias/INFRA.NETBOX.Manual_Operativo_Equipo.md)
- [Procedimiento Maestro de Ingesta y Gestión de NetBox](docs/guias/INFRA.NETBOX.Procedimiento_Ingesta_Gestion_NetBox.md)
- [Análisis de Diferencias CMDB vs NetBox](docs/planificacion/INFRA.NETBOX.Analisis_Diferencias_CMDB_vs_NetBox.md)
- [Backlog Técnico y Hoja de Ruta Futura](docs/planificacion/INFRA.NETBOX.Roadmap_y_Backlog_Futuro.md)
- [Playbook CI/CD — NetBox Portal Deployment](docs/playbooks/INFRA.NETBOX.Playbook_CICD_NetBox_Portal_Deployment.md)
- [Playbook de Asistentes Nativos (Custom Scripts)](docs/playbooks/INFRA.NETBOX.Playbook_Asistentes_Custom_Scripts.md)

## Dependencias y Enlaces Simbólicos Recomendados

Este proyecto se apoya en insumos y documentación técnica gestionados en el repositorio hermano `infra-redes`. Para facilitar el acceso cruzado localmente, se recomienda crear los siguientes enlaces simbólicos dentro de `docs/`:

```bash
ln -s ../../infra-redes/inputs/direccionamiento/ docs/direccionamiento
ln -s ../../infra-redes/docs/ docs/infra-redes-docs
```

> **Nota:** Estos enlaces están excluidos en `.gitignore` para no acoplar rutas absolutas o relativas locales al repositorio.

