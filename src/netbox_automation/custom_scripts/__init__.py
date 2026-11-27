"""Scripts personalizados nativos de NetBox (extras.scripts.Script).

Contiene los asistentes de interfaz gráfica para optimización operativa:
- DeviceWizard: Alta atómica de dispositivo, interfaces e IP (dcim_01_device_wizard).
- DeviceLifecycle: Reubicación, baja operativa y purga segura (dcim_02_device_lifecycle).
- IPAMQuickAllocate: Reserva rápida de próxima IP por prefijo (ipam_01_quick_allocate).
"""

from netbox_automation.custom_scripts.dcim_01_device_wizard import DeviceWizard
from netbox_automation.custom_scripts.dcim_02_device_lifecycle import DeviceLifecycle
from netbox_automation.custom_scripts.ipam_01_quick_allocate import IPAMQuickAllocate
from netbox_automation.custom_scripts.ipam_02_site_network_wizard import SiteNetworkWizard
from netbox_automation.custom_scripts.vpn_01_b2b_provisioner import B2BVPNProvisioner

__all__ = [
    "DeviceWizard",
    "DeviceLifecycle",
    "IPAMQuickAllocate",
    "SiteNetworkWizard",
    "B2BVPNProvisioner",
]
