---
title: "INFRA.NETBOX.Arquitectura_Sistema"
publish:
  confluence:
    space: "MYCFLE"
    parent: "01_Arquitectura_y_estandares"
  freshservice:
    folder_id: 53000044362
    status: 2
---
# INFRA.NETBOX.Arquitectura_Sistema

> [!info] DOCUMENTO TÉCNICO DE ARQUITECTURA (LLD)
> - **Descripción:** Diseño de Bajo Nivel (LLD) del ecosistema NetBox de Edison Next: Core NetBox (`netbox-prod`), extensiones (plugins y Custom Scripts), portal de operaciones (`netbox-portal`), sincronización híbrida con Freshservice y modelo unificado de despliegue (Terraform + CI/CD OIDC).
> - **Dominio / Entorno:** `netbox.infra.edison.es` | `portal-stag.infra.edison.es` | AWS `edx-infra-tools` (`787392936675`, `eu-west-1`).
> - **Propietario:** `infra.it@edison.es` | **Autor:** `carlos.garciapastor@edison.es`

### Control de Registro de Cambios

| Versión | Fecha | Autor / Rol | Resumen de Cambios |
| :--- | :--- | :--- | :--- |
| v1.0 | 2026-11-28 | Infraestructura IT (`carlos.garciapastor@edison.es`) | Emisión inicial del documento maestro LLD: visión general del sistema NetBox y arquitectura completa de sincronización híbrida NetBox <-> Freshservice. |
| v1.1 | 2026-12-12 | Infraestructura IT (`carlos.garciapastor@edison.es`) | Completada Sección 3 (`netbox-portal`): arquitectura de despliegue ECS (`stag`/`prod`), federación OIDC GitHub Actions -> AWS STS y permisos mínimos IAM. |
| v1.2 | 2026-12-13 | Infraestructura IT (`carlos.garciapastor@edison.es`) | Regenerado diagrama 4.2 con `diagram-design` y documentados flujos diarios de SIMs (`sims_daily`) y Dispositivos (`assets_daily`) + estado webhook `dcim.device` (Issue `#18`). |
| v1.3 | 2026-12-13 | Infraestructura IT (`carlos.garciapastor@edison.es`) | Reestructuración integral del LLD separando arquitectura runtime (§1–§4) de infraestructura compartida y despliegues CI/CD (§5), incorporación de runtime de `netbox-portal`, retirada de ARN literal de rol IAM y mapa visual de 6 diagramas `diagram-design`. |

---

### Índice

- [Visión del Ecosistema](#visión-del-ecosistema)
1. [Core NetBox](#1-core-netbox)
   - 1.1. [Componentes del Sistema](#11-componentes-del-sistema)
   - 1.2. [Topología en AWS ECS (`netbox-prod`)](#12-topología-en-aws-ecs-netbox-prod)
   - 1.3. [Presupuesto de Cómputo, Red y Persistencia Redis (`t4g.medium` ARM64)](#13-presupuesto-de-cómputo-red-y-persistencia-redis-t4gmedium-arm64)
   - 1.4. [Gobernanza, Acceso y Etiquetado AWS](#14-gobernanza-acceso-y-etiquetado-aws)
2. [Extensiones de NetBox (Plugins y Custom Scripts)](#2-extensiones-de-netbox-plugins-y-custom-scripts)
3. [Portal de Operaciones (netbox-portal)](#3-portal-de-operaciones-netbox-portal)
   - 3.1. [Topología, Runtime y Seguridad (`netbox-portal`)](#31-topología-runtime-y-seguridad-netbox-portal)
   - 3.2. [Entornos ECS, Registro ECR y Protección Anti-Drift](#32-entornos-ecs-registro-ecr-y-protección-anti-drift)
4. [Sincronización Híbrida NetBox <-> Freshservice](#4-sincronización-híbrida-netbox---freshservice)
   - 4.1. [Principio de Fuentes de Verdad (Source of Truth)](#41-principio-de-fuentes-de-verdad-source-of-truth)
   - 4.2. [Flujos A: Sincronización Diaria (`netbox-worker`)](#42-flujos-a-sincronización-diaria-netbox-worker)
   - 4.3. [Flujo B: Tiempo Real por Webhook (`NetBox -> Freshservice`)](#43-flujo-b-tiempo-real-por-webhook-netbox---freshservice)
   - 4.4. [Control Antibucles](#44-control-antibucles)
   - 4.5. [Modelo de Datos y Exclusiones Freshservice](#45-modelo-de-datos-y-exclusiones-freshservice)
   - 4.6. [Notificaciones AWS SESv2, Secretos y Variables de Sincronización](#46-notificaciones-aws-sesv2-secretos-y-variables-de-sincronización)
5. [Infraestructura como Código y Despliegue (Terraform + CI/CD)](#5-infraestructura-como-código-y-despliegue-terraform--cicd)
   - 5.1. [Infraestructura Compartida (Terraform en `netbox-deployment`)](#51-infraestructura-compartida-terraform-en-netbox-deployment)
   - 5.2. [Pipeline CI/CD — Imagen Core y Custom Scripts (`netbox-deployment`)](#52-pipeline-cicd--imagen-core-y-custom-scripts-netbox-deployment)
   - 5.3. [Pipeline CI/CD — Portal de Operaciones (`netbox-portal`)](#53-pipeline-cicd--portal-de-operaciones-netbox-portal)

---

### Visión del Ecosistema

El ecosistema NetBox de Edison Next opera sobre AWS en la cuenta `edx-infra-tools` (`787392936675`, región `eu-west-1`) bajo un modelo de **Fuente de Verdad (SoT)** para infraestructura de red, direccionamiento IPAM y electrónica DCIM. Combina tres piezas desacopladas en runtime —**Core NetBox**, **`netbox-portal`** y la **sincronización híbrida con Freshservice**— cuya infraestructura AWS se aprovisiona conjuntamente desde `netbox-deployment`, mientras cada aplicación mantiene su propio pipeline de despliegue de imagen ([Sección 5](#5-infraestructura-como-código-y-despliegue-terraform--cicd)).

![INFRA.NETBOX.Arquitectura_Sistema-1](resources/INFRA.NETBOX.Arquitectura_Sistema-1.png)

---

## 1. Core NetBox

### 1.1. Componentes del Sistema

| Componente | Servicio AWS / Tecnología | Detalle Técnico |
| :--- | :--- | :--- |
| **Clúster ECS** | `edx-infra-tools-netbox` (EC2 `t4g.medium`, ARM64) | Task Definition `netbox-prod`, `network_mode = "host"` (egress vía IP pública del EC2, coste `$0`). |
| **Base de Datos** | Amazon RDS PostgreSQL 16.9 (`netbox-prod-db`) | `db.t4g.small`, Single-AZ `eu-west-1a`, backup 7 días. |
| **Cola / Caché** | Redis 7 Alpine (contenedor `redis`) | Puerto `6379`, persistencia AOF (`/var/lib/netbox-redis` -> `/data`). |
| **Aplicación Web** | NetBox `v4.7.3` (`edx-netbox-custom`, ARM64) | Contenedor `netbox-web` en `:8080`, SSO SAML con Microsoft Entra ID. |
| **Worker Asíncrono** | `netbox-worker` (`manage.py rqworker`) | Ejecución de Custom Scripts programados/on-demand y envío de Webhooks. |
| **Bridge de Integración** | `netbox-freshservice-bridge` (FastAPI, ARM64) | Sidecar local en `127.0.0.1:8081` para eventos NetBox -> Freshservice. |
| **Correo Operativo** | Amazon SESv2 (`edison.es`) | Identidad verificada Easy DKIM + Custom `MAIL FROM` (`ses-bounce.edison.es`). |

### 1.2. Topología en AWS ECS (`netbox-prod`)

![INFRA.NETBOX.Arquitectura_Sistema-2](resources/INFRA.NETBOX.Arquitectura_Sistema-2.png)

### 1.3. Presupuesto de Cómputo, Red y Persistencia Redis (`t4g.medium` ARM64)

La instancia EC2 `t4g.medium` dispone de `2048` CPU units y ~`3800 MB` de RAM utilizable por ECS. Con `network_mode = "host"`, los 4 contenedores comparten `127.0.0.1` y la IP pública del host EC2 (salida directa a Freshservice y SESv2 a coste `$0`, sin exponer el puerto `8081` en `edx-netbox-ecs-sg`).

| Contenedor | Imagen ECR / Registry | Arquitectura | CPU | Memoria (MB) | Puerto | Essential |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `redis` | `public.ecr.aws/docker/library/redis:7-alpine` | `linux/arm64` | `256` | `256` | `6379` | `true` |
| `netbox-web` | `edx-netbox-custom` | `linux/arm64` | `1024` | `1536` | `8080` | `true` |
| `netbox-worker` | `edx-netbox-custom` | `linux/arm64` | `512` | `512` | — | `false` |
| `netbox-freshservice-bridge` | `edx-netbox-freshservice-bridge` | `linux/arm64` | `128` | `256` | `8081` | `false` |
| **Total Task `netbox-prod`** | — | **ARM64** | **`1920`** | **`2560`** | — | Holgura: `128` CPU |

#### Persistencia de Redis

- Volumen `host_path` en `netbox-prod`: `/var/lib/netbox-redis` (EBS del host EC2) montado en `/data` del contenedor `redis`.
- Arranque con `redis-server --appendonly yes` (AOF). Sobrevive a reinicios y despliegues de contenedores en la misma instancia EC2 a coste `$0`.

### 1.4. Gobernanza, Acceso y Etiquetado AWS

- **Acceso e Ingress:** tráfico HTTPS gestionado mediante ALB corporativo en `edx-networking` con WAF y autenticación federada **SSO SAML (Microsoft Entra ID)** en `netbox-web`. *(El detalle LLD de reglas ALB y pipeline SAML se ampliará en futuras revisiones.)*
- **Resolución interna:** zona privada Route 53 `netbox.internal` (`Z04440731QBYWCMGVKKX` en `edx-infra-tools-vpc`) que resuelve `freshservice-bridge.netbox.internal` a `127.0.0.1`.
- **Etiquetado AWS obligatorio (recursos persistentes y propagación `TASK_DEFINITION` a tareas efímeras en todo el ecosistema NetBox):**
  - `cost-center = "infra-it"`
  - `project = "netbox"`
  - `env = "prod"` *(o `"stag"` según entorno)*
  - `owner = "infra.it@edison.es"`
  - `author = "carlos.garciapastor@edison.es"`
  - `department = "it-infrastructure"`
  - `aws-controltower-backup-plan = "weekly"`

---

## 2. Extensiones de NetBox (Plugins y Custom Scripts)

Todas las extensiones se empaquetan dentro de la imagen unificada **`edx-netbox-custom` (`linux/arm64`)** para garantizar disponibilidad idéntica entre `netbox-web` (UI/API) y `netbox-worker` (ejecución asíncrona RQ).

![INFRA.NETBOX.Arquitectura_Sistema-3](resources/INFRA.NETBOX.Arquitectura_Sistema-3.png)

| Tipo | Extensión | Función Principal | Referencia |
| :--- | :--- | :--- | :--- |
| **Plugin UI** | `netbox-qrcode` | Generación e impresión de códigos QR para Racks, Dispositivos y Cables. | Imagen `edx-netbox-custom` |
| **Plugin UI** | `nextbox-ui-plugin` | Visualización interactiva de topologías de red L2/L3 directamente sobre el inventario. | Imagen `edx-netbox-custom` |
| **Plugin Modelo** | `netboxlabs-netbox-custom-objects` | Extensión del modelo de datos con entidades personalizadas (p. ej. `sim_card`). | Imagen `edx-netbox-custom` |
| **Custom Scripts (GUI)** | `DeviceWizard`, `IPAMQuickAllocate`, `DeviceLifecycle` | Asistentes operativos interactivos con selectores `ObjectVar` para altas atómicas, reserva IPAM y ciclo de vida. | [Playbook Asistentes Custom Scripts](../playbooks/INFRA.NETBOX.Playbook_Asistentes_Custom_Scripts.md) |
| **Custom Scripts (Batch)** | `sync_freshservice_locations_daily`, `sync_freshservice_sims_daily`, `sync_freshservice_assets_daily` | Reconciliación diaria programada (`1440 min`) con Freshservice CMDB y resumen AWS SESv2. | [Sección 4.2](#42-flujos-a-sincronización-diaria-netbox-worker) |

> [!note] DETALLE LLD EN EXPANSIÓN
> - Las versiones fijadas, parámetros `PLUGINS_CONFIG` y políticas de migración de plugins se detallarán en futuras revisiones de esta sección.

---

## 3. Portal de Operaciones (netbox-portal)

`netbox-portal` es la aplicación web de operaciones en **NiceGUI** (Python, imagen `linux/arm64`) que ofrece interfaz simplificada, RBAC y auditoría sobre la API REST de NetBox. Su código fuente y pipeline de imagen residen en `nemert73/netbox-portal`, mientras que su infraestructura AWS se aprovisiona junto al Core en `cgarcia-sistrol/netbox-deployment` (ver [Sección 5](#5-infraestructura-como-código-y-despliegue-terraform--cicd) y [Guía del Workspace de Repositorios](../guias/INFRA.NETBOX.Guia_Workspace_Repositorios.md)).

### 3.1. Topología, Runtime y Seguridad (`netbox-portal`)

![INFRA.NETBOX.Arquitectura_Sistema-4](resources/INFRA.NETBOX.Arquitectura_Sistema-4.png)

| Parámetro Runtime | Configuración (`stag` Activo) |
| :--- | :--- |
| **Contenedor / Cómputo** | `netbox-portal` (`linux/arm64`, EC2 `network_mode = "host"`), `256` CPU / `512 MB` RAM, puerto `:8085`. |
| **Autenticación y RBAC** | Microsoft Entra ID **OIDC v2.0** (`AUTH_MODE=oidc`, claim `roles`: `netbox-viewer`, `netbox-operator`, `netbox-admin`). |
| **Conexión Backend** | `NETBOX_URL=http://127.0.0.1:8080` usando token de servicio según rol resuelto desde **AWS SSM Parameter Store** (`/edx/infra-tools/netbox-portal-stag/netbox_token_{readonly,operator,admin}`). |
| **Secretos SSM** | `app_secret_key`, `oidc_client_secret` y tokens de servicio RBAC inyectados como `SecureString`. |
| **Persistencia y Logs** | Volumen `host_path` `/var/lib/netbox-portal-data` -> `/app/data` (`user_preferences.json`); logs en CloudWatch (`awslogs`, prefijo `netbox-portal`). |

### 3.2. Entornos ECS, Registro ECR y Protección Anti-Drift

| Componente | Entorno `stag` (Activo) | Entorno `prod` (Pendiente — Issue `#16`) |
| :--- | :--- | :--- |
| **Módulo Terraform** | `terraform/environments/stag/modules/portal_service/` | Pendiente replicar en `terraform/environments/prod/` |
| **Clúster ECS** | `edx-infra-tools-netbox-stag` | `edx-infra-tools-netbox-prod` (previsto) |
| **Servicio ECS** | `netbox-portal-stag-service` (`TaskDef`: `netbox-portal-stag`) | `netbox-portal-prod-service` (`TaskDef`: `netbox-portal-prod`) |
| **Registro ECR Compartido** | `787392936675.dkr.ecr.eu-west-1.amazonaws.com/edx-netbox-portal` | Mismo ECR (promoción de tag sin recompilar, retención 10 imágenes) |
| **URL / Healthcheck** | `https://portal-stag.infra.edison.es/healthz` | `https://portal.infra.edison.es/healthz` (previsto) |
| **Protección anti-drift** | `lifecycle { ignore_changes = [task_definition] }` en `aws_ecs_service.portal` | Replicar misma regla en módulo `prod` |

---

## 4. Sincronización Híbrida NetBox <-> Freshservice

![INFRA.NETBOX.Arquitectura_Sistema-5](resources/INFRA.NETBOX.Arquitectura_Sistema-5.png)

### 4.1. Principio de Fuentes de Verdad (Source of Truth)

| Dominio | Sistema Maestro | Mecanismo | Dirección |
| :--- | :--- | :--- | :--- |
| **Ubicaciones (`Locations` -> `dcim.site`)** | **Freshservice** | Custom Script diario (`sync_freshservice_locations_daily`) | `Freshservice -> NetBox` |
| **Agencias raíz (`parent_location_id=None` con hijos)** | **Freshservice** | Mapeadas a `dcim.region` (excluidas de `dcim.site`) | `Freshservice -> NetBox` |
| **Sites con `sync_with_freshservice=True`** | **NetBox** | Webhook en tiempo real (`netbox-freshservice-bridge`) | `NetBox -> Freshservice` |
| **Tarjetas SIM (`4G Line Fixed IP` <-> `sim_card`)** | **Híbrido** (FS: línea/IP/estado; NB: router asignado) | Custom Script diario (`sync_freshservice_sims_daily`) | `Freshservice <-> NetBox` |
| **Electrónica de red (`dcim.device` -> `Assets`)** | **NetBox** | Custom Script diario (`sync_freshservice_assets_daily`);<br/>webhook tiempo real pendiente (**Issue `#18`**) | `NetBox -> Freshservice` |

> [!tip] MODELO PLANO DE SITES EN NETBOX
> - En NetBox `dcim.site` es plano (no existe "site padre"). Las ubicaciones hijas de otro Site en Freshservice (como `ESE Las Gabias`, hija de `Delegación Almería`) se importan como `Site` normal en NetBox, heredando la `Region` del ancestro raíz (`* Agency`).

### 4.2. Flujos A: Sincronización Diaria (`netbox-worker`)

`redis` + `netbox-worker` ejecutan tres Custom Scripts programados cada `1440` minutos (1 vez/día), empaquetados dentro de la imagen `edx-netbox-custom` para garantizar disponibilidad idéntica en `netbox-web` y `netbox-worker`:

1. **Ubicaciones (`sync_freshservice_locations_daily`, `Freshservice -> NetBox`):**
   - Consulta `GET /api/v2/locations` en Freshservice (`edisonnextspain.freshservice.com`) paginando con backoff ante HTTP `429`.
   - Excluye agencias raíz (`parent_location_id is None` con hijos -> `dcim.region`) y `FRESHSERVICE_IGNORED_LOCATION_IDS`.
   - Crea `Site` nuevos (`slug` ASCII en `kebab-case`, `freshservice_location_id`, `sync_with_freshservice = True`) o actualiza `Site.name` sin alterar el `slug`.
2. **Tarjetas SIM (`sync_freshservice_sims_daily`, `Freshservice <-> NetBox`):**
   - `Freshservice (4G Line Fixed IP) -> NetBox (sim_card)`: sincroniza altas, estado, tarifa, ICCID, sede e IP fija. Nunca importa códigos PIN/PUK (ver Issue `#15`).
   - `NetBox -> Freshservice CMDB`: protege la asignación técnica `sim_card.device` y asegura la relación `Router <-> SIM` en Freshservice (si una SIM cambia de router en NetBox, crea la nueva relación y abre ticket de aviso).
3. **Dispositivos (`sync_freshservice_assets_daily`, `NetBox -> Freshservice CMDB`):**
   - NetBox actúa como fuente de verdad única: enlaza `DeviceRole -> Asset Type` y `DeviceType -> Product`.
   - Crea o actualiza `Assets` en Freshservice para dispositivos ubicados en `Sites` con `sync_with_freshservice = True`, y marca como `Retired` aquellos con `netbox_id` que ya no existen en NetBox.

En los tres scripts, si `total_cambios > 0` y `commit = True`, `netbox-worker` envía un correo resumen mediante **AWS SESv2 (`boto3`)** desde `infra.it@edison.es` hacia `SES_TO_EMAILS`. Si no hay cambios, termina sin enviar correo.

### 4.3. Flujo B: Tiempo Real por Webhook (`NetBox -> Freshservice`)

1. `netbox-portal` (o UI NetBox) crea o edita un `dcim.site` vía API REST.
2. `netbox-web` persiste el cambio en `netbox-prod-db`, evalúa la **Event Rule** (`custom_fields.sync_with_freshservice == true`) y encola el job en `redis`.
3. `netbox-worker` envía `POST http://freshservice-bridge.netbox.internal:8081/webhooks/netbox` (resuelto a `127.0.0.1` mediante la zona privada Route 53 `netbox.internal` `Z04440731QBYWCMGVKKX` en `edx-infra-tools-vpc`, evitando bloqueos anti-SSRF del WAF) firmado con HMAC-SHA512 (`X-Hook-Signature`).
4. `netbox-freshservice-bridge`:
   - Valida la firma HMAC contra `WEBHOOK_SECRET`.
   - Evalúa el corte antibucles ([Sección 4.4](#44-control-antibucles)).
   - **Modelos soportados actualmente:** únicamente `dcim.site` (`_handle_site_event`: crea o actualiza la Location en Freshservice y devuelve el ID vía `PATCH http://127.0.0.1:8080/api/dcim/sites/{id}/` con `NETBOX_SERVICE_TOKEN` de `svc-freshservice-sync`).
   - **Pendiente para dispositivos (`dcim.device`):** el bridge devuelve `unsupported_model` hasta implementar el handler y Event Rule correspondientes (**Issue `#18`**); entretanto los dispositivos se reconcilian diariamente vía `sync_freshservice_assets_daily`.

### 4.4. Control Antibucles

En NetBox `v4.7.3` las condiciones de **Event Rules** evalúan únicamente atributos del objeto (`data`) y no el `username` del autor. El corte antibucles opera en dos capas:

- **Capa 1 (Event Rule en NetBox):** filtra únicamente eventos donde `custom_fields.sync_with_freshservice == true`.
- **Capa 2 (`netbox-freshservice-bridge`):** responde `200 OK` (`ignored`) sin llamar a Freshservice si:
  - `payload["username"] == "svc-freshservice-sync"` (cambios hechos por el Custom Script diario o por el `PATCH` de retorno del propio bridge), **o**
  - En `snapshots.prechange` vs `snapshots.postchange` únicamente cambió `custom_fields.freshservice_location_id`, **o**
  - El objeto ya posee `freshservice_location_id` asignado.

### 4.5. Modelo de Datos y Exclusiones Freshservice

#### Custom Fields en NetBox (`dcim.site`)

| Nombre (`name`) | Tipo | Default | Estado / Uso |
| :--- | :--- | :--- | :--- |
| `freshservice_location_id` | `integer` | `null` | ID inmutable de la Location en Freshservice (81 sites enlazados en carga inicial). |
| `sync_with_freshservice` | `boolean` | `false` | Switch opt-in de sincronización (`True` en sites enlazados; `False` en `[82] Madrid CPD`, `[85] NemertMinds Algete`, `[84] TEST-JESP`). |

#### Exclusiones Explícitas (`FRESHSERVICE_IGNORED_LOCATION_IDS`)

| Freshservice ID | Nombre en Freshservice | Motivo |
| :--- | :--- | :--- |
| `53000219539` | `Oficina Barcelona - Central` | Excluida explícitamente (transparente para NetBox). |
| `53000219526` | `Oficina Madrid - Dr Esquerdo` | Excluida explícitamente (transparente para NetBox). |
| `53000219543` | `Oficina Madrid - Velázquez` | Excluida explícitamente (transparente para NetBox). |
| `53000219549` | `Tesiin` | Excluida explícitamente (transparente para NetBox). |

### 4.6. Notificaciones AWS SESv2, Secretos y Variables de Sincronización

- **AWS SESv2 (pre-desplegado):** identidad `arn:aws:ses:eu-west-1:787392936675:identity/edison.es` verificada con Easy DKIM y Custom `MAIL FROM` `ses-bounce.edison.es`. El Task Role `edx-netbox-ecs-task-role` recibe política mínima `ses:SendEmail` / `ses:SendRawEmail` sobre `identity/edison.es` e `identity/*@edison.es`.
- **Secretos en AWS Secrets Manager** (resueltos por `edx-netbox-ecs-task-execution-role`, que ya dispone de `secretsmanager:GetSecretValue` y `kms:Decrypt`):
  - `/edx/infra-tools/netbox/freshservice_api_key`
  - `/edx/infra-tools/netbox/netbox_service_token`
  - `/edx/infra-tools/netbox/webhook_secret`
- **Variables de configuración (`environment` en ECS):** `FRESHSERVICE_DOMAIN`, `FRESHSERVICE_IGNORED_LOCATION_IDS`, `NETBOX_URL`, `NETBOX_SERVICE_USERNAME`, `SES_REGION`, `SES_FROM_EMAIL`, `SES_TO_EMAILS`.

---

## 5. Infraestructura como Código y Despliegue (Terraform + CI/CD)

El ecosistema sigue un modelo desacoplado de **1 infraestructura compartida + 2 pipelines CI/CD independientes**: toda la infraestructura AWS de **Core NetBox** y **`netbox-portal`** se aprovisiona conjuntamente desde `cgarcia-sistrol/netbox-deployment`, mientras que cada aplicación compila, publica y despliega su imagen Docker de forma autónoma mediante **GitHub Actions + AWS OIDC** (sin credenciales AWS estáticas).

![INFRA.NETBOX.Arquitectura_Sistema-6](resources/INFRA.NETBOX.Arquitectura_Sistema-6.png)

### 5.1. Infraestructura Compartida (Terraform en `netbox-deployment`)

- **Ámbito común:** `terraform/environments/{stag,prod}` gestiona tanto el stack de **Core NetBox** (`ECS`, `RDS`, `SSM`, `Secrets Manager`, `Route 53`, `OIDC`) como los recursos de **`netbox-portal`** (`modules/portal_service/`: ECR `edx-netbox-portal`, parámetros SSM, Task Definition, ECS Service y federación OIDC).
- **Ejecución local y estado remoto:** los cambios de infraestructura se aplican localmente con `terraform init / plan / apply` (perfil AWS SSO) contra el backend S3 (`edx-infra-tools-tfstate-euw1`) con bloqueo en DynamoDB (`edx-infra-tools-tflock`).
- **Validación automática en PR:** `ci.yml` ejecuta `terraform fmt -check` y `terraform validate` en cada PR/push sin credenciales AWS.
- **Protección anti-drift:** tanto `aws_ecs_service.netbox` como `aws_ecs_service.portal` declaran `lifecycle { ignore_changes = [task_definition] }` para que `terraform apply` no pise las revisiones desplegadas por los pipelines CI/CD.

### 5.2. Pipeline CI/CD — Imagen Core y Custom Scripts (`netbox-deployment`)

- **Empaquetado (`docker/Dockerfile`):** parte de `netboxcommunity/netbox:v4.7.3`, instala los plugins de `docker/plugin_requirements.txt`, copia `docker/scripts/*.py` en `/etc/netbox/scripts/` y `/opt/netbox/netbox/scripts/` y ejecuta `collectstatic`.
- **Federación OIDC:** definida en `terraform/environments/stag/github_oidc_netbox.tf` reutilizando el OIDC Provider de GitHub (`token.actions.githubusercontent.com`). El rol `github-actions-netbox-deploy` se referencia únicamente mediante el secreto `AWS_ROLE_ARN` en `cgarcia-sistrol/netbox-deployment`, sin exponer su ARN literal.

| Flujo / Mecanismo | Disparador / Ejecución | Alcance y Comportamiento |
| :--- | :--- | :--- |
| **`ci.yml`** | PR / push a `dev`, `stag`, `main` | Ejecuta `terraform fmt/validate`, comprueba sintaxis Python de `docker/scripts/*.py` y valida build Docker sin push. |
| **`deploy-stag.yml`** | Merge a `stag` (`docker/**`) o manual | Compila `linux/arm64`, publica `stag-<sha>` / `stag-latest` en ECR `edx-netbox-custom` y actualiza `netbox-web` y `netbox-worker` en `netbox-stag-service`. |
| **`deploy-prod.yml`** | Merge a `main` (`docker/**`, Environment `prod`) | Promueve `stag-<sha>` a `prod-<sha>` / `prod-latest` en ECR **sin recompilar** (fallback build si no existe) y actualiza solo `netbox-web` y `netbox-worker` en `netbox-service` (`redis` y `netbox-freshservice-bridge` intactos). |
| **`docker/build_and_push.sh`** | Manual local (fallback) | Compila ARM64 y sube directamente a ECR `edx-netbox-custom` con perfil AWS local. |

### 5.3. Pipeline CI/CD — Portal de Operaciones (`netbox-portal`)

Los despliegues del portal se ejecutan desde `nemert73/netbox-portal` en runners `ubuntu-latest` de GitHub Actions **sin credenciales AWS estáticas** (`AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` prohibidos):

1. **Identidad Federada (`github_oidc.tf` en `netbox-deployment`):**
   - **OIDC Provider:** `https://token.actions.githubusercontent.com` con audiencia `sts.amazonaws.com`.
   - **Rol IAM y Secret en GitHub (`nemert73/netbox-portal`):** el rol `github-actions-netbox-portal-deploy` se referencia únicamente mediante el secreto `AWS_ROLE_ARN` en GitHub, sin exponer su ARN literal en documentación ni código.
   - **Restricción `sub` (`StringLike`):** acepta únicamente las ramas `stag` y `main` de `nemert73/netbox-portal`, cubriendo tanto el formato estándar como el formato con IDs numéricos de GitHub (`@45818287` / `@1475351108`) para evitar rechazos `AccessDenied` en `sts:AssumeRoleWithWebIdentity`.
2. **Permisos Mínimos del Rol (`github-actions-netbox-portal-deploy-policy`):**

| Bloque | Acciones | Recurso |
| :--- | :--- | :--- |
| `ECRAuth` | `ecr:GetAuthorizationToken` | `*` |
| `ECRPushPull` | `BatchCheckLayerAvailability`, `CompleteLayerUpload`, `InitiateLayerUpload`, `PutImage`, `UploadLayerPart`, `BatchGetImage`, `GetDownloadUrlForLayer`, `DescribeImages` | `arn:aws:ecr:eu-west-1:787392936675:repository/edx-netbox-portal` |
| `ECSDescribeTaskDef` | `ecs:DescribeTaskDefinition` | `*` |
| `ECSRegisterTaskDef` | `ecs:RegisterTaskDefinition` | `arn:aws:ecs:eu-west-1:787392936675:task-definition/netbox-portal-*` |
| `ECSUpdateService` | `ecs:UpdateService`, `ecs:DescribeServices` | Servicios ECS `netbox-portal-stag-service` y futuro `netbox-portal-prod-service` |
| `IAMPassRole` | `iam:PassRole` (`iam:PassedToService = ecs-tasks.amazonaws.com`) | Roles de ejecución y tarea ECS (`edx-netbox-stag-ecs-task-execution-role`, `edx-netbox-stag-ecs-task-role`; pendiente añadir roles `prod` en Issue `#16`) |

3. **Límites de plataforma:** el repositorio privado en GitHub Free dispone de ~2.000 minutos/mes (límite de gasto \$0 por defecto). La compilación `linux/arm64` usa QEMU + Buildx con caché GHA (`~4–5 min` en frío, `~1–2 min` en caliente) y aplica exclusiones `paths-ignore` sobre ficheros Markdown.

Para la ejecución paso a paso de despliegues, verificación y rollback del portal, consultar [Playbook CI/CD — NetBox Portal](../playbooks/INFRA.NETBOX.Playbook_CICD_NetBox_Portal_Deployment.md).
