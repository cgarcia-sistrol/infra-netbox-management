---
title: "INFRA.NETBOX.Analisis_Diferencias_CMDB_vs_NetBox"
publish:
  confluence:
    space: "REDES"
    parent: "01_Arquitectura_y_estandares"
  freshservice:
    folder_id: 53000044362
    status: 2
---

# INFRA.NETBOX.Analisis_Diferencias_CMDB_vs_NetBox

## 1. Resumen Ejecutivo y Diagnóstico Global

El presente documento evalúa la coherencia entre el catálogo de atributos y requisitos de obligatoriedad definidos en las especificaciones del modelo de gestión (**Secciones 3.7.1 a 3.7.5 y SIM**) y la implementación real y nativa de **NetBox v4.x** desplegada en el entorno corporativo (`netbox.infra.edison.es`).

> [!IMPORTANT]
> **Conclusión del Diagnóstico**: El modelo analizado **no es coherente** con el esquema nativo de NetBox ni con la configuración actual del sistema. La especificación responde a un catálogo de **CMDB / ITSM (orientado a gestión de servicios, auditoría y ciclo de vida de activos)**, mientras que NetBox opera como un **DCIM / IPAM (Source of Truth técnico de modelado físico y lógico de red)**.

### Indicadores Clave de Brecha

```mermaid
pie title Distribución de Compatibilidad de Campos con NetBox Core
    "Campos Nativos Coincidentes" : 18
    "Divergencia de Tipo / Modelado Relacional" : 14
    "Inexistentes en NetBox (Requieren Custom Fields)" : 28
    "Métricas Operativas / Dinámicas (Fuera de Ámbito DCIM)" : 11
```

1. **Incompatibilidad de Obligatoriedad**: NetBox aplica dependencias relacionales estrictas. En NetBox, al crear un `dcim.device`, únicamente **`device_type`**, **`role`** y **`site`** son obligatorios. Exigir atributos como `IP de gestión`, `Número de serie` o `Nombre` como obligatorios en la entidad base bloquea los flujos de aprovisionamiento automatizado e ingesta secuencial.
2. **Campos Operativos y Dinámicos**: Múltiples atributos del pliego (ej. `Puertos utilizados`, `Consumo PoE`, `Número de políticas`, `Configuración respaldada`, `Monitorizado`) son datos de telemetría y estado en tiempo real. NetBox no es una herramienta de monitorización ni de backup; su función es registrar el estado deseado (*intended state*).
3. **Ausencia de Custom Fields en Producción**: En la instancia productiva actual de NetBox, la tabla `dcim.device` cuenta con **cero (0)** Custom Fields configurados.

---

## 2. Análisis Detallado por Entidad

### 2.1. Dispositivo de Red General (Sección 3.7.1)

Aplica como base común para todo hardware de red (Firewalls, Switches, Routers, APs).

| Atributo Pliego | Tipo Pliego | Oblig. Pliego | Equivalente NetBox | Estado NetBox | Oblig. NetBox | Evaluación de Coherencia |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Nombre del dispositivo** | Texto | **Sí** | `device.name` | Nativo | **No** (Opcional) | **Discrepancia**: NetBox permite dispositivos sin nombre (ej. equipos no nombrados aún). |
| **Tipo de dispositivo** | Lista | **Sí** | `device.role` (`dcim.devicerole`) | Nativo | **Sí** | **Coherente**: Define la función operativa en red. |
| **Número de serie** | Texto único | **Sí** | `device.serial` | Nativo | **No** (Opcional) | **Discrepancia**: Opcional en NetBox y sin validación de unicidad global estricta por defecto. |
| **Fabricante** | Referencia | **Sí** | `device_type.manufacturer` | Nativo | **Sí** (indirecto) | **Modelado diferente**: Cuelga de `DeviceType`, no es un campo directo de `Device`. |
| **Modelo** | Texto norm. | **Sí** | `device_type.model` | Nativo | **Sí** (indirecto) | **Modelado diferente**: Normalizado dentro de `DeviceType`. |
| **IP de gestión** | Texto | **Sí** | `device.primary_ip4` (`ipam.ipaddress`) | Nativo | **No** (Opcional) | **Discrepancia crítica**: En NetBox es una relación relacional con IPAM. Requiere que la IP y la interfaz existan previamente. No puede ser obligatoria en creación base. |
| **MAC principal** | Texto | **No** | `interface.mac_address` | Nativo | **No** | **Coherente en obligatoriedad**: Reside en `dcim.interface`, no en el objeto dispositivo. |
| **Sistema operativo/firmware** | Texto | **Sí** | `device.platform` (`dcim.platform`) | Nativo | **No** (Opcional) | **Discrepancia**: Es una clave foránea a catálogo `Platform`, no texto libre. |
| **Versión de firmware** | Texto | **Sí** | *Ninguno* (o `comments`) | **No existe** | **N/A** | **Faltante**: NetBox core no almacena versión de software estructurada en el dispositivo. |
| **Ubicación** | Relación | **Sí** | `site` + `location` | Nativo | `site`: **Sí** / `loc`: **No** | **Modelado diferente**: NetBox divide en Sede obligatoria (`site`) y Ubicación específica opcional (`location`). |
| **Rack** | Relación/texto | Condicional | `device.rack` (`dcim.rack`) | Nativo | **No** (Opcional) | **Coherente**: Válido para equipos enracados; NetBox soporta equipos sin rack. |
| **Entorno** | Lista | **Sí** | *Ninguno* | **No existe** | **N/A** | **Faltante**: Requiere Custom Field (`choice_set`) o emulación mediante Tenants / Tags. |
| **Zona de red** | Lista | **Sí** | *Ninguno* | **No existe** | **N/A** | **Faltante**: Requiere Custom Field o Tags específicos. |
| **Criticidad** | Lista | **Sí** | *Ninguno* | **No existe** | **N/A** | **Faltante**: NetBox core no clasifica criticidad operativa (Gold/Silver/Bronze). |
| **Configuración respaldada** | Booleano | **Sí** | *Ninguno* | **No existe** | **N/A** | **Fuera de ámbito**: Estado operacional externo (Oxidized/Unimus/Git). |
| **Última copia configuración** | Fecha y hora | Condicional | *Ninguno* | **No existe** | **N/A** | **Fuera de ámbito**: Timestamp de herramientas de backup. |
| **Monitorizado** | Booleano | **Sí** | *Ninguno* | **No existe** | **N/A** | **Fuera de ámbito**: Perteneciente al sistema de monitorización (PRTG). |
| **Redundante** | Booleano | **No** | *Virtual Chassis / LAG* | **No existe como bool** | **N/A** | **Modelado diferente**: NetBox modela HA mediante objetos de agrupación lógica. |
| **Dispositivo par** | Relación | **No** | `virtual_chassis.members` | Nativo | **No** | **Modelado diferente**: Se relaciona mediante la pertenencia compartida a un `Virtual Chassis`. |
| **Contrato de soporte** | Relación | **No** | *Ninguno en Device* | **No existe** | **N/A** | **Faltante**: Gestión de garantías/contratos no incluida en el core DCIM. |
| **Fecha fin de soporte** | Fecha | **No** | *Ninguno en Device* | **No existe** | **N/A** | **Faltante**: Gestión EoL/EoS ausente en core de dispositivos. |
| **Último parche** | Fecha | **No** | *Ninguno* | **No existe** | **N/A** | **Faltante**: Auditoría de parches ausente en NetBox. |

---

### 2.2. Firewall (Sección 3.7.2 - Atributos Adicionales)

| Atributo Pliego | Tipo Pliego | Oblig. Pliego | Equivalente NetBox | Estado NetBox | Oblig. NetBox | Evaluación de Coherencia |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Función perimetral o interna** | Lista controlada | **Sí** | `role` o Tags | Parcial | **No** | **Discrepancia**: NetBox usa `role` general (ej. `Firewall`) o Tags (`perimeter`, `internal`). No hay selector dedicado. |
| **Alta disponibilidad** | Booleano | **Sí** | `dcim.virtualchassis` | Modelado | **No** | **Modelado diferente**: Se deduce de si el equipo pertenece a un Virtual Chassis / Cluster HA. No es booleano. |
| **Nodo activo/pasivo** | Lista controlada | Condicional | `vc_position` / `vc_priority` | Nativo | **No** | **Modelado diferente**: Resuelto por prioridades numéricas de Virtual Chassis. |
| **Zonas conectadas** | Relación múltiple | **Sí** | `ipam.vrf` / `dcim.interface` | Parcial | **No** | **Modelado diferente**: En NetBox una "zona" se traduce en interfaces L3, VLANs o VRFs asociadas. |
| **Número de políticas** | Número entero | **Sí** | *Ninguno* | **No existe** | **N/A** | **Fuera de ámbito**: Dato volumétrico del plano de control del firewall. |
| **Gestión centralizada** | Booleano | **Sí** | *Ninguno* | **No existe** | **N/A** | **Faltante**: Indicaría control por FortiManager; requeriría Custom Field booleano. |
| **Sistema de logs** | Relación (SIEM) | **Sí** | *Ninguno* | **No existe** | **N/A** | **Fuera de ámbito**: Relación de destino de telemetría (FortiAnalyzer/Splunk). |
| **Última revisión de reglas** | Fecha | **Sí** | *Ninguno* | **No existe** | **N/A** | **Faltante**: Auditoría de seguridad ITIL; no existe en NetBox core. |
| **Responsable de seguridad** | Ref. Usuario/Grupo | **Sí** | `device.owner` (`users.owner`) | Nativo (v4) | **No** (Opcional) | **Discrepancia**: NetBox v4 dispone de Ownership genérico, no segregado por ámbito de seguridad. |
| **Fecha renovación suscripción** | Fecha | Condicional | *Ninguno* | **No existe** | **N/A** | **Faltante**: Ciclo de vida de suscripción FortiCare. |
| **Licencias seguridad asociadas** | Relación múltiple | Condicional | *Ninguno* | **No existe** | **N/A** | **Faltante**: NetBox carece de entidad de licencias de software/seguridad. |

---

### 2.3. Switch (Sección 3.7.3 - Atributos Adicionales)

| Atributo Pliego | Tipo Pliego | Oblig. Pliego | Equivalente NetBox | Estado NetBox | Oblig. NetBox | Evaluación de Coherencia |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Número de puertos** | Número entero | **Sí** | Conteo de `dcim.interface` | Derivado | Automático | **Modelado diferente**: En NetBox no se escribe un número; se modelan las interfaces reales una a una. |
| **Puertos utilizados** | Número entero | **Sí** | Conteo cables / enlaces | Dinámico | N/A | **Discrepancia**: Es un cálculo operacional derivado de `interface.cable` o `enabled`. |
| **Capacidad PoE** | Vatios (W) | **No** | `power_port.maximum_draw` | Parcial | **No** | **Modelado diferente**: Parcialmente contemplado en puertos de alimentación física, no como presupuesto PoE global. |
| **Consumo PoE** | Vatios (W) | **No** | *Ninguno* | **No existe** | **N/A** | **Fuera de ámbito**: Telemetría operativa dinámica. |
| **Stack** | Relación | Condicional | `dcim.virtualchassis` | Nativo | **No** | **Coherente**: Se modela como objeto `Virtual Chassis`. |
| **Switch principal stack** | Relación | Condicional | `virtual_chassis.master` | Nativo | **No** | **Coherente**: NetBox define explícitamente el nodo `master` del Virtual Chassis. |
| **VLAN gestionadas** | Relación múltiple | **Sí** | `interface.tagged_vlans` | Nativo | **No** | **Modelado diferente**: Las VLANs se asignan a las interfaces del switch, no en un saco común en el chasis. |
| **Velocidad de uplink** | Lista controlada | **Sí** | `interface.speed` | Nativo | **No** | **Modelado diferente**: Se define a nivel de interfaz física (Gbps/Mbps), no a nivel global de switch. |

---

### 2.4. Punto de Acceso (Sección 3.7.4 - Atributos Adicionales)

| Atributo Pliego | Tipo Pliego | Oblig. Pliego | Equivalente NetBox | Estado NetBox | Oblig. NetBox | Evaluación de Coherencia |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Controlador** | Relación | Condicional | `wireless.wirelesslangroup` | Parcial | **No** | **Discrepancia**: En NetBox se agrupan por Wireless LAN Groups o Cluster; no hay relación explícita a controladora UniFi/WLC en Device. |
| **SSID proporcionados** | Relación múltiple | **Sí** | `wireless.wirelesslan` | Nativo | **No** | **Modelado diferente**: En NetBox v4 los SSIDs se vinculan a interfaces inalámbricas o grupos, no directamente al chasis. |
| **Estándar Wi-Fi** | Lista controlada | **Sí** | *Ninguno en Device* | **No existe** | **N/A** | **Faltante**: NetBox lo infiere del `DeviceType` (ej. U7 Pro -> Wi-Fi 7), no como atributo editable. |
| **Banda** | Lista múltiple | **Sí** | `wireless.wirelesslan.frequency` | Parcial | **No** | **Modelado diferente**: La banda (2.4/5/6 GHz) cuelga de la WLAN/interfaz, no del AP global. |
| **Canal** | Entero / Lista | **Sí** | `wireless.wirelesslink` / Custom | **No existe en AP** | **N/A** | **Fuera de ámbito**: Asignación dinámica de canal RF de controladora. |
| **Potencia** | Decimal (dBm) | Condicional | `interface.tx_power` | Nativo | **No** | **Coherente conceptualmente**: Reside en la interfaz de radio física. |
| **Zona de cobertura** | Relación | **Sí** | `device.location` | Nativo | **No** (Opcional) | **Discrepancia**: NetBox usa `location` (ej. Planta 1, Comedor). No existe objeto "Área de Cobertura". |
| **Estado de antenas** | Lista controlada | **Sí** | *Ninguno* | **No existe** | **N/A** | **Fuera de ámbito**: Parámetro operativo de RF. |

---

### 2.5. Segmento de Red (Sección 3.7.5 - IPAM)

| Atributo Pliego | Tipo Pliego | Oblig. Pliego | Equivalente NetBox | Estado NetBox | Oblig. NetBox | Evaluación de Coherencia |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Nombre del segmento** | Texto | **Sí** | `prefix.description` / `vlan.name` | Nativo | `vlan`: **Sí** / `prefix`: **No** | **Discrepancia**: En NetBox el Prefijo tiene descripción opcional; el nombre vive en la VLAN. |
| **Tipo** | Lista | **Sí** | `prefix.role` (`ipam.role`) | Nativo | **No** (Opcional) | **Discrepancia**: En NetBox el rol IPAM es opcional. |
| **Dirección de red** | Texto | **Sí** | `prefix.prefix` (`ipam.prefix`) | Nativo | **Sí** | **Coherente**: Define la red (ej. `10.157.17.0/25`). |
| **Máscara o prefijo** | Texto/número | **Sí** | Integrado en `prefix.prefix` | Nativo | **Sí** | **Coherente**: NetBox maneja CIDR estricto de forma nativa. |
| **VLAN** | Número | Condicional | `prefix.vlan` (`ipam.vlan`) | Nativo | **No** (Opcional) | **Coherente**: Relación opcional/condicional entre Prefijo y VLAN. |
| **Entorno** | Lista | **Sí** | `prefix.tenant` / Tags | Parcial | **No** | **Faltante**: No existe campo `entorno` nativo; requiere Custom Field o Tenant. |
| **Zona de seguridad** | Lista | **Sí** | `prefix.vrf` / `scope` / Tags | Parcial | **No** | **Faltante**: No hay campo nativo de zona de seguridad en IPAM. |
| **Ubicación** | Relación | **No** | `prefix.site` / `prefix.scope` | Nativo | **No** | **Coherente**: Ámbito geográfico asignable opcionalmente. |
| **Gateway** | Texto/relación | Condicional | `ipam.ipaddress` (Tag `Gateway`) | Modelado | **No** | **Modelado diferente**: NetBox modela la IP gateway como una IP ordinaria asignada a una interfaz y etiquetada, no como campo en el prefijo. |
| **DHCP habilitado** | Booleano | **Sí** | *Ninguno* (o `ipam.iprange`) | **No existe** | **N/A** | **Faltante**: NetBox modela DHCP mediante rangos (`IPRange`), no con un flag booleano. |
| **DNS asociado** | Texto/relación | **No** | `ipaddress.dns_name` | Parcial | **No** | **Modelado diferente**: El DNS se asocia a IPs individuales, no al prefijo completo. |
| **Responsable** | Grupo | **Sí** | `prefix.tenant` / `owner` | Nativo | **No** (Opcional) | **Discrepancia**: Opcional en NetBox. |
| **Criticidad** | Lista | **Sí** | *Ninguno* | **No existe** | **N/A** | **Faltante**: No existe campo nativo en IPAM. |

---

### 2.6. Tarjeta SIM (Sección 3.7.1 - Imagen 4)

NetBox core **no dispone de entidad nativa para SIMs**. Sin embargo, en el proyecto `infra-netbox-management` se diseñó e implementó un **Custom Object Type** (`sim_card`) mediante plugin.

| Atributo Pliego | Tipo Pliego | Oblig. Pliego | Atributo en `sim_card` (NetBox) | Tipo NetBox | Oblig. NetBox | Evaluación de Coherencia |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **ICCID** | No figura | N/A | `iccid` | Texto único | **Sí (Primary)** | **Discrepancia clave**: En NetBox el ICCID es el identificador primario indispensable. En la tabla no aparece. |
| **IMEI** | Texto único | Condicional | *No implementado en SIM* | N/A | N/A | **Discrepancia de modelado**: El IMEI identifica al módem/router 4G, no a la tarjeta SIM física. |
| **Número de teléfono** | Texto | Condicional | `msisdn` | Texto | **No** (Opcional) | **Coherente**: Almacena el número en formato internacional. |
| **Operador** | Referencia/texto | Condicional | `operator` | Objeto (`circuits.provider`) | **No** (Opcional) | **Coherente**: Vinculado al proveedor en `circuits.provider`. |
| **Tipo de SIM** | Lista | **No** | *No implementado* | N/A | N/A | **Faltante**: Requeriría choice (Nano-SIM, Micro-SIM, eSIM). |
| **Plan de datos** | Texto/referencia | **No** | *No implementado* | N/A | N/A | **Faltante**: No contemplado en el objeto actual. |
| **Titular de la línea** | Usuario/Org. | Condicional | *No implementado* | N/A | N/A | **Faltante**: Podría mapearse a `tenancy.tenant`. |
| **Conectividad** | Lista | **Sí** | `status` | Select (`sim_status_choices`) | **Sí** | **Coherente**: Gestiona estado (Activa, Almacén, Suspendida, Baja). |
| *APN, PIN, PUK* | No figura | N/A | `apn`, `pin`, `puk` | Texto | **No** (Opcionales) | **Implementados en NetBox**: Campos técnicos de red presentes en NetBox que no figuran en el pliego. |

---

## 3. Matriz de Discrepancias Estructurales y Causas Raíz

```mermaid
flowchart TD
    subgraph SOT["NetBox: Source of Truth (DCIM/IPAM)"]
        direction TB
        A["Hardware Físico (DeviceType, Manufacturer)"]
        B["Topología L1/L2/L3 (Cables, Interfaces, VLANs)"]
        C["Espacio de Direccionamiento (Prefix, IPAddress)"]
        D["Estado Deseado de Red (Intended State)"]
    end

    subgraph CMDB["Pliego Analizado: ITSM / CMDB"]
        direction TB
        E["Gobernanza y Cumplimiento (Criticidad, Entorno)"]
        F["Ciclo de Vida y Garantías (Contratos, Renovación)"]
        G["Telemetría Operativa (Backup OK, Monitorizado, Tráfico)"]
        H["Gestión de Seguridad (Revisión reglas, Políticas)"]
    end

    SOT -.->|"Desacoplamiento Estructural"| CMDB
```

### 3.1. Diferencia Conceptual: Estado Deseado vs. Estado Operativo
- **NetBox** almacena cómo **debe ser** la red (configuración base, direccionamiento, conexiones físicas e interfaces).
- El pliego exige almacenar **cómo está funcionando** la red en tiempo real (`Última copia de configuración`, `Monitorizado`, `Consumo PoE`, `Puertos utilizados`). Estos datos caducan continuamente y saturan la base de datos de un Source of Truth si se actualizan por polling.

### 3.2. Normalización Relacional vs. Atributos Planos
- En el pliego, un atributo como `IP de gestión` o `Fabricante` se define como un texto o lista en el formulario del dispositivo.
- En NetBox, una IP es un objeto de primer nivel en IPAM con estado, máscara, VRF y asignación a una interfaz física o virtual. No puede existir un dispositivo con "IP obligatoria" si el flujo de creación exige que el chasis exista antes de conectar interfaces.

### 3.3. Restricciones de Ingesta Automatizada
Si se configuraran como obligatorios en NetBox los campos exigidos por la tabla:
1. Fallarían los scripts actuales de ingesta de firewalls FortiGate (`src/netbox_ingest/runners/`).
2. Fallaría la conciliación de Access Points UniFi (`inputs/unifi_access_points.json`), dado que los APs no reportan contratos de soporte ni fechas de última revisión de reglas.

---

## 4. Recomendaciones Arquitectónicas

> [!TIP]
> **Recomendación de Arquitectura Bimodal**:
> 1. **Mantener NetBox limpio como Source of Truth**: Preservar en NetBox exclusivamente los datos de infraestructura física, topología, direccionamiento IPAM y configuración de red.
> 2. **Delegar Atributos ITSM a Freshservice Assets**: Los campos contractuales, responsables, garantías, criticidad y ciclo de vida deben residir en Freshservice CMDB.
> 3. **Consumir Telemetría desde Sistemas Especializados**:
>    - Estado de monitorización -> **PRTG**.
>    - Copias de seguridad de configuración -> **Oxidized / Unimus**.
>    - Políticas y logs de seguridad -> **FortiManager / FortiAnalyzer**.
> 4. **Implementación Gradual vía Custom Fields**: Si el negocio exige estrictamente ver estos datos en NetBox, deben crearse como Custom Fields **no obligatorios** (`required: false`) con sincronización unidireccional vía API.
