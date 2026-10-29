"""Text LLM: Claude through the Anthropic Messages API (moved from OpenAI chat
completions on 2026-10-29; audio transcription stays on OpenAI).

The class keeps its historical name GPT and its get_response(prompt) -> str
contract, so callers (translator, filters, blog writer) are unchanged. Every
prompt in this app asks for a JSON object: the system prompt demands JSON-only
output and the reply is normalised to a bare JSON string (code fences and any
stray prose stripped) before it is returned; callers still json.loads() it.

Models, each overridable by environment variable without a code change:
  ANTHROPIC_TEXT_MODEL   default claude-sonnet-5-5  translation, blog articles
  ANTHROPIC_CHEAP_MODEL  default claude-haiku-5-5   filter classification
  ANTHROPIC_EFFORT       default low                 thinking effort
  ANTHROPIC_MAX_TOKENS   default 8000                caps thinking plus reply
"""
import json
import logging
import os
import re

from anthropic import APIStatusError, NotFoundError

from backend.outbound.alerts import send_model_alert
from backend.outbound.llm.llm_client import make_anthropic_client
from backend.outbound.llm.llm_interface import LLMInterface

log = logging.getLogger(__name__)

TEXT_MODEL = os.environ.get("ANTHROPIC_TEXT_MODEL") or "claude-sonnet-5-5"
CHEAP_MODEL = os.environ.get("ANTHROPIC_CHEAP_MODEL") or "claude-haiku-5-5"
EFFORT = os.environ.get("ANTHROPIC_EFFORT") or "low"
MAX_TOKENS = int(os.environ.get("ANTHROPIC_MAX_TOKENS") or 8000)

JSON_SYSTEM = (
    "Reply with a single JSON object and nothing else: no prose before or after "
    "it, no markdown code fences, no comments. Include every key the user asks for."
)

_FENCE_RE = re.compile(r"^\s*```[a-zA-Z]*\s*|\s*```\s*$")


def extract_json(text: str) -> str:
    """The JSON object in a model reply, as a bare string.

    Strips code fences, then falls back to the outermost {...} span. Returns
    the reply untouched when nothing parses, so the caller's own json.loads()
    fails the same way it always did.
    """
    candidate = _FENCE_RE.sub("", text or "").strip()
    start, end = candidate.find("{"), candidate.rfind("}")
    spans = [candidate]
    if start != -1 and end > start:
        spans.append(candidate[start:end + 1])
    for span in spans:
        try:
            json.loads(span)
            return span
        except ValueError:
            continue
    return text


def _model_unavailable(exc: APIStatusError) -> bool:
    msg = str(exc).lower()
    return isinstance(exc, NotFoundError) or (
        exc.status_code == 400 and "model" in msg and ("not found" in msg or "does not exist" in msg)
    )


class GPT(LLMInterface):
    def __init__(self, model_name: str | None = None, effort: str | None = None):
        # Cloudflare AI Gateway (CF_AIG_BASE, CF_AIG_TOKEN) or direct ANTHROPIC_API_KEY,
        # see llm_client.py. required=False keeps the app booting without any key
        # (self-hosted instances without AI features); API calls then fail
        # gracefully in get_response instead of crashing at startup.
        self.client = make_anthropic_client(required=False)
        self.model_name = model_name or TEXT_MODEL
        if not self.model_name.startswith("claude-"):
            log.warning("model %r is not an Anthropic model, using %s", self.model_name, TEXT_MODEL)
            self.model_name = TEXT_MODEL
        self.effort = effort or EFFORT

    def get_response(self, prompt: str) -> str:
        try:
            response = self.client.messages.create(
                model=self.model_name,
                max_tokens=MAX_TOKENS,
                system=JSON_SYSTEM,
                messages=[{"role": "user", "content": prompt}],
                output_config={"effort": self.effort},
                timeout=300,
            )
        except APIStatusError as e:
            if _model_unavailable(e):
                send_model_alert(self.model_name, str(e))
            raise
        if getattr(response, "stop_reason", None) == "refusal":
            raise RuntimeError(f"{self.model_name} declined the request (stop_reason=refusal)")
        # Never index content[0]: with thinking on, the first block may be a thinking block.
        text = "\n".join(block.text for block in response.content if block.type == "text")
        return extract_json(text)
