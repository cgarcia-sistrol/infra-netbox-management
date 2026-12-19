---
title: "INFRA.NETBOX.Playbook_Asistentes_Custom_Scripts"
publish:
  confluence:
    space: "MYCFLE"
    parent: "07_Playbooks"
  freshservice:
    folder_id: 53000044362
    status: 2
---
# INFRA.NETBOX.Playbook_Asistentes_Custom_Scripts

> [!info] PLAYBOOK TÉCNICO DE OPERACIONES — ASISTENTES NATIVOS (CUSTOM SCRIPTS)
> - **Descripción:** Guía de Operación de Asistentes Nativos en NetBox (`DeviceWizard`, `IPAMQuickAllocate`, `DeviceLifecycle`).
> - **Catálogo en Producción:** [https://netbox.infra.edison.es/extras/scripts/](https://netbox.infra.edison.es/extras/scripts/)

### Control de Registro de Cambios

| Versión | Fecha | Autor / Rol | Resumen de Cambios |
| :--- | :--- | :--- | :--- |
| v1.0 | 2026-10-25 | Administrador de Infraestructura | Emisión inicial del playbook de Custom Scripts. |
| v2.0 | 2026-12-12 | Infraestructura IT (`carlos.garciapastor@edison.es`) | Regeneración completa a Markdown nativo compatible con Obsidian y frontmatter `document-creator`. |

---

## 1. Resumen y Propósito

Este playbook documenta la operativa de los asistentes unificados desarrollados como **NetBox Custom Scripts** (`extras.scripts.Script`). Su objetivo es reducir el coste operacional y eliminar errores humanos en la administración diaria de infraestructura, consolidando operaciones que requerían entre 5 y 10 pantallas en **un único formulario interactivo**.

| Módulo / Prefijo | Asistente | Clase Python | Función Operativa Principal | Tiempo Ahorrado |
| :--- | :--- | :--- | :--- | :--- |
| `dcim_01_device_wizard.py` | **1. Alta de Dispositivo** | `DeviceWizard` | Alta atómica de equipo, interfaz física y reserva/asignación de IP libre. | De 6 pantallas a 1 formulario (~85% menos tiempo). |
| `dcim_02_device_lifecycle.py` | **2. Ciclo de Vida** | `DeviceLifecycle` | Reubicación de sede, baja operativa (`decommissioning`) o purga con desconexión limpia de cables e IPs. | Cero registros huérfanos o cables colgando. |
| `ipam_01_quick_allocate.py` | **1. Reserva Rápida IPAM** | `IPAMQuickAllocate` | Localización y reserva de la próxima IP libre en una subred con opción de enlace a equipo. | De 4 pasos de búsqueda a 1 clic. |

---

## 2. Acceso y Uso en la GUI de NetBox

Los asistentes se encuentran accesibles para usuarios autenticados en el menú lateral o superior de NetBox:

- **Ruta en NetBox:** `Customization` > `Scripts` (o `Operations` > `Scripts` según versión).

> [!warning] Regla de Oro: El Checkbox "Commit changes"
> - **Desmarcado (Dry-Run):** Todos los scripts lo incluyen desmarcado por defecto. Valida datos, comprueba IPs disponibles y simula el cambio sin alterar la base de datos.
> - **Marcado (Producción):** Aplica la transacción definitiva e inserta/modifica los registros reales.

---

## 3. Detalle Operativo por Asistente

### 3.1. Dominio DCIM: Asistente 1 — `DeviceWizard` (Alta Atómica de Dispositivo)

Permite registrar un nuevo dispositivo físico o virtual asegurando la coherencia completa de relaciones.

1. **Campos del Formulario**:
   - **Sede (`site`)**: Desplegable con buscador AJAX de sedes registradas (ej. *Oficina Madrid - Esplandiú*).
   - **Rol (`device_role`)**: Desplegable de roles homologados (*Switch*, *Firewall*, *Access Point*, *Server*, etc.).
   - **Modelo (`device_type`)**: Selector del catálogo de modelos (ej. *FortiSwitch-148F*, *U6 Pro*).
   - **Nombre / Hostname (`device_name`)**: Identificador único corporativo (ej. `SW-ESPLAN-02`).
   - **Número de Serie (`serial`)** y **Asset Tag (`asset_tag`)**: Opcionales para inventario.
   - **Interfaz de Gestión (`interface_name`)**: Puerto físico principal (por defecto `eth0`).
   - **Subred IPAM (`prefix`)**: Si se selecciona, el asistente extrae automáticamente la primera IP libre disponible.
   - **IP Específica (`specific_ip`)**: Alternativa manual si no se desea cálculo automático.
   - **Estado Operativo (`status`)**: `active`, `planned` o `staged`.
2. **Ejecución y Resultados**:
   - Al ejecutar en Dry-Run, el log confirma la IP que se reservará y la interfaz asociada.
   - Al marcar *Commit changes*, genera el enlace directo al nuevo `Device` con su `Primary IPv4` ya configurada.

---

### 3.2. Dominio DCIM: Asistente 2 — `DeviceLifecycle` (Ciclo de Vida y Bajas)

Previene el *drift* de infraestructura y asegura que al dar de baja o mover un equipo no queden cables huérfanos o IPs asignadas a equipos inexistentes.

1. **Acciones Disponibles**:
   - **Reubicar en otra Sede (`relocate`)**: Actualiza la sede física del equipo. Permite retirar cables de la sede anterior y liberar direccionamiento IP obsoleto para que vuelva al pool libre de la sede de origen.
   - **Baja Operativa (`decommission`)**: Cambia el estado del dispositivo a `decommissioning` u `offline`, desconecta cables físicos y libera IPs, preservando el histórico del hardware y sus números de serie para auditoría.
   - **Baja Definitiva y Purga (`purge`)**: Elimina interfaces, conexiones y el registro del dispositivo de la base de datos de NetBox.
2. **Trazabilidad**:
   - El campo **Motivo del Cambio / Ticket ITSM (`comments`)** se adjunta al historial del dispositivo indicando fecha y justificación.

---

### 3.3. Dominio IPAM: Asistente 1 — `IPAMQuickAllocate` (Reserva Rápida de IPs)

Diseñado para resolver solicitudes de red inmediatas (ej. reservar IP fija para una impresora, cámara o servidor).

1. **Campos del Formulario**:
   - **Prefijo / Subred (`prefix`)**: Selector del rango IPAM correspondiente a la sede/VLAN.
   - **Descripción / Propósito (`purpose`)**: Motivo de la asignación (ej. *Impresora Multifunción Planta 2*).
   - **Nombre DNS (`dns_name`)**: Opcional, para preconfigurar FQDN.
   - **Estado de la IP (`status`)**: `active`, `reserved` o `dhcp`.
   - **Dispositivo Destino (`device`)**: Opcional. Si se indica, asocia inmediatamente la IP a la interfaz del equipo.
   - **Designar como Primary IP (`set_as_primary`)**: Si el equipo no tenía IP primaria, la establece como tal.
2. **Control de Errores**:
   - Si la subred está al 100% de utilización, el script aborta limpiamente (`AbortScript`) avisando que el prefijo está agotado.

---

## 4. Procedimiento de Despliegue y Sincronización en NetBox

NetBox dispone de dos mecanismos complementarios para el despliegue de Custom Scripts:

### 4.1. Sincronización Dinámica en Caliente (Recomendada / 0 Downtime)

Mediante la API nativa de NetBox (`/api/extras/scripts/upload/`), los scripts se publican o actualizan de forma instantánea sin requerir rebuild de Docker ni reinicio de contenedores en ECS:

```bash
uv run python scripts/netbox/sync_custom_scripts.py
```

- **Idempotente**: Aplica `PUT` in-place si el script ya existe o `POST` si es nuevo.
- **Inmediato**: Los cambios se reflejan en tiempo real en la GUI web.

### 4.2. Inyección Inmutable en Imagen Docker (Producción Base)

Durante la compilación de la imagen `edx-netbox-custom` en el repositorio hermano `netbox-deployment` (`../netbox-deployment/docker/`), los scripts quedan horneados en `/etc/netbox/scripts/` y `/opt/netbox/netbox/scripts/`:

```bash
cd ../netbox-deployment/docker
./build_and_push.sh
```

---

## 5. Enlaces Directos de Acceso en Producción

Los asistentes se encuentran operativos y agrupados por dominio funcional en:

- **`dcim_01_device_wizard`**: [https://netbox.infra.edison.es/extras/scripts/4/](https://netbox.infra.edison.es/extras/scripts/4/)
- **`dcim_02_device_lifecycle`**: [https://netbox.infra.edison.es/extras/scripts/5/](https://netbox.infra.edison.es/extras/scripts/5/)
- **`ipam_01_quick_allocate`**: [https://netbox.infra.edison.es/extras/scripts/6/](https://netbox.infra.edison.es/extras/scripts/6/)
- **Catálogo Completo**: [https://netbox.infra.edison.es/extras/scripts/](https://netbox.infra.edison.es/extras/scripts/)

Para la operativa diaria en GUI consultar también el [Manual Operativo del Equipo](../guias/INFRA.NETBOX.Manual_Operativo_Equipo.md).
