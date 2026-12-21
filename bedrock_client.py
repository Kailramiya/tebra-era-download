"""Licensed Bedrock proxy using the Medicare bot's HTTP/Converse contract."""

import base64
from typing import Any


BOT_NAME = "tebra-era-download"
DEFAULT_PROXY_URL = "https://botsmanager.quickintell.com"


def _encode_bytes(value: Any) -> Any:
    if isinstance(value, (bytes, bytearray)):
        return {"__b64__": base64.b64encode(value).decode("ascii")}
    if isinstance(value, dict):
        return {key: _encode_bytes(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_encode_bytes(item) for item in value]
    return value


def _as_bool(value: Any) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "y", "on"}
    return bool(value)


def _response_body(response) -> dict:
    import json

    try:
        body = response.json()
        if isinstance(body, dict) and "statusCode" in body and "body" in body:
            body = json.loads(body["body"]) if isinstance(body["body"], str) else body["body"]
    except (ValueError, TypeError) as exc:
        raise RuntimeError("Bedrock proxy returned invalid JSON.") from exc
    if not isinstance(body, dict):
        raise RuntimeError("Bedrock proxy returned an unexpected response.")
    return body


def _error(body: dict) -> str:
    return str(body.get("message") or body.get("reason") or body.get("error") or "Request denied")


class BedrockClient:
    """Validate a bot license and send screenshots through the existing proxy."""

    def __init__(self, email: str, license_key: str, endpoint: str = DEFAULT_PROXY_URL):
        self.email = email.strip().lower()
        self.license_key = license_key.strip()
        self.endpoint = endpoint.strip() or DEFAULT_PROXY_URL
        if not self.email or not self.license_key:
            raise ValueError("Set TEBRA_LICENSE_EMAIL and TEBRA_LICENSE_KEY in .env.")
        self.activated = False

    def activate(self) -> None:
        import requests

        self.activated = False
        response = requests.post(
            self.endpoint,
            json={"email": self.email, "license_key": self.license_key, "bot_name": BOT_NAME},
            headers={"Content-Type": "application/json"},
            timeout=15,
        )
        body = _response_body(response)
        allowed = body.get("allowed", body.get("authorized", body.get("licensed", body.get("valid", False))))
        if response.status_code >= 400 or not _as_bool(allowed) or not _as_bool(body.get("active")) or _as_bool(body.get("blacklisted")):
            raise RuntimeError(f"License activation failed: {_error(body)}")
        self.activated = True

    def converse(
        self,
        model_id: str,
        system: list[dict],
        messages: list[dict],
        inference_config: dict | None = None,
    ) -> dict:
        import requests

        if not self.activated:
            raise RuntimeError("Activate the license before calling Bedrock.")
        payload = _encode_bytes({
            "modelId": model_id,
            "system": system,
            "messages": messages,
            "inferenceConfig": inference_config or {},
        })
        headers = {
            "Content-Type": "application/json",
            "X-License-Key": self.license_key,
            "X-License-Email": self.email,
            "X-Bot-Name": BOT_NAME,
        }
        response = requests.post(self.endpoint, json=payload, headers=headers, timeout=60)
        if response.status_code == 401:
            # Same single license refresh/retry used by Medicare.
            self.activate()
            response = requests.post(self.endpoint, json=payload, headers=headers, timeout=60)
        body = _response_body(response)
        if response.status_code >= 400:
            raise RuntimeError(f"Bedrock proxy failed ({response.status_code}): {_error(body)}")
        return body
