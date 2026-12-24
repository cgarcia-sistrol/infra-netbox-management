---
name: project-conventions
schema_version: 2
description: Convenciones locales y taxonomía de carpetas para el proyecto infra-netbox-management.
---
# Convenciones Locales del Proyecto: infra-netbox-management

Directrices de ubicación, metadatos documentales y taxonomía para artefactos, código fuente y documentación en este espacio de trabajo. Este repositorio actúa como **fuente de verdad documental** del workspace multi-repositorio `infra-netbox-management.code-workspace` (`infra-netbox-management`, `netbox-deployment`, `netbox-portal`).

## Taxonomía de Carpetas Estándar

| Carpeta | Función / Descripción |
| :--- | :--- |
| `src/` | Código fuente principal de la aplicación, módulos y paquetes Python (`src-layout`, paquete `netbox_ingest`). |
| `docs/` | Documentación técnica, manuales operativos, especificaciones, playbooks y diagramas (`arquitectura/`, `guias/`, `planificacion/`, `playbooks/`). |
| `inputs/` | Datos de entrada, recursos, volcados JSON/CSV, inventarios y especificaciones de referencia. |
| `scripts/` | Scripts de soporte, automatización operativa, utilidades CLI, normalización e ingesta puntual. |
| `tests/` | Pruebas unitarias, de integración y fixtures de `pytest`. |

### Carpetas Adicionales del Proyecto

| Carpeta | Función / Descripción |
| :--- | :--- |
| `docker/` | Configuraciones Docker auxiliares del proyecto (p. ej. `docker/bridge/`). |

## Reglas de Ubicación de Entregables

- **Lógica de negocio y módulos**: Ubicar siempre en `src/` dentro del paquete correspondiente.
- **Documentación y procedimientos**: Ubicar en `docs/` bajo la subcarpeta temática (`arquitectura/`, `guias/`, `planificacion/`, `playbooks/`) con nomenclatura `INFRA.NETBOX.[NombreDoc].md`.
- **Datos y referencias**: Guardar archivos de soporte, JSONs/CSVs de insumo en `inputs/`.
- **Scripts operacionales**: Colocar scripts ejecutables auxiliares en `scripts/`.
- **Tests**: Ubicar pruebas y fixtures bajo `tests/`.
- **Raíz limpia**: Mantener la raíz libre de archivos temporales o scripts sueltos.

---

## Parámetros Documentales (Metadatos para `document-creator`)

| Parámetro | Valor | Descripción |
| :--- | :--- | :--- |
| `DOC_PREFIX` | `INFRA.NETBOX` | Prefijo para nombres de archivo y códigos de documento |
| `DOC_TARGET_DIR` | `docs/` | Carpeta de salida para documentos generales y guías técnicas |
| `PLAYBOOK_TARGET_DIR` | `docs/playbooks/` | Carpeta de salida para playbooks y procedimientos operativos |
| `INPUTS_TARGET_DIR` | `inputs/` | Carpeta para documentación y archivos de referencia recibidos |
| `CONFLUENCE_SPACE` | `MYCFLE` | Espacio de Confluence Cloud por defecto para publicación |
| `FRESHSERVICE_FOLDER_ID` | `53000044362` | ID de carpeta en Freshservice KB por defecto |
