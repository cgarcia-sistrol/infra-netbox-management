---
title: "INFRA.NETBOX.Guia_Workspace_Repositorios"
publish:
  confluence:
    space: "MYCFLE"
    parent: "05_Manuales_y_guias"
  freshservice:
    folder_id: 53000044362
    status: 2
---
# INFRA.NETBOX.Guia_Workspace_Repositorios

> [!info] MANUAL Y GUÍA TÉCNICA DEL WORKSPACE
> - **Descripción:** Guía operativa y mapa de responsabilidades del workspace multi-repositorio de NetBox (`infra-netbox-management`, `netbox-deployment` y `netbox-portal`), flujos individuales y coordinación entre repositorios.
> - **Workspace raíz:** `infra-netbox-management.code-workspace`
> - **Cuenta AWS destino:** `edx-infra-tools` (`787392936675`, `eu-west-1`) y `edx-networking` (`273460553627`)

### Control de Registro de Cambios

| Versión | Fecha | Autor / Rol | Resumen de Cambios |
| :--- | :--- | :--- | :--- |
| v1.0 | 2026-12-12 | Infraestructura IT (`carlos.garciapastor@edison.es`) | Emisión inicial de la guía del workspace de tres repositorios y flujos de trabajo coordinados. |

---

### Índice

1. [Objetivo y Estructura del Workspace](#1-objetivo-y-estructura-del-workspace)
2. [Mapa Comparativo de los Tres Repositorios](#2-mapa-comparativo-de-los-tres-repositorios)
3. [Relación entre Repositorios y Capa AWS](#3-relacion-entre-repositorios-y-capa-aws)
4. [Operativa Individual por Repositorio](#4-operativa-individual-por-repositorio)
   - 4.1. [infra-netbox-management (Operación, Ingesta y Documentación)](#41-infra-netbox-management-operacion-ingesta-y-documentacion)
   - 4.2. [netbox-deployment (IaC Terraform, OIDC y Contenedores Base)](#42-netbox-deployment-iac-terraform-oidc-y-contenedores-base)
   - 4.3. [netbox-portal (Aplicación Web y Pipeline CI/CD)](#43-netbox-portal-aplicacion-web-y-pipeline-cicd)
5. [Estrategia de Ramas, Worktrees y Exclusiones CI/CD](#5-estrategia-de-ramas-worktrees-y-exclusiones-cicd)
6. [Flujos de Trabajo Coordinados (Multi-Repositorio)](#6-flujos-de-trabajo-coordinados-multi-repositorio)
7. [Documentación Relacionada](#7-documentacion-relacionada)

---

## 1. Objetivo y Estructura del Workspace

El ecosistema NetBox de Edison Next se divide en **tres repositorios Git desacoplados** agrupados en el archivo de workspace `infra-netbox-management.code-workspace` (`./`, `../netbox-deployment`, `../netbox-portal`). Esta separación evita acoplar código de aplicación web, infraestructura como código (Terraform) y scripts de operación/ingesta contra la API de NetBox.

> [!tip] Principio de separación de responsabilidades
> - **Código de aplicación web (`netbox-portal`)** evoluciona con ciclo rápido y despliegue automatizado vía GitHub Actions.
> - **Infraestructura AWS (`netbox-deployment`)** cambia mediante `terraform plan` / `terraform apply` controlado con sesión SSO.
> - **Operación, ingesta y documentación (`infra-netbox-management`)** actúa como centro de automatización sobre NetBox, puente de datos con Freshservice y **fuente de verdad documental** del proyecto.

---

## 2. Mapa Comparativo de los Tres Repositorios

| Repositorio | Propietario GitHub | Alias SSH / Remoto | Función Principal | Contenido Clave | Qué NO debe alojar |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **`infra-netbox-management`** | `cgarcia-sistrol` (Corporativo) | `github.com-edison` | Ingesta, sincronización, automatización y documentación | `src/`, `scripts/`, `tests/`, `inputs/`, `docs/`, `docs/playbooks/` | Módulos Terraform de AWS ni código fuente de la app web NiceGUI |
| **`netbox-deployment`** | `cgarcia-sistrol` (Corporativo) | `github.com-edison` | Infraestructura AWS (IaC) e imágenes base de NetBox | `bootstrap/`, `terraform/environments/{stag,prod}/`, `docker/` (`edx-netbox-custom`, `netbox-freshservice-bridge`) | Scripts puntuales de ingesta de inventario o lógica de negocio del portal |
| **`netbox-portal`** | `nemert73` (Personal, privado) | `github.com-personal` | Portal operativo NiceGUI y su pipeline CI/CD | `src/netbox_portal/`, `tests/`, `Dockerfile`, `scripts/{start,stop}.sh`, `.github/workflows/` | Definiciones Terraform, credenciales AWS estáticas ni documentación maestra del sistema |

---

## 3. Relación entre Repositorios y Capa AWS

![INFRA.NETBOX.Guia_Workspace_Repositorios-1](resources/INFRA.NETBOX.Guia_Workspace_Repositorios-1.png)

---

## 4. Operativa Individual por Repositorio

### 4.1. `infra-netbox-management` (Operación, Ingesta y Documentación)

- **Qué contiene:**
  - `src/`: paquetes `netbox_core/`, `netbox_ingest/` y `netbox_automation/` (incluidos Custom Scripts de NetBox).
  - `scripts/`: scripts ejecutables de ingesta puntual, provisión de cableado y conciliación Freshservice.
  - `tests/`: suite unitaria `pytest` (mocks y fixtures de validación).
  - `inputs/`: ficheros JSON/CSV de entrada e inventarios de referencia (sin secretos).
  - `docs/` (`arquitectura/`, `guias/`, `planificacion/`, `playbooks/`): documentación técnica formal (`INFRA.NETBOX.*`), diagramas `diagram-design` y playbooks operativos.
  - **GitHub Issues (`#1`–`#16`):** backlog transversal del proyecto (incluyendo requerimientos de infraestructura compartida como el Issue `#16` para `prod` de `netbox-portal`).
- **Cómo trabajar en local:**
  - Ejecutar siempre en entorno aislado con `uv`:
    ```bash
    uv run pytest
    uv run python src/ingest_organization.py --dry-run
    ```
  - Respetar la regla **Dry-Run primero** antes de aplicar cambios reales contra la API de NetBox.
  - No tiene `.github/workflows/`; ningún commit dispara pipelines remotos.

### 4.2. `netbox-deployment` (IaC Terraform, OIDC y Contenedores Base)

- **Qué contiene:**
  - `bootstrap/`: backend remoto Terraform (`S3` `edx-infra-tools-tfstate-euw1` + `DynamoDB` `edx-infra-tools-tflock`).
  - `terraform/environments/stag/` y `terraform/environments/prod/`: definiciones de clústeres ECS EC2 (`t4g.medium` ARM64), RDS PostgreSQL, ECR, SESv2, SSM/Secrets Manager y módulos de servicio (`netbox_service`, `portal_service` en `stag`).
  - `terraform/environments/stag/modules/portal_service/github_oidc.tf`: proveedor OIDC de GitHub (`token.actions.githubusercontent.com`) y rol IAM `github-actions-netbox-portal-deploy`.
  - `docker/`: contextos de imagen para `edx-netbox-custom` (NetBox + plugins + Custom Scripts) y `netbox-freshservice-bridge` (sidecar FastAPI).
- **Cómo trabajar en local:**
  - Renovar sesión AWS SSO antes de operar (`aws sso login --profile edx-infra-tools-admin`).
  - Ejecutar siempre `terraform init`, `terraform plan` y revisar el diff antes de `terraform apply`.
  - Nunca subir `.tfstate` ni `.tfvars` reales (protegidos por `.gitignore`).
  - Conservar `lifecycle { ignore_changes = [task_definition] }` en `aws_ecs_service.portal` para no pisar despliegues realizados por GitHub Actions.

### 4.3. `netbox-portal` (Aplicación Web y Pipeline CI/CD)

- **Qué contiene:**
  - `src/netbox_portal/`: aplicación web NiceGUI, cliente REST contra NetBox, RBAC, auditoría y endpoint `/healthz`.
  - `tests/`: suite de pruebas unitarias (59 tests).
  - `Dockerfile` y `docker-compose.yml`: empaquetado ARM64 / local.
  - `scripts/start.sh` y `scripts/stop.sh`: arranque y parada desacoplados con `nohup` y PID en `data/netbox-portal.pid`.
  - `.github/workflows/`: `ci.yml`, `deploy-stag.yml` y `deploy-prod.yml`.
- **Cómo trabajar en local y desplegar:**
  - **Servicio local:** usar **siempre** `./scripts/start.sh` y `./scripts/stop.sh` (prohibido lanzar `netbox_portal.app` como daemon manual o matar con `fuser`/`kill`).
  - **Tests locales antes de push:** `uv run pytest -q`.
  - **Despliegue:** el push a `stag` compila y despliega automáticamente en `https://portal-stag.infra.edison.es`. Ver detalle paso a paso en [Playbook CI/CD NetBox Portal](../playbooks/INFRA.NETBOX.Playbook_CICD_NetBox_Portal_Deployment.md).

---

## 5. Estrategia de Ramas, Worktrees y Exclusiones CI/CD

| Concepto | Regla Operativa | Motivo |
| :--- | :--- | :--- |
| **Flujo de ramas** | `feature/*` / `docs/*` -> `dev` -> `stag` -> `main` | Separa desarrollo, validación en Staging y línea estable de Producción |
| **Trabajo paralelo (`git worktree`)** | Usar `git worktree add /tmp/wt-<tarea> <rama>` cuando el directorio principal tenga cambios sin commit | Evita `git stash` innecesarios o mezclar cambios en curso entre ramas |
| **Exclusiones `paths-ignore`** | En `netbox-portal`, cambios exclusivos en `**.md` o `docs/**` no disparan `ci.yml` ni `deploy-stag.yml` | Ahorra minutos del plan GitHub Free y evita despliegues ECS innecesarios |
| **Cuentas `gh` CLI** | `cgarcia-sistrol` para `infra-netbox-management` y `netbox-deployment`; `nemert73` para `netbox-portal` | Evita errores 403/404 al consultar issues, secretos o runs de Actions |

---

## 6. Flujos de Trabajo Coordinados (Multi-Repositorio)

| Escenario | Orden de Repositorios y Acciones |
| :--- | :--- |
| **Nueva funcionalidad en el Portal Web** | 1. Desarrollar y probar en `netbox-portal` (`dev` + `uv run pytest`).<br/>2. Mergear a `stag` -> GitHub Actions compila y despliega en `portal-stag.infra.edison.es`. |
| **Nuevo recurso AWS, secreto o permiso OIDC** | 1. Modificar módulos en `netbox-deployment` (`terraform plan` -> `apply`).<br/>2. Actualizar workflows o env vars en `netbox-portal` si aplica. |
| **Nuevo Custom Script nativo de NetBox** | 1. Desarrollar y testear el script en `infra-netbox-management/src/netbox_automation/custom_scripts/`.<br/>2. Empaquetar en `edx-netbox-custom` (`netbox-deployment/docker/`) y documentar en `docs/playbooks/`. |
| **Habilitar entorno Producción de `netbox-portal` (Issue `#16`)** | 1. Replicar `portal_service` en `netbox-deployment/terraform/environments/prod/` y añadir roles `prod` a `github_oidc.tf`.<br/>2. Crear Target Group/ALB/Route53 en `edx-networking` y promover imagen desde `netbox-portal` (`main` -> `Deploy Prod`). |

---

## 7. Documentación Relacionada

- [Arquitectura del Sistema (LLD)](../arquitectura/INFRA.NETBOX.Arquitectura_Sistema.md)
- [Manual Operativo del Equipo](INFRA.NETBOX.Manual_Operativo_Equipo.md)
- [Procedimiento Maestro de Ingesta y Gestión](INFRA.NETBOX.Procedimiento_Ingesta_Gestion_NetBox.md)
- [Playbook CI/CD — NetBox Portal](../playbooks/INFRA.NETBOX.Playbook_CICD_NetBox_Portal_Deployment.md)
- [Playbook Asistentes Custom Scripts](../playbooks/INFRA.NETBOX.Playbook_Asistentes_Custom_Scripts.md)
- [Roadmap y Backlog Técnico](../planificacion/INFRA.NETBOX.Roadmap_y_Backlog_Futuro.md)
