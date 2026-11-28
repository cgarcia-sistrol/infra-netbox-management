"""Validación criptográfica de firmas HMAC-SHA512 de Webhooks de NetBox."""

import hashlib
import hmac
from typing import Optional


def compute_signature(raw_body: bytes, secret: str) -> str:
    """Calcula la firma HMAC-SHA512 hexadecimal esperada por NetBox."""
    return hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha512).hexdigest()


def verify_netbox_signature(
    raw_body: bytes,
    signature_header: Optional[str],
    secret: str,
) -> bool:
    """Valida X-Hook-Signature en tiempo constante."""
    if not secret or not signature_header:
        return False
    expected = compute_signature(raw_body, secret)
    return hmac.compare_digest(expected, signature_header.strip().lower())
