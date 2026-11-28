"""Aplicación FastAPI del sidecar netbox-freshservice-bridge."""

import json
import logging
import os
from typing import Any, Callable, Dict, Optional
from fastapi import FastAPI, Header, HTTPException, Request

from freshservice_bridge.handlers import handle_netbox_event
from freshservice_bridge.security import verify_netbox_signature
from freshservice_sync.client import FreshserviceClient
from netbox_core.client import NetBoxClient

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("freshservice_bridge")


def _default_nb_client() -> NetBoxClient:
    return NetBoxClient(
        base_url=os.getenv("NETBOX_URL", "http://127.0.0.1:8080"),
        token=os.getenv("NETBOX_SERVICE_TOKEN") or os.getenv("NETBOX_TOKEN", ""),
    )


def _default_fs_client() -> FreshserviceClient:
    return FreshserviceClient()


def create_app(
    nb_client_factory: Callable[[], Any] = _default_nb_client,
    fs_client_factory: Callable[[], Any] = _default_fs_client,
    webhook_secret: Optional[str] = None,
    service_username: Optional[str] = None,
) -> FastAPI:
    """Crea la instancia FastAPI con inyección de dependencias para tests."""
    application = FastAPI(title="netbox-freshservice-bridge", version="1.0.0")

    @application.get("/health")
    def health() -> Dict[str, str]:
        return {"status": "ok"}

    @application.post("/webhooks/netbox")
    async def netbox_webhook(
        request: Request,
        x_hook_signature: Optional[str] = Header(default=None, alias="X-Hook-Signature"),
    ) -> Dict[str, Any]:
        raw_body = await request.body()
        secret = (
            webhook_secret
            if webhook_secret is not None
            else os.getenv("WEBHOOK_SECRET", "")
        )
        if not verify_netbox_signature(raw_body, x_hook_signature, secret):
            raise HTTPException(status_code=401, detail="Invalid X-Hook-Signature")

        try:
            payload = json.loads(raw_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise HTTPException(status_code=400, detail="Invalid JSON payload") from exc

        svc_user = (
            service_username
            if service_username is not None
            else os.getenv("NETBOX_SERVICE_USERNAME", "svc-freshservice-sync")
        )
        result = handle_netbox_event(
            payload=payload,
            nb_client=nb_client_factory(),
            fs_client=fs_client_factory(),
            service_username=svc_user,
        )
        logger.info(
            "webhook event=%s object_type=%s username=%s result=%s",
            payload.get("event"),
            payload.get("object_type") or payload.get("model"),
            payload.get("username"),
            result,
        )
        return result

    return application


app = create_app()
