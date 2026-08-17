import hashlib
import hmac
import logging
from fastapi import Request, HTTPException, status
from app.config import settings

logger = logging.getLogger(__name__)

async def verify_webhook_signature(request: Request):
    """
    FastAPI dependency to verify the X-PseudoGram-Signature HMAC header.
    Uses the raw request body bytes and constant-time comparison.
    """
    if not settings.VERIFY_SIGNATURES:
        return

    signature_header = request.headers.get("X-PseudoGram-Signature")
    if not signature_header:
        logger.warning("Webhook rejection: Missing X-PseudoGram-Signature header")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing signature header"
        )

    if not signature_header.startswith("sha256="):
        logger.warning("Webhook rejection: Invalid signature format")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid signature format"
        )

    expected_sig = signature_header.split("sha256=")[1]
    
    # Read raw body bytes
    body_bytes = await request.body()

    # Calculate expected HMAC signature
    secret = settings.PSEUDOGRAM_API_KEY.encode("utf-8")
    computed_mac = hmac.new(secret, body_bytes, hashlib.sha256).hexdigest()

    # Constant-time comparison to prevent timing attacks
    if not hmac.compare_digest(computed_mac, expected_sig):
        logger.warning(
            f"Webhook rejection: Signature verification failed. "
            f"Expected {expected_sig}, computed {computed_mac}"
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Signature verification failed"
        )
