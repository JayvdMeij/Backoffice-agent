"""Stand-ins shared by the tests."""

from collections.abc import Callable

from draftline.core.llm.request import LlmReply, LlmRequest


def reply(
    text: str, *, stop_reason: str = "end_turn", tokens: tuple[int, int] = (10, 5)
) -> LlmReply:
    return LlmReply(
        text=text, stop_reason=stop_reason, input_tokens=tokens[0], output_tokens=tokens[1]
    )


class FakeBackend:
    """Answers with whatever the test decides."""

    def __init__(
        self,
        answer: Callable[[LlmRequest], LlmReply],
        *,
        costs_money: bool = False,
        input_tokens: int = 10,
    ) -> None:
        self._answer = answer
        self._input_tokens = input_tokens
        self.costs_money = costs_money
        self.requests: list[LlmRequest] = []

    def max_input_tokens(self, request: LlmRequest) -> int:
        return self._input_tokens

    def send(self, request: LlmRequest) -> LlmReply:
        self.requests.append(request)
        return self._answer(request)
