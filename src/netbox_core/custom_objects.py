"""Gestor para la definición y aprovisionamiento de Custom Objects en NetBox."""

from typing import Any, Dict, List, Optional
from netbox_core.client import NetBoxClient


class CustomObjectsManager:
    """Administrador de Custom Object Types y Custom Object Type Fields en NetBox."""

    def __init__(self, client: Optional[NetBoxClient] = None):
        self.client = client or NetBoxClient()

    def get_or_create_choice_set(
        self,
        name: str,
        extra_choices: List[List[str]],
        description: str = "",
        order_alphabetically: bool = False,
    ) -> Dict[str, Any]:
        """Obtiene o crea un CustomFieldChoiceSet en NetBox."""
        existing = self.client.get("extras/custom-field-choice-sets", params={"name": name})
        results = existing.get("results", [])
        if results:
            return results[0]

        payload = {
            "name": name,
            "description": description,
            "extra_choices": extra_choices,
            "order_alphabetically": order_alphabetically,
        }
        return self.client.post("extras/custom-field-choice-sets", payload)

    def get_or_create_provider(self, name: str, slug: str) -> Dict[str, Any]:
        """Obtiene o crea un Provider en circuits.provider."""
        existing = self.client.get("circuits/providers", params={"slug": slug})
        results = existing.get("results", [])
        if results:
            return results[0]

        return self.client.post("circuits/providers", {"name": name, "slug": slug})

    def get_or_create_custom_object_type(
        self,
        name: str,
        verbose_name: str,
        verbose_name_plural: str,
        slug: str,
        description: str = "",
        display_expression: str = "",
    ) -> Dict[str, Any]:
        """Obtiene o crea un CustomObjectType."""
        existing = self.client.get("plugins/custom-objects/custom-object-types", params={"name": name})
        results = existing.get("results", [])
        if results:
            return results[0]

        payload = {
            "name": name,
            "verbose_name": verbose_name,
            "verbose_name_plural": verbose_name_plural,
            "slug": slug,
            "description": description,
            "display_expression": display_expression,
        }
        return self.client.post("plugins/custom-objects/custom-object-types", payload)

    def get_or_create_field(
        self,
        custom_object_type_id: int,
        name: str,
        label: str,
        field_type: str,
        required: bool = False,
        unique: bool = False,
        primary: bool = False,
        description: str = "",
        choice_set_id: Optional[int] = None,
        app_label: Optional[str] = None,
        model: Optional[str] = None,
        on_delete_behavior: Optional[str] = None,
        related_name: Optional[str] = None,
        related_object_filter: Optional[Dict[str, Any]] = None,
        default: Optional[Any] = None,
    ) -> Dict[str, Any]:
        """Obtiene o crea un CustomObjectTypeField dentro de un CustomObjectType."""
        existing = self.client.get(
            "plugins/custom-objects/custom-object-type-fields",
            params={"custom_object_type_id": custom_object_type_id, "name": name},
        )
        results = existing.get("results", [])
        if results:
            return results[0]

        payload: Dict[str, Any] = {
            "custom_object_type": custom_object_type_id,
            "name": name,
            "label": label,
            "type": field_type,
            "required": required,
            "unique": unique,
            "primary": primary,
            "description": description,
        }

        if choice_set_id is not None:
            payload["choice_set"] = choice_set_id
        if app_label:
            payload["app_label"] = app_label
        if model:
            payload["model"] = model
        if on_delete_behavior:
            payload["on_delete_behavior"] = on_delete_behavior
        if related_name:
            payload["related_name"] = related_name
        if related_object_filter is not None:
            payload["related_object_filter"] = related_object_filter
        if default is not None:
            payload["default"] = default

        return self.client.post("plugins/custom-objects/custom-object-type-fields", payload)
