"""Mock mode: replay recorded answers. See ADR 0004."""

import json
from pathlib import Path
from typing import Literal

from draftline.core.llm.errors import RecordingNotFoundError
from draftline.core.llm.request import Backend, LlmReply, LlmRequest
from draftline.core.models import StrictModel


class Recording(StrictModel):
    """A saved answer. ``synthetic`` means a person wrote it, not a model."""

    origin: Literal["live", "synthetic"]
    model: str
    reply: LlmReply


def recording_path(folder: Path, request: LlmRequest) -> Path:
    """Return where the recording of a request is stored."""
    return folder / f"{request.key[:32]}.json"


def save_recording(folder: Path, request: LlmRequest, recording: Recording) -> None:
    """Write a recording, replacing an older one for the same request."""
    folder.mkdir(parents=True, exist_ok=True)
    text = json.dumps(recording.model_dump(mode="json"), indent=2, ensure_ascii=False)
    recording_path(folder, request).write_text(text + "\n", encoding="utf-8", newline="\n")


class ReplayBackend:
    """Answers from recordings. Never falls back to a live call."""

    costs_money = False

    def __init__(self, folder: Path) -> None:
        self._folder = folder

    def max_input_tokens(self, request: LlmRequest) -> int:
        """Replays are free, so there is nothing to estimate."""
        return 0

    def send(self, request: LlmRequest) -> LlmReply:
        """Return the recorded answer."""
        path = recording_path(self._folder, request)
        if not path.exists():
            raise RecordingNotFoundError(
                f"no recording {path.name} in {self._folder}. The prompt, input, output model or "
                "settings changed. Record it with: draftline eval <workflow> --mode live --record"
            )
        return Recording.model_validate_json(path.read_text(encoding="utf-8")).reply


class CopyingReplayBackend(ReplayBackend):
    """Looks in a second folder too, and copies what it finds there."""

    def __init__(self, folder: Path, other: Path) -> None:
        super().__init__(folder)
        self._target = folder
        self._other = other
        self.copied: list[Path] = []

    def send(self, request: LlmRequest) -> LlmReply:
        """Return the recorded answer."""
        path = recording_path(self._target, request)
        found = recording_path(self._other, request)
        if found.exists() and not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(found.read_bytes())
            self.copied.append(path)
        return super().send(request)


class RecordingBackend:
    """Passes requests on and saves every answer."""

    def __init__(self, inner: Backend, folder: Path) -> None:
        self._inner = inner
        self._folder = folder

    @property
    def costs_money(self) -> bool:
        """Same as the backend that answers."""
        return self._inner.costs_money

    def max_input_tokens(self, request: LlmRequest) -> int:
        """Same as the backend that answers."""
        return self._inner.max_input_tokens(request)

    def send(self, request: LlmRequest) -> LlmReply:
        """Get an answer and save it."""
        reply = self._inner.send(request)
        save_recording(
            self._folder, request, Recording(origin="live", model=request.model, reply=reply)
        )
        return reply
