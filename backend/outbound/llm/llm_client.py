"""The one place that builds the OpenAI client.

Production goes through Cloudflare AI Gateway, which holds the real OpenAI key:
  CF_AIG_BASE   https://gateway.ai.cloudflare.com/v1/<account-id>/<gateway-id>
  CF_AIG_TOKEN  a Cloudflare API token with the AI Gateway Run permission
The SDK sends CF_AIG_TOKEN as the bearer token and the gateway swaps in the
stored provider key. Model names are unchanged.

Local fallback, until the cutover: if neither CF_AIG_* variable is set but
OPENAI_API_KEY is, the client talks to OpenAI directly as before.
"""
import logging
import os

from openai import OpenAI

log = logging.getLogger(__name__)

MISSING_MESSAGE = (
    "LLM credentials missing: set CF_AIG_BASE and CF_AIG_TOKEN (Cloudflare AI Gateway), "
    "or OPENAI_API_KEY for a direct local run"
)


def _env(name: str) -> str:
    return os.environ.get(name, "").strip()


def openai_client_kwargs() -> dict | None:
    """Keyword arguments for OpenAI(...), or None when nothing is configured.

    Raises if only one of the two gateway variables is set, since that is a
    configuration mistake rather than a deliberate direct run.
    """
    base = _env("CF_AIG_BASE").rstrip("/")
    token = _env("CF_AIG_TOKEN")
    if base or token:
        if not (base and token):
            raise RuntimeError("Set both CF_AIG_BASE and CF_AIG_TOKEN; only one of them is set")
        return {"api_key": token, "base_url": f"{base}/openai"}
    key = _env("OPENAI_API_KEY")
    if key:
        return {"api_key": key}
    return None


def make_openai_client(required: bool = True) -> OpenAI:
    """Build the client. With required=False the app still boots when nothing is
    configured (self-hosted instances without AI features); the placeholder key
    then makes every API call fail at call time instead of at import time."""
    kwargs = openai_client_kwargs()
    if kwargs is not None:
        return OpenAI(**kwargs)
    if required:
        raise RuntimeError(MISSING_MESSAGE)
    log.warning("%s; LLM features will fail until configured", MISSING_MESSAGE)
    return OpenAI(api_key="not-configured")
