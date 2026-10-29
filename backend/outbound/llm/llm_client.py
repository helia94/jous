"""The one place that builds the LLM clients.

Two providers, one gateway. Text (question translation, filters, blog
articles, see gpt.py) runs on Anthropic; audio transcription (whisper-1, see
audio_transcription.py) stays on OpenAI. Production goes through Cloudflare AI
Gateway, which holds both real provider keys:
  CF_AIG_BASE   https://gateway.ai.cloudflare.com/v1/<account-id>/<gateway-id>
  CF_AIG_TOKEN  a Cloudflare API token with the AI Gateway Run permission
The SDKs send CF_AIG_TOKEN as the bearer token and the gateway swaps in the
stored provider key. Model names are unchanged.

Local fallback: if neither CF_AIG_* variable is set, OPENAI_API_KEY and
ANTHROPIC_API_KEY are used for direct calls.
"""
import logging
import os

from anthropic import Anthropic, Omit
from openai import OpenAI

log = logging.getLogger(__name__)

MISSING_MESSAGE = (
    "LLM credentials missing: set CF_AIG_BASE and CF_AIG_TOKEN (Cloudflare AI Gateway), "
    "or OPENAI_API_KEY (audio) and ANTHROPIC_API_KEY (text) for a direct local run"
)


def _env(name: str) -> str:
    return os.environ.get(name, "").strip()


def _gateway() -> tuple[str, str] | None:
    """(base, token) when the gateway is configured, None when it is not.

    Raises if only one of the two gateway variables is set, since that is a
    configuration mistake rather than a deliberate direct run.
    """
    base = _env("CF_AIG_BASE").rstrip("/")
    token = _env("CF_AIG_TOKEN")
    if base or token:
        if not (base and token):
            raise RuntimeError("Set both CF_AIG_BASE and CF_AIG_TOKEN; only one of them is set")
        return base, token
    return None


def openai_client_kwargs() -> dict | None:
    """Keyword arguments for OpenAI(...), or None when nothing is configured."""
    gw = _gateway()
    if gw is not None:
        base, token = gw
        return {"api_key": token, "base_url": f"{base}/openai"}
    key = _env("OPENAI_API_KEY")
    if key:
        return {"api_key": key}
    return None


def anthropic_client_kwargs() -> dict | None:
    """Keyword arguments for Anthropic(...), or None when nothing is configured.

    Through the gateway the Cloudflare token goes in the Authorization header
    and the gateway swaps in the stored Anthropic key. api_key=None plus the
    omitted X-Api-Key header keep the SDK from sending a provider key even if
    ANTHROPIC_API_KEY is still in the environment; the SDK sets
    anthropic-version itself.
    """
    gw = _gateway()
    if gw is not None:
        base, token = gw
        return {
            "api_key": None,
            "base_url": f"{base}/anthropic",
            "default_headers": {"Authorization": f"Bearer {token}", "X-Api-Key": Omit()},
        }
    key = _env("ANTHROPIC_API_KEY")
    if key:
        return {"api_key": key}
    return None


def make_openai_client(required: bool = True) -> OpenAI:
    """Build the OpenAI client (audio only). With required=False the app still
    boots when nothing is configured (self-hosted instances without AI
    features); the placeholder key then makes every API call fail at call time
    instead of at import time."""
    kwargs = openai_client_kwargs()
    if kwargs is not None:
        return OpenAI(**kwargs)
    if required:
        raise RuntimeError(MISSING_MESSAGE)
    log.warning("%s; audio transcription will fail until configured", MISSING_MESSAGE)
    return OpenAI(api_key="not-configured")


def make_anthropic_client(required: bool = True) -> Anthropic:
    """Build the Anthropic client (all text calls). Same required=False
    behaviour as make_openai_client."""
    kwargs = anthropic_client_kwargs()
    if kwargs is not None:
        return Anthropic(**kwargs)
    if required:
        raise RuntimeError(MISSING_MESSAGE)
    log.warning("%s; LLM text features will fail until configured", MISSING_MESSAGE)
    return Anthropic(api_key="not-configured")
