---
title: "INFRA.NETBOX.Playbook_CICD_NetBox_Portal_Deployment"
publish:
  confluence:
    space: "MYCFLE"
    parent: "07_Playbooks"
  freshservice:
    folder_id: 53000044362
    status: 2
---
# INFRA.NETBOX.Playbook_CICD_NetBox_Portal_Deployment

> [!info] PLAYBOOK TÉCNICO DE OPERACIONES — CI/CD NETBOX PORTAL & DEPLOYMENT
> - **Propósito:** Definir el flujo de integración y despliegue continuo (GitHub Actions + AWS OIDC) para `netbox-portal` y su coordinación con la infraestructura Terraform de `netbox-deployment`.
> - **Cuenta AWS destino:** `edx-infra-tools` (`787392936675`) · Región: `eu-west-1`.
> - **Estado actual:** Automatizado en `stag` (`portal-stag.infra.edison.es`). En `prod` queda preparado (`workflow_dispatch`) pendiente del módulo Terraform `portal_service`.

---

## 1. Alcance y Mapa de Repositorios

| Repositorio | Propietario GitHub | Función | Estado CI/CD |
| :--- | :--- | :--- | :--- |
| `netbox-portal` | `nemert73/netbox-portal` | Aplicación web NiceGUI + tests `pytest` + `Dockerfile` ARM64 | **Activo** (`ci.yml`, `deploy-stag.yml`; `deploy-prod.yml` preparado) |
| `netbox-deployment` | `cgarcia-sistrol/netbox-deployment` | IaC Terraform (`stag` y `prod`), OIDC Provider, rol IAM y ECR/ECS | **Manual** (`terraform plan/apply`); alberga la definición OIDC |
| `infra-netbox-management` | N/A (documentación y automatización) | Scripts operativos, sincronización Freshservice y playbooks | Documentación formal |

---

## 2. Arquitectura del Pipeline CI/CD

![INFRA.NETBOX.Playbook_CICD_NetBox_Portal_Deployment-1](resources/INFRA.NETBOX.Playbook_CICD_NetBox_Portal_Deployment-1.png)

El pipeline ejecuta todas las comprobaciones, compilaciones Docker y despliegues en los servidores de **GitHub Actions** (`ubuntu-latest`), sin credenciales AWS estáticas:

1. **GitHub Actions** solicita un token JWT temporal al proveedor OIDC de GitHub (`token.actions.githubusercontent.com`).
2. **AWS STS** valida el token contra el OIDC Provider y la *trust policy* del rol `github-actions-netbox-portal-deploy`.
3. Con credenciales temporales, el runner compila la imagen `linux/arm64` (vía QEMU + Buildx con caché GHA), la sube a **Amazon ECR** (`edx-netbox-portal`) y actualiza el servicio en **Amazon ECS**.

---

## 3. Requisitos, Identidad OIDC y Permisos Mínimos

### 3.1 Identidad Federada (Terraform en `netbox-deployment`)

Definida en `terraform/environments/stag/modules/portal_service/github_oidc.tf`:

- **OIDC Provider:** `https://token.actions.githubusercontent.com` con audiencia `sts.amazonaws.com`.
- **Rol IAM:** `arn:aws:iam::787392936675:role/github-actions-netbox-portal-deploy`.
- **Restricción de origen (`token.actions.githubusercontent.com:sub`):** acepta únicamente las ramas `stag` y `main` de `nemert73/netbox-portal`, cubriendo tanto el formato estándar como el formato con IDs numéricos de GitHub:
  - `repo:nemert73/netbox-portal:ref:refs/heads/stag`
  - `repo:nemert73/netbox-portal:ref:refs/heads/main`
  - `repo:nemert73@45818287/netbox-portal@1475351108:ref:refs/heads/stag`
  - `repo:nemert73@45818287/netbox-portal@1475351108:ref:refs/heads/main`

> [!tip] Por qué se incluyen los IDs numéricos en el claim `sub`
> GitHub puede emitir el claim `sub` incluyendo los identificadores numéricos del propietario y del repositorio (`@45818287` / `@1475351108`). Mantener ambos formatos en `StringLike` evita rechazos `AccessDenied` en `sts:AssumeRoleWithWebIdentity` sin abrir comodines amplios.

### 3.2 Permisos Mínimos del Rol (`github-actions-netbox-portal-deploy-policy`)

| Bloque | Acciones | Recurso |
| :--- | :--- | :--- |
| `ECRAuth` | `ecr:GetAuthorizationToken` | `*` |
| `ECRPushPull` | `BatchCheckLayerAvailability`, `CompleteLayerUpload`, `InitiateLayerUpload`, `PutImage`, `UploadLayerPart`, `BatchGetImage`, `GetDownloadUrlForLayer`, `DescribeImages` | `arn:aws:ecr:eu-west-1:787392936675:repository/edx-netbox-portal` |
| `ECSDescribeTaskDef` | `ecs:DescribeTaskDefinition` | `*` |
| `ECSRegisterTaskDef` | `ecs:RegisterTaskDefinition` | `arn:aws:ecs:eu-west-1:787392936675:task-definition/netbox-portal-*` |
| `ECSUpdateService` | `ecs:UpdateService`, `ecs:DescribeServices` | Servicios ECS `netbox-portal-stag-service` y futuro `netbox-portal-prod-service` |
| `IAMPassRole` | `iam:PassRole` (`iam:PassedToService = ecs-tasks.amazonaws.com`) | Roles de ejecución y tarea ECS (`edx-netbox-stag-ecs-task-execution-role`, `edx-netbox-stag-ecs-task-role`) |

### 3.3 Configuración en GitHub (`nemert73/netbox-portal`)

- **Secret de repositorio (`Actions`):** `AWS_ROLE_ARN` = `arn:aws:iam::787392936675:role/github-actions-netbox-portal-deploy`.
- No se almacenan `AWS_ACCESS_KEY_ID` ni `AWS_SECRET_ACCESS_KEY`.

---

## 4. Flujo Operativo de Despliegue (Paso a Paso)

### Paso 1: Desarrollo y Validación CI (`dev` / Pull Requests)

Workflow: `.github/workflows/ci.yml` (disparado en `push` y `pull_request` sobre `dev`, `stag` y `main`).

1. Instala dependencias exactamente desde `uv.lock` (`uv sync --frozen`).
2. Ejecuta la suite completa de pruebas (`uv run pytest -q`).
3. Si los tests pasan, valida la construcción del `Dockerfile` (`docker/build-push-action` con `push: false` y caché GHA).
4. **No realiza ningún despliegue** ni requiere credenciales AWS.

### Paso 2: Despliegue Automático a Staging (`stag`)

Workflow: `.github/workflows/deploy-stag.yml` (disparado en `push` a rama `stag` o manualmente con `workflow_dispatch`).

1. **Job `test`:** ejecuta `uv sync --frozen` + `uv run pytest -q`. Si falla, bloquea el despliegue.
2. **Job `build-and-deploy-stag`:**
   - Autentica en AWS vía OIDC (`AWS_ROLE_ARN`) y hace login en ECR.
   - Configura QEMU + Buildx y compila la imagen `linux/arm64`.
   - Publica en `edx-netbox-portal` con dos etiquetas: `stag-<commit_sha>` (inmutable) y `stag-latest`.
   - Descarga la Task Definition activa (`netbox-portal-stag`), sustituye la imagen del contenedor `netbox-portal` y despliega en `netbox-portal-stag-service` (cluster `edx-infra-tools-netbox-stag`).
   - Espera a la estabilización del servicio (`wait-for-service-stability: true`) antes de marcar el run como exitoso.

### Paso 3: Promoción a Producción (`main`)

Workflow: `.github/workflows/deploy-prod.yml` (disparado manualmente vía `workflow_dispatch` sobre rama `main`).

1. Requiere introducir el input `image_tag` ya validado en Staging (ejemplo: `stag-<commit_sha>`).
2. Verifica la existencia del manifiesto en ECR y lo re-etiqueta como `prod-<commit_sha>` y `prod-latest` **sin recompilar la imagen**.
3. Actualiza la Task Definition `netbox-portal-prod` y despliega en `netbox-portal-prod-service` (cluster `edx-infra-tools-netbox-prod`).

> [!warning] Prerrequisito antes de ejecutar `deploy-prod.yml`
> El módulo `portal_service` todavía **no** está aprovisionado en `terraform/environments/prod`. No ejecute `deploy-prod.yml` hasta completar el checklist de la Sección 5.

### 4.1 Exclusiones de Disparo (`paths-ignore`)

Para evitar compilaciones y despliegues innecesarios cuando solo se actualiza documentación:

- **`netbox-portal` (`ci.yml` y `deploy-stag.yml`):** incluyen `paths-ignore` para `**.md` y `docs/**` (además, `deploy-stag.yml` ignora cambios exclusivos en `.github/workflows/ci.yml` y `.github/workflows/deploy-prod.yml`). Un commit o PR que toque únicamente ficheros Markdown o `docs/` **no** dispara CI ni despliegues en ECS.
- **`infra-netbox-management` y `netbox-deployment`:** no disponen de workflows en `.github/workflows/`, por lo que ningún cambio documental dispara ejecuciones automatizadas.
- **Cambios desplegables:** cualquier modificación en `src/**`, `tests/**`, `Dockerfile`, `pyproject.toml` o `uv.lock` sí activa el flujo correspondiente en `netbox-portal`.

---

## 5. Coordinación con Terraform (`netbox-deployment`)

### 5.1 Protección anti-drift en `stag`

En `terraform/environments/stag/modules/portal_service/main.tf`, el recurso `aws_ecs_service.portal` incluye:

```hcl
lifecycle {
  ignore_changes = [task_definition]
}
```

Esto garantiza que futuros `terraform apply` de infraestructura no reviertan la revisión de Task Definition desplegada por GitHub Actions.

### 5.2 Checklist para habilitar `prod` en el futuro

1. Replicar el módulo `portal_service` y el ingress correspondiente en `terraform/environments/prod/` (creando cluster `edx-infra-tools-netbox-prod`, servicio `netbox-portal-prod-service` y Task Definition `netbox-portal-prod`).
2. Añadir los ARNs de los roles `ecs-task-execution-role` y `ecs-task-role` de `prod` al bloque `IAMPassRole` en `github_oidc.tf`.
3. Ejecutar `terraform plan` y `terraform apply` en `prod` (y `stag` para el cambio de IAM).
4. Fusionar la versión validada de `netbox-portal` a `main` y ejecutar `Deploy Prod` desde GitHub Actions indicando el tag `stag-<sha>`.

---

## 6. Verificación Post-Despliegue y Rollback en ECS

### 6.1 Verificar estado del servicio `stag`

```bash
aws ecs describe-services \
  --cluster edx-infra-tools-netbox-stag \
  --services netbox-portal-stag-service \
  --profile edx-infra-tools-admin \
  --region eu-west-1 \
  --query 'services[0].{status:status,running:runningCount,desired:desiredCount,taskDef:taskDefinition}'
```

La respuesta esperada debe mostrar `status: "ACTIVE"`, `running: 1`, `desired: 1`. La aplicación expone `GET /healthz` en `https://portal-stag.infra.edison.es/healthz`.

### 6.2 Rollback rápido a una revisión anterior

Si una versión recién desplegada falla en runtime:

```bash
# Listar revisiones recientes de la Task Definition
aws ecs list-task-definitions \
  --family-prefix netbox-portal-stag \
  --sort DESC \
  --max-items 5 \
  --profile edx-infra-tools-admin \
  --region eu-west-1

# Revertir el servicio a la revisión estable anterior (ej. :2)
aws ecs update-service \
  --cluster edx-infra-tools-netbox-stag \
  --service netbox-portal-stag-service \
  --task-definition netbox-portal-stag:2 \
  --profile edx-infra-tools-admin \
  --region eu-west-1
```

---

## 7. Troubleshooting y Límites de GitHub Free

| Síntoma | Causa probable | Acción de diagnóstico / solución |
| :--- | :--- | :--- |
| `Not authorized to perform sts:AssumeRoleWithWebIdentity` | Rama no autorizada o claim `sub` distinto al de la *trust policy* | Consultar `aws cloudtrail lookup-events --lookup-attributes AttributeKey=EventName,AttributeValue=AssumeRoleWithWebIdentity` y verificar `userName` contra `github_oidc.tf` |
| Primer build ARM64 lento (~4–5 min) | Emulación QEMU en runner x64 `ubuntu-latest` sin caché previa | Esperado en el primer run; las ejecuciones siguientes reutilizan `cache-from: type=gha` (~1–2 min) |
| Workflows en pausa en repo privado | Agotados los 2.000 min/mes del plan GitHub Free | Revisar consumo en **GitHub Settings -> Billing**. Por defecto el límite de gasto es \$0 (no genera cargos automáticos) |
| `deploy-prod.yml` falla al buscar servicio | `portal_service` no existe aún en `prod` | Completar previamente el checklist de la Sección 5.2 |
