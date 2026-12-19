---
title: "INFRA.NETBOX.Manual_Operativo_Equipo"
publish:
  confluence:
    space: "MYCFLE"
    parent: "05_Manuales_y_guias"
  freshservice:
    folder_id: 53000044362
    status: 2
---
# INFRA.NETBOX.Manual_Operativo_Equipo

> [!info] MANUAL Y GUÍA DE PROCEDIMIENTOS
> - **Descripción:** Guía Práctica de Administración Diaria: Asistentes Automatizados, Operativa GUI y Gestión IPAM/DCIM en NetBox.
> - **Portal de Operaciones (`stag`):** `https://portal-stag.infra.edison.es` (`netbox-portal`).

### Control de Registro de Cambios

| Versión | Fecha | Autor / Rol | Resumen de Cambios |
| :--- | :--- | :--- | :--- |
| v1.0 | 2026-10-25 | Administrador de Infraestructura | Emisión inicial del manual operativo para el equipo técnico. |
| v1.1 | 2026-10-26 | Administrador de Infraestructura | Reestructuración a Markdown nativo compatible con Obsidian según directiva document-creator. |
| v1.2 | 2026-12-12 | Infraestructura IT (`carlos.garciapastor@edison.es`) | Añadido frontmatter YAML (`document-creator`) y referencias a `netbox-portal`, `Guia_Workspace_Repositorios.md` y `Playbook_Asistentes_Custom_Scripts.md`. |

---

### Índice

1. [Objetivo y Alcance del Manual](#1-objetivo-y-alcance-del-manual)
   - 1.1. [Propósito y Acceso Rápido](#11-propósito-y-acceso-rápido)
   - 1.2. [Audiencia y Perfiles Destinatarios](#12-audiencia-y-perfiles-destinatarios)
2. [Fundamentos y Semántica IPAM en NetBox](#2-fundamentos-y-semántica-ipam-en-netbox)
   - 2.1. [Modelo Relacional: Prefijos vs Direcciones IP](#21-modelo-relacional-prefijos-vs-direcciones-ip)
   - 2.2. [Semántica de la Máscara /24 y Regla de No Ocupación](#22-semántica-de-la-máscara-24-y-regla-de-no-ocupación)
3. [Regla de Oro: Simulación (Dry-Run) vs Producción (Commit)](#3-regla-de-oro-simulación-dry-run-vs-producción-commit)
4. [Operaciones Automatizadas: Asistentes Nativos (Custom Scripts)](#4-operaciones-automatizadas-asistentes-nativos-custom-scripts)
   - 4.1. [Alta Rápida de Dispositivo (dcim_01_device_wizard)](#41-alta-rápida-de-dispositivo-dcim_01_device_wizard)
   - 4.2. [Ciclo de Vida y Bajas (dcim_02_device_lifecycle)](#42-ciclo-de-vida-y-bajas-dcim_02_device_lifecycle)
   - 4.3. [Reserva Rápida IPAM (ipam_01_quick_allocate)](#43-reserva-rápida-ipam-ipam_01_quick_allocate)
   - 4.4. [Aprovisionamiento VPN B2B (vpn_01_b2b_provisioner)](#44-aprovisionamiento-vpn-b2b-vpn_01_b2b_provisioner)
5. [Operaciones Habituales en Interfaz Gráfica (GUI)](#5-operaciones-habituales-en-interfaz-gráfica-gui)
   - 5.1. [Gestión de Subredes y VLANs (IPAM)](#51-gestión-de-subredes-y-vlans-ipam)
   - 5.2. [Cableado y Parcheo Físico (DCIM)](#52-cableado-y-parcheo-físico-dcim)
   - 5.3. [Gestión de Armarios y Racks (DCIM)](#53-gestión-de-armarios-y-racks-dcim)
   - 5.4. [Circuitos WAN y Operadores (Circuits)](#54-circuitos-wan-y-operadores-circuits)
   - 5.5. [Virtualización (Virtualization)](#55-virtualización-virtualization)
   - 5.6. [Búsqueda Global y Auditoría de Cambios](#56-búsqueda-global-y-auditoría-de-cambios)
6. [Preguntas Frecuentes y Troubleshooting (FAQ)](#6-preguntas-frecuentes-y-troubleshooting-faq)

---

## 1. Objetivo y Alcance del Manual

Este manual establece el estándar operativo para los administradores de sistemas y redes encargados de la infraestructura corporativa documentada en NetBox. NetBox opera como la **Fuente Única de Verdad (Source of Truth - SoT)**; todo cambio físico o lógico debe registrarse de forma mandatoria.

### 1.1. Propósito y Acceso Rápido

* **URL de Producción (NetBox Core)**: [https://netbox.infra.edison.es](https://netbox.infra.edison.es)
* **Portal de Operaciones (Staging)**: [https://portal-stag.infra.edison.es](https://portal-stag.infra.edison.es) (`netbox-portal`)
* **Catálogo de Asistentes (Custom Scripts)**: [https://netbox.infra.edison.es/extras/scripts/](https://netbox.infra.edison.es/extras/scripts/) (ver [Playbook de Asistentes Custom Scripts](../playbooks/INFRA.NETBOX.Playbook_Asistentes_Custom_Scripts.md))
* **Guía del Workspace (3 repositorios)**: [Guía del Workspace de Repositorios](INFRA.NETBOX.Guia_Workspace_Repositorios.md)
* **Autenticación**: Credenciales nominales corporativas (SSO Entra ID).

### 1.2. Audiencia y Perfiles Destinatarios

* Ingenieros de Redes y Telecomunicaciones.
* Administradores de Sistemas e Infraestructura Cloud/On-Premise.
* Operadores de Soporte N2/N3.

---

## 2. Fundamentos y Semántica IPAM en NetBox

NetBox aplica un modelo relacional estricto con jerarquías claramente diferenciadas entre rangos de red e interfaces finales.

### 2.1. Modelo Relacional: Prefijos vs Direcciones IP

| Entidad | Modelo NetBox | Propósito | Ejemplo |
| :--- | :--- | :--- | :--- |
| **Prefijo / Subred** | `ipam.Prefix` | Segmento o rango L3 completo. Contenedor que agrupa IPs y se vincula a Sedes y VLANs. | `10.20.30.0/24` |
| **Dirección IP Host** | `ipam.IPAddress` | Dirección individual asignada a una interfaz de equipo, servicio o gateway. | `10.20.30.15/24` |

### 2.2. Semántica de la Máscara /24 y Regla de No Ocupación

> [!info] Comportamiento Nativo de NetBox con Máscaras de Host
> En NetBox, un registro `IPAddress` se almacena **siempre con la longitud de prefijo de su subred contenedora** (ej. `10.20.30.15/24`).

* **No bloquea la subred**: Asignar `10.20.30.15/24` **NO** reserva ni consume el resto del bloque. Las 253 direcciones útiles restantes continúan 100% libres y disponibles. NetBox calcula el porcentaje de ocupación sumando objetos individuales creados (1/254 = 0.39% ocupado).
* **Semántica de enrutamiento**: Llevar `/24` permite a NetBox calcular automáticamente la red (`10.20.30.0`), el broadcast (`10.20.30.255`), la puerta de enlace y asociar la IP a la tabla de rutas de su VLAN.
* **Uso exclusivo de /32**: Las direcciones `/32` en NetBox se reservan únicamente para interfaces Loopback virtuales, extremos de túneles VPN aislados o rutas estáticas a host.

---

## 3. Regla de Oro: Simulación (Dry-Run) vs Producción (Commit)

Todos los asistentes automatizados (Custom Scripts) disponen de un mecanismo de validación previa:

* **Checkbox "Commit changes" DESMARCADO (Dry-Run / Simulación)**:
  * Valida la coherencia de los campos obligatorios.
  * Verifica disponibilidad en el prefijo y calcula la siguiente IP libre.
  * **No modifica la base de datos**; cancela la transacción de forma controlada.
  * Muestra en el log el resultado simulado antes de aplicar cambios reales.
* **Checkbox "Commit changes" MARCADO (Producción)**:
  * Aplica las transacciones definitivas en la base de datos.
  * Registra la trazabilidad inmutable en el historial (*Change Log*).

> [!tip] Recomendación Operativa
> Ejecutar siempre una primera pasada con **Commit changes desmarcado**. Una vez revisado el log sin errores, marcar el checkbox y reejecutar.

---

## 4. Operaciones Automatizadas: Asistentes Nativos (Custom Scripts)

Acceso desde el menú: `Customization` > `Scripts` (URL directa: `/extras/scripts/`).

### 4.1. Alta Rápida de Dispositivo (`dcim_01_device_wizard`)

* **Ruta directa**: [/extras/scripts/4/](https://netbox.infra.edison.es/extras/scripts/4/)
* **Función**: Alta integral de un equipo físico o virtual (Switch, Firewall, AP, Servidor), generando su interfaz de gestión física y asignando la primera IP libre del prefijo seleccionado.
* **Parámetros**:
  1. `Sede (site)`: Sede física de instalación (ej. *Oficina Madrid - Esplandiú*).
  2. `Rol (device_role)`: Rol homologado (*Switch*, *Access Point*, *Firewall*, *Server*).
  3. `Modelo (device_type)`: Plantilla de hardware (ej. *FortiSwitch-148F*, *U6 Pro*).
  4. `Nombre (device_name)`: Hostname corporativo normalizado (ej. `SW-ESPLAN-02`).
  5. `Subred IPAM (prefix)`: Subred donde obtener la IP de gestión.
  6. `Interfaz (interface_name)`: Puerto físico principal (por defecto `eth0`).

### 4.2. Ciclo de Vida y Bajas (`dcim_02_device_lifecycle`)

* **Ruta directa**: [/extras/scripts/5/](https://netbox.infra.edison.es/extras/scripts/5/)
* **Función**: Prevenir registros huérfanos, cables flotantes o IPs bloqueadas al desmantelar o mover equipamiento.
* **Acciones**:
  * **Reubicar en otra Sede (`relocate`)**: Mueve el equipo a una nueva ubicación, desconectando el cableado previo y liberando el direccionamiento IP de la sede origen.
  * **Baja Operativa (`decommission`)**: Cambia estado a `decommissioning`, retira cables físicos y devuelve las IPs al pool libre, conservando el serial y el histórico de hardware.
  * **Baja Definitiva y Purga (`purge`)**: Eliminación completa del dispositivo y sus interfaces de la base de datos.

### 4.3. Reserva Rápida IPAM (`ipam_01_quick_allocate`)

* **Ruta directa**: [/extras/scripts/6/](https://netbox.infra.edison.es/extras/scripts/6/)
* **Función**: Asignación atómica de una dirección IP libre a un servicio, host, impresora o servidor.
* **Paso a paso**:
  1. `Prefijo / Subred Contenedora (prefix)`: Seleccionar subred de destino (ej. `192.168.10.0/24`).
  2. `Descripción / Propósito (purpose)`: Motivo de la asignación (ej. *Impresora Multifunción Planta 1*).
  3. `Nombre DNS (dns_name)`: FQDN opcional.
  4. `Estado (status)`: `active` o `reserved`.
  5. `Dispositivo Destino (device)` e `Interfaz (interface_name)`: Opcionales para vinculación directa al equipo.
  6. `Establecer como IP Primaria (set_as_primary)`: Define la IP como `Primary IPv4`.

#### ¿Dónde consultar el resultado tras la ejecución?

1. **En la pantalla de Job Results**:
   Al pulsar *Run Script*, la salida en pantalla detalla la IP asignada:
   ```text
   [INFO] Localizada próxima IP libre: 192.168.10.22/24
   [SUCCESS] Dirección IP 192.168.10.22/24 reservada con propósito: 'Impresora Multifunción Planta 1'.
   
   Reserva de IP completada:
   - Dirección: 192.168.10.22/24
   - Prefijo: 192.168.10.0/24
   - Propósito: Impresora Multifunción Planta 1
   - Dispositivo: Ninguno
   - Modo: PRODUCCIÓN
   ```
2. **En la vista de Prefijos**: Menú `IPAM` > `Prefixes` > Clic en la subred > Pestaña **"IP Addresses"**.
3. **En el dispositivo**: Si se vinculó a un equipo, en `DCIM` > `Devices` > [Equipo] > Pestaña *Interfaces*.

### 4.4. Aprovisionamiento VPN B2B (`vpn_01_b2b_provisioner`)

* **Función**: Registro de túneles IPsec Site-to-Site, perfiles de cifrado (Fase 1 / Fase 2) y prefijos remotos inter-sede.

---

## 5. Operaciones Habituales en Interfaz Gráfica (GUI)

Procedimientos para la gestión manual diaria sin uso de scripts:

### 5.1. Gestión de Subredes y VLANs (IPAM)

#### Crear una nueva subred / prefijo
1. Ir a **`IPAM` > `Prefixes`** y pulsar **`+ Add`**.
2. Indicar:
   * **Prefix**: Notación CIDR (ej. `172.16.40.0/24`).
   * **Status**: `Active` o `Planned`.
   * **Site**: Sede física.
   * **VLAN**: Asociar a la VLAN correspondiente si existe.
   * **Description**: Uso funcional del rango.
3. Guardar con **`Create`**.

#### Obtener el siguiente prefijo libre de un bloque padre
1. Ir a **`IPAM` > `Prefixes`** y abrir el prefijo padre contenedor (ej. `10.50.0.0/16`).
2. Entrar en la pestaña **`Child Prefixes`**.
3. Pulsar el botón **`+ Add next available prefix`**.
4. Indicar la máscara deseada (ej. `24`), descripción y pulsar **`Create`**.

#### Crear una VLAN
1. Ir a **`IPAM` > `VLANs`** > **`+ Add`**.
2. Indicar **VLAN ID** (1-4094), **Name** descriptivo y **Site** o **VLAN Group**.
3. Guardar con **`Create`**.

#### Comprobar la saturación de subredes
* En **`IPAM` > `Prefixes`**, la columna **Utilization** muestra una barra de porcentaje:
  * Verde: < 75%
  * Amarillo: 75% - 90%
  * Rojo: > 90% (requiere ampliación o depuración).

---

### 5.2. Cableado y Parcheo Físico (DCIM)

#### Conectar dos puertos físicos
1. Localizar el equipo origen en **`DCIM` > `Devices`**.
2. Ir a la pestaña **`Interfaces`** y ubicar el puerto deseado (ej. `port24`).
3. En la columna de acciones, pulsar **`Connect`** > **`Cable`**.
4. Configurar:
   * **Side B**: Dispositivo de destino e interfaz receptora.
   * **Type**: `CAT6`, `CAT6A`, `Fiber Single-mode OS2` o `Fiber Multi-mode OM4`.
   * **Status**: `Connected`.
5. Guardar con **`Create`**.

#### Desconectar un cable
1. En la pestaña *Interfaces*, hacer clic sobre el identificador del cable (ej. `#1042`).
2. Pulsar **`Delete`** para liberar ambos extremos.

---

### 5.3. Gestión de Armarios y Racks (DCIM)

#### Montar un equipo en un Rack
1. Abrir la ficha del equipo en **`DCIM` > `Devices`** y pulsar **`Edit`**.
2. En la sección *Location*:
   * **Rack**: Armario técnico de destino (ej. `RACK-CPD-01`).
   * **Position (U)**: Unidad de inicio (ej. `U18`).
   * **Face**: Cara de montaje (`Front` o `Rear`).
3. Guardar cambios.

#### Ver el alzado gráfico del armario
* En **`DCIM` > `Racks`**, seleccionar el rack para ver la ocupación gráfica de unidades frontales y traseras con slots disponibles.

---

### 5.4. Circuitos WAN y Operadores (`Circuits`)

1. Ir a **`Circuits` > `Circuits`** > **`+ Add`**.
2. Completar:
   * **Circuit ID**: Identificador del proveedor (ej. `CIR-SARENET-FTTH-84920`).
   * **Provider**: Operador (ej. *Sarenet*, *Telefónica*, *Colt*).
   * **Type**: `Internet FTTH`, `MPLS`, etc.
   * **Commit rate**: Ancho de banda en Kbps (ej. `1000000` = 1 Gbps).
3. Configurar **Circuit Terminations** asociando el extremo A a la interfaz WAN del Firewall o Router.

---

### 5.5. Virtualización (`Virtualization`)

1. Ir a **`Virtualization` > `Virtual Machines`** > **`+ Add`**.
2. Asignar el **Cluster** de hipervisores (ej. *Hub0-Proxmox-Cluster*).
3. Especificar recursos: **vCPUs**, **Memory (MB)** y **Disk (GB)**.
4. En la ficha de la VM, acceder a la pestaña **`Interfaces`** para añadir la vNIC y asociar la dirección IP correspondiente.

---

### 5.6. Búsqueda Global y Auditoría de Cambios

#### Atajo de Búsqueda Rápida `/`
* Pulsar la tecla **`/`** en cualquier momento para activar el buscador global:
  * Dirección IP o fragmento (ej. `192.168.10.`).
  * Dirección MAC (ej. `70:4c:a5:`).
  * Número de serie o etiqueta de activo.
  * Hostname o parte del nombre de un equipo.

#### Auditoría de Modificaciones (Change Log)
* Menú **`Operations` > `Change Log`**: Registra usuario, marca de tiempo, objeto afectado y comparativa de valores anteriores y nuevos (*Before vs After*).

---

## 6. Preguntas Frecuentes y Troubleshooting (FAQ)

### P1: He ejecutado el script `ipam_01_quick_allocate`, ¿cómo sé qué dirección IP asignó?
Al finalizar la ejecución, la pantalla de **Job Results** muestra el resumen en texto claro:
`Dirección: 10.x.y.z/24`. También se puede consultar en **`IPAM` > `Prefixes`** > [Prefijo] > pestaña *IP Addresses*.

### P2: ¿Por qué la IP se registra como `/24` si pertenece a un único host?
Es el estándar de modelado de NetBox. La máscara `/24` asocia el host a su subred para deducir gateway, broadcast y pertenencia a VLAN. **No bloquea ni satura el resto de las IPs del bloque**; las 253 IPs útiles restantes continúan disponibles.

### P3: El script devuelve el error `Prefijo sin direcciones disponibles`. ¿Cómo proceder?
El prefijo seleccionado ha alcanzado el 100% de ocupación. Se debe dar de alta una nueva subred en **`IPAM` > `Prefixes`** o tramitar la ampliación del direccionamiento de la sede.

### P4: ¿Cómo dar de baja un dispositivo sin generar inconsistencias relacionales?
Utilizar el asistente **`dcim_02_device_lifecycle`** con la acción **`decommission`**. El script desconecta automáticamente cables físicos e interfaces y devuelve las IPs al pool disponible, conservando el registro del hardware para auditoría.
