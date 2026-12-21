from pathlib import Path

import pytest

from draftline.core.llm.errors import RecordingNotFoundError
from draftline.core.llm.replay import Recording, RecordingBackend, ReplayBackend, recording_path
from draftline.core.llm.request import LlmRequest
from tests.fakes import FakeBackend, reply

REQUEST = LlmRequest(
    model="claude-opus-5-5", system="s", user="u", output_schema={}, max_tokens=1, effort="low"
)


def test_a_recorded_answer_can_be_replayed(tmp_path: Path) -> None:
    live = FakeBackend(lambda _: reply('{"note": "é"}'), costs_money=True)

    answer = RecordingBackend(live, tmp_path).send(REQUEST)

    assert ReplayBackend(tmp_path).send(REQUEST) == answer
    text = recording_path(tmp_path, REQUEST).read_text(encoding="utf-8")
    assert Recording.model_validate_json(text).origin == "live"


def test_a_changed_request_has_no_recording(tmp_path: Path) -> None:
    RecordingBackend(FakeBackend(lambda _: reply("{}")), tmp_path).send(REQUEST)

    with pytest.raises(RecordingNotFoundError, match="--record"):
        ReplayBackend(tmp_path).send(REQUEST.model_copy(update={"user": "other"}))
