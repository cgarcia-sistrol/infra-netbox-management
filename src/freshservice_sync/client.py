"""Cliente HTTP ligero para la API REST v2 de Freshservice."""

import os
import time
from typing import Any, Dict, List, Optional
import requests


def _load_kv_file(path: str) -> None:
    """Carga pares KEY=VALUE en os.environ sin sobrescribir variables ya definidas."""
    if not os.path.exists(path):
        return
    try:
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or line.startswith("["):
                    continue
                if "=" in line:
                    k, v = line.split("=", 1)
                    key = k.strip()
                    if key and key not in os.environ:
                        os.environ[key] = v.strip().strip('"').strip("'")
    except OSError:
        pass


class FreshserviceClient:
    """Cliente REST v2 para Freshservice con Basic Auth y manejo de rate limit."""

    def __init__(
        self,
        domain_or_url: Optional[str] = None,
        api_key: Optional[str] = None,
        timeout: int = 30,
        max_retries: int = 3,
    ) -> None:
        _load_kv_file(os.path.join(os.getcwd(), ".env"))
        _load_kv_file(os.path.expanduser("~/.local/freshservice/config"))

        raw_url = (
            domain_or_url
            or os.getenv("FRESHSERVICE_URL")
            or os.getenv("FRESHSERVICE_DOMAIN", "")
        ).strip()
        if raw_url and not raw_url.startswith(("http://", "https://")):
            raw_url = f"https://{raw_url}"
        self.base_url = raw_url.rstrip("/")
        self.api_key = (api_key or os.getenv("FRESHSERVICE_API_KEY", "")).strip()
        self.timeout = timeout
        self.max_retries = max_retries

        if not self.base_url or not self.api_key:
            raise ValueError(
                "Faltan credenciales de Freshservice (FRESHSERVICE_URL/FRESHSERVICE_DOMAIN y FRESHSERVICE_API_KEY)."
            )

        self._session = requests.Session()
        self._session.auth = (self.api_key, "X")
        self._session.headers.update(
            {
                "Accept": "application/json",
                "Content-Type": "application/json",
            }
        )

    def _request(
        self,
        method: str,
        endpoint: str,
        params: Optional[Dict[str, Any]] = None,
        json_data: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        url = f"{self.base_url}/api/v2/{endpoint.lstrip('/')}"

        for attempt in range(self.max_retries + 1):
            resp = self._session.request(
                method=method,
                url=url,
                params=params,
                json=json_data,
                timeout=self.timeout,
            )
            if resp.status_code == 429 and attempt < self.max_retries:
                retry_after = int(resp.headers.get("Retry-After", 2 ** (attempt + 1)))
                time.sleep(retry_after)
                continue

            if not resp.ok:
                raise RuntimeError(
                    f"HTTP {resp.status_code} en {method} {url}: {resp.text}"
                )

            if not resp.content:
                return {}
            return resp.json()

        raise RuntimeError(f"Se agotaron los reintentos en {method} {url}")

    def get_locations(self, per_page: int = 100) -> List[Dict[str, Any]]:
        """Obtiene todas las ubicaciones de Freshservice paginando."""
        locations: List[Dict[str, Any]] = []
        page = 1
        while True:
            data = self._request(
                "GET",
                "locations",
                params={"per_page": per_page, "page": page},
            )
            batch = data.get("locations", [])
            if not batch:
                break
            locations.extend(batch)
            if len(batch) < per_page:
                break
            page += 1
        return locations

    def create_location(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Crea una ubicación en Freshservice y devuelve el objeto creado."""
        data = self._request("POST", "locations", json_data=payload)
        return data.get("location", data)

    def update_location(
        self, location_id: int, payload: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Actualiza una ubicación existente en Freshservice."""
        data = self._request("PUT", f"locations/{location_id}", json_data=payload)
        return data.get("location", data)

    def get_products(self, per_page: int = 100) -> List[Dict[str, Any]]:
        """Obtiene todos los productos de Freshservice paginando."""
        products: List[Dict[str, Any]] = []
        page = 1
        while True:
            data = self._request(
                "GET",
                "products",
                params={"per_page": per_page, "page": page},
            )
            batch = data.get("products", [])
            if not batch:
                break
            products.extend(batch)
            if len(batch) < per_page:
                break
            page += 1
        return products

    def create_product(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Crea un producto en Freshservice y devuelve el objeto creado."""
        data = self._request("POST", "products", json_data=payload)
        return data.get("product", data)

    def get_assets_by_type(
        self, asset_type_id: int, include_type_fields: bool = True
    ) -> List[Dict[str, Any]]:
        """Obtiene los assets de un asset_type_id paginando (sin per_page por restricción de /assets?query)."""
        assets: List[Dict[str, Any]] = []
        page = 1
        while True:
            params: Dict[str, Any] = {
                "query": f'"asset_type_id:{asset_type_id}"',
                "page": page,
            }
            if include_type_fields:
                params["include"] = "type_fields"
            data = self._request("GET", "assets", params=params)
            batch = data.get("assets", [])
            if not batch:
                break
            assets.extend(batch)
            if len(batch) < 30:
                break
            page += 1
        return assets

    def create_asset(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Crea un asset en Freshservice y devuelve el objeto creado."""
        data = self._request("POST", "assets", json_data=payload)
        return data.get("asset", data)

    def update_asset(self, display_id: int, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Actualiza un asset existente en Freshservice usando su display_id."""
        data = self._request("PUT", f"assets/{display_id}", json_data=payload)
        return data.get("asset", data)
