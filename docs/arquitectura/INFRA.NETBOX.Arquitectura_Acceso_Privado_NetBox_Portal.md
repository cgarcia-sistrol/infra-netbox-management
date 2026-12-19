---
title: "INFRA.NETBOX.Arquitectura_Acceso_Privado_NetBox_Portal"
publish:
  confluence:
    space: "MYCFLE"
    parent: "01_Arquitectura_y_estandares"
  freshservice:
    folder_id: 53000044362
    status: 2
---
# INFRA.NETBOX.Arquitectura_Acceso_Privado_NetBox_Portal

> [!info] DOCUMENTO TÉCNICO DE ARQUITECTURA (LLD)
> - **Descripción:** Diseño de Bajo Nivel (LLD) de la arquitectura de acceso privado end-to-end hacia NetBox (producción y staging) y `netbox-portal` (staging) mediante VPN corporativa, Transit Gateway, Private ALB centralizado y DNS Split-Horizon.
> - **Dominios:** `netbox.infra.edison.es`, `netbox-stag.infra.edison.es`, `portal-stag.infra.edison.es` | AWS `edx-infra-tools` (`787392936675`, `eu-west-1`).
> - **Propietario:** `infra.it@edison.es` | **Autor:** `carlos.garciapastor@edison.es`

### Control de Registro de Cambios

| Versión | Fecha | Autor / Rol | Resumen de Cambios |
| :--- | :--- | :--- | :--- |
| v1.0 | 2026-12-18 | Infraestructura IT (`carlos.garciapastor@edison.es`) | Emisión inicial del documento LLD: topología de acceso privado, servicios ECS en `edx-infra-tools`, DNS Split-Horizon, validación end-to-end y plan de rollback. |

---

### Índice

1. [Visión General y Alcance](#1-visión-general-y-alcance)
2. [Catálogo de Servicios en `edx-infra-tools`](#2-catálogo-de-servicios-en-edx-infra-tools)
3. [Flujo de Conectividad End-to-End](#3-flujo-de-conectividad-end-to-end)
4. [Arquitectura DNS Split-Horizon](#4-arquitectura-dns-split-horizon)
5. [Dependencias Cross-Proyecto](#5-dependencias-cross-proyecto)
6. [Validación End-to-End](#6-validación-end-to-end)
7. [Resumen de Rollback](#7-resumen-de-rollback)

---

## 1. Visión General y Alcance

El acceso a los entornos de **NetBox** y **Portal de Operaciones (`netbox-portal`)** se realiza exclusivamente por red privada corporativa (clientes VPN y sedes físicas), sin exposición pública en Internet. El tráfico termina TLS 1.3 en el Application Load Balancer privado centralizado (`edx-networking-private-alb`) alojado en la cuenta `edx-networking` (`10.100.0.0/16`) y se enruta hacia los contenedores ECS en la cuenta `edx-infra-tools` (`787392936675`, VPC `vpc-09d5432dc22433231`, `10.105.0.0/22`) a través del VPC Peering `pcx-057b2c374473c36bb`.

![INFRA.NETBOX.Arquitectura_Acceso_Privado_NetBox_Portal-1](resources/INFRA.NETBOX.Arquitectura_Acceso_Privado_NetBox_Portal-1.png)

> [!note] PRINCIPIO DE DISEÑO
> - **Cero exposición pública:** La zona pública `edison.es.` no contiene registros `A` ni `CNAME` resolubles externamente para `*.infra.edison.es`; únicamente aloja registros CNAME de validación ACM.
> - **Preservación de IP origen:** Los firewalls FortiGate HUB-0 y HUB-2 no aplican NAT hacia AWS (`NO NAT`), permitiendo trazabilidad directa de la IP cliente hasta el ALB privado.

---

## 2. Catálogo de Servicios en `edx-infra-tools`

Todos los backends residen en la cuenta `edx-infra-tools` (`787392936675`, región `eu-west-1`), dentro de la VPC `vpc-09d5432dc22433231` (`10.105.0.0/22`), protegidos por el Security Group `sg-netbox-ecs` (`sg-06e304ee69461d0ce`) que restringe la entrada de los puertos `8080` y `8085` exclusivamente al CIDR del ALB privado en `edx-networking` (`10.100.0.0/16`).

| Servicio / FQDN | Entorno | Clúster ECS | Target Group | IP:Puerto Destino | Regla ALB |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `netbox.infra.edison.es` | Producción | `edx-infra-tools-netbox` | `tg-netbox-infra-8080` | `10.105.0.47:8080` | `110` (`host-header`) |
| `netbox-stag.infra.edison.es` | Staging | `edx-infra-tools-netbox-stag` | `tg-netbox-stag-8080` | `10.105.0.24:8080` | `310` (`host-header`) |
| `portal-stag.infra.edison.es` | Staging | `edx-infra-tools-netbox-stag` | `tg-portal-stag-8085` | `10.105.0.24:8085` | `320` (`host-header`) |
| `portal.infra.edison.es` | Producción | Despliegue futuro | Despliegue futuro | Despliegue futuro | Despliegue futuro |

---

## 3. Flujo de Conectividad End-to-End

El camino de red completo desde el puesto del usuario hasta la tarea ECS sigue la secuencia:

1. **Origen Corporativo:**
   - **Clientes VPN SSL/IPSec:** pool `10.121.148.0/24` (HUB-0) o `10.121.152.0/24` (HUB-2).
   - **Redes físicas de sedes:** grupos `edx-main-offices-networks` y `edx-branch-offices-networks`.
2. **Perímetro Corporativo (FortiGate HUB-0 / HUB-2):** Enruta el tráfico hacia AWS por túneles IPSec sobre BGP sin aplicar NAT (`NO NAT`), aplicando políticas de acceso explícitas hacia `10.100.0.0/16`.
3. **AWS Transit Gateway (`tgw-0fc3fc1ed4bc6ae37`):** Recibe los paquetes desde los attachments VPN de HUB-0/HUB-2 y los entrega a la VPC de `edx-networking` (`10.100.0.0/16`).
4. **Ingress Centralizado (`edx-networking-private-alb`):**
   - **IPs privadas:** `10.100.137.171` y `10.100.146.19` (Multi-AZ).
   - **Terminación TLS:** HTTPS `:443` con política TLS 1.3 y certificado ACM `*.infra.edison.es`.
   - **Enrutamiento L7:** Evalúa cabecera `Host` mediante reglas `110` (`netbox.infra.edison.es`), `310` (`netbox-stag.infra.edison.es`) y `320` (`portal-stag.infra.edison.es`). Cualquier otro `Host` recibe respuesta por defecto `404`.
5. **VPC Peering (`pcx-057b2c374473c36bb`):** Interconecta `edx-networking` (`10.100.0.0/16`) con `edx-infra-tools` (`10.105.0.0/22`).
6. **Backend ECS (`edx-infra-tools`):** El Security Group `sg-netbox-ecs` (`sg-06e304ee69461d0ce`) autoriza el tráfico HTTP `:8080` / `:8085` procedente del ALB hacia las tareas ECS correspondientes.

---

## 4. Arquitectura DNS Split-Horizon

La resolución de nombres garantiza que los clientes corporativos y las cargas dentro de AWS resuelvan los FQDNs privados hacia las IPs internas del ALB sin exposición pública:

| Plano DNS | Servidor / Zona | Tipo de Registro | Valor / Destino | Propósito |
| :--- | :--- | :--- | :--- | :--- |
| **Corporativo (On-Prem / VPN)** | Active Directory DNS Azure (`10.10.2.4` / `10.10.2.5`) | `CNAME` | `internal-edx-networking-private-alb-1644179715.eu-west-1.elb.amazonaws.com` | Resolución para clientes VPN y sedes físicas hacia el DNS interno del ALB. |
| **AWS Privado (VPC)** | Route 53 Private Hosted Zone `infra.edison.es.` (`Z09528472NLT9OXH1WCM3`) | `A` (Alias) | `edx-networking-private-alb` (`10.100.137.171` / `10.100.146.19`) | Resolución interna dentro de VPCs asociadas en AWS. |
| **AWS Público** | Route 53 Public Hosted Zone `edison.es.` | Sin registro `A` (solo `CNAME` ACM) | Validación DNS de certificado `*.infra.edison.es` | Emisión y renovación automática de certificados TLS sin publicar IPs. |

---

## 5. Dependencias Cross-Proyecto

Para evitar duplicidad documental, la configuración detallada de los componentes compartidos fuera del alcance de `infra-netbox-management` se mantiene en sus respectivos repositorios maestros:

- **Ingress Centralizado AWS (`aws-management`):** Consultar [INFRA.AWS.Arquitectura_Ingress_Centralizado_Edx_Networking](https://github.com/cgarcia-sistrol/aws-management/blob/main/docs/Architecture/INFRA.AWS.Arquitectura_Ingress_Centralizado_Edx_Networking.md) para el detalle de listeners, reglas de ALB, VPC Peering `pcx-057b2c374473c36bb`, Prefix Lists, Route 53 y módulos Terraform de `edx-networking`.
- **Perímetro VPN, FortiGate y Entra ID (`infra-redes`):** Consultar [INFRA.ESTRED.Acceso_VPN_NetBox_FMG_EntraID](https://github.com/cgarcia-sistrol/infra-redes/blob/master/docs/05_Politicas_y_configuraciones/INFRA.ESTRED.Acceso_VPN_NetBox_FMG_EntraID.md) para las políticas de firewall en FortiManager (HUB-0 / HUB-2), grupos `edx-main-offices-networks` / `edx-branch-offices-networks`, rutas BGP hacia `tgw-0fc3fc1ed4bc6ae37` y SSO Entra ID.

---

## 6. Validación End-to-End

Las pruebas de verificación ejecutadas desde cliente conectado por VPN corporativa confirman la resolución DNS, el camino de red sin NAT y la respuesta HTTP/TLS de los tres servicios:

| Prueba | Comando / Método | Resultado Esperado | Estado |
| :--- | :--- | :--- | :--- |
| **Resolución DNS (`dig`)** | `dig +short netbox.infra.edison.es @10.10.2.4` | Devuelve `CNAME` a `internal-edx-networking-private-alb-1644179715.eu-west-1.elb.amazonaws.com` e IPs `10.100.137.171` / `10.100.146.19`. | Verificado |
| **Trazabilidad L3 (`traceroute`)** | `traceroute -n 10.100.137.171` | Salto por túnel VPN -> FortiGate HUB -> TGW `tgw-0fc3fc1ed4bc6ae37` -> VPC `10.100.0.0/16` sin pérdida de paquetes. | Verificado |
| **HTTP/TLS NetBox Prod (`curl`)** | `curl -sI https://netbox.infra.edison.es` | `HTTP/2 302` (redirección a `/login/`), certificado TLS 1.3 válido `*.infra.edison.es`. | Verificado |
| **HTTP/TLS NetBox Stag (`curl`)** | `curl -sI https://netbox-stag.infra.edison.es` | `HTTP/2 302` (redirección a `/login/`), certificado TLS 1.3 válido. | Verificado |
| **HTTP/TLS Portal Stag (`curl`)** | `curl -s -o /dev/null -w "%{http_code}\n" https://portal-stag.infra.edison.es` | `200` (GET directo operativo sobre `:8085`). | Verificado |

---

## 7. Resumen de Rollback

En caso de incidencia tras cambios en reglas de acceso o enrutamiento privado, el procedimiento de reversión se ejecuta por capas independientes sin impacto en datos persistentes:

1. **Capa ALB (`edx-networking`):** Eliminar o deshabilitar las reglas `110`, `310` o `320` en `edx-networking-private-alb` (el tráfico cae a la regla por defecto `404`) y revertir el cambio en `aws-management`.
2. **Capa DNS Split-Horizon:** Retirar el registro `CNAME` en Active Directory DNS (`10.10.2.4` / `10.10.2.5`) o el registro `A` Alias en la zona privada `infra.edison.es.` (`Z09528472NLT9OXH1WCM3`).
3. **Capa Seguridad ECS (`edx-infra-tools`):** Revocar en `sg-netbox-ecs` (`sg-06e304ee69461d0ce`) la regla de entrada desde `10.100.0.0/16` a los puertos `8080`/`8085`.
4. **Capa Perímetro (`infra-redes`):** Deshabilitar la política de firewall en FortiGate HUB-0/HUB-2 mediante FortiManager.
