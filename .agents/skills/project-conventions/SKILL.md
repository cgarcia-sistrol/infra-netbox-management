---
name: project-conventions
description: Convenciones locales y taxonomía de carpetas para el proyecto infra-netbox-management.
---

# Convenciones Locales del Proyecto: infra-netbox-management

Directrices de ubicación y taxonomía para artefactos, código fuente y documentación en este espacio de trabajo.

## Taxonomía de Carpetas Estándar

| Carpeta | Descripción / Función |
| :--- | :--- |
| `src/` | Código fuente principal de la aplicación, módulos y paquetes Python (`src-layout`). |
| `docs/` | Documentación técnica, manuales operativos, especificaciones y diagramas. |
| `inputs/` | Datos de entrada, recursos, volcados JSON/CSV, inventarios y especificaciones de referencia. |
| `scripts/` | Scripts de soporte, automatización operativa, normalización e ingesta puntual. |
| `tests/` | Pruebas unitarias, de integración y fixtures de pytest. |

## Reglas de Ubicación de Entregables
- **Lógica de negocio y módulos**: Ubicar siempre en `src/` dentro del paquete correspondiente.
- **Documentación y procedimientos**: Ubicar en `docs/`.
- **Datos y referencias**: Guardar archivos de soporte, JSONs/CSVs de insumo en `inputs/`.
- **Scripts operacionales**: Colocar scripts ejecutables auxiliares en `scripts/`.
- **Tests**: Ubicar pruebas y fixtures bajo `tests/`.
- **Raíz limpia**: Mantener la raíz libre de archivos temporales o scripts sueltos.
