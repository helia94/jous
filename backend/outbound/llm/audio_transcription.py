import os

from backend.outbound.llm.llm_client import make_openai_client

DEFAULT_TRANSCRIPTION_MODEL = os.environ.get("OPENAI_TRANSCRIPTION_MODEL", "whisper-1")


class AudioTranscriptionClient:
    def __init__(self):
        # Instantiated at import time (see bottom of file), so required=False
        # keeps the app booting; the call fails instead if nothing is configured.
        self.client = make_openai_client(required=False)

    def transcribe(self, file_obj, filename, mimetype=None, language=None):
        kwargs = {
            "model": DEFAULT_TRANSCRIPTION_MODEL,
            "file": (filename, file_obj, mimetype) if mimetype else (filename, file_obj),
        }

        if language:
            kwargs["language"] = language

        response = self.client.audio.transcriptions.create(**kwargs)
        return getattr(response, "text", "")


audio_transcription_client = AudioTranscriptionClient()
