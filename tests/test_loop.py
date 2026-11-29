"""Spec for YOUR run_agent. FakeChat plays the model, so no API key or network is needed."""

from pathlib import Path

from fixes_finder.agent.loop import FINAL_NUDGE, run_agent
from fixes_finder.agent.tools import ToolBox
from fixes_finder.llm.fake import FakeChat, reply, tool_call


class RecordingToolBox(ToolBox):
    """A ToolBox that doesn't touch git: it just remembers what was asked."""

    def __init__(self) -> None:
        super().__init__(Path("."), "0" * 40)
        self.asked: list[str] = []

    def call(self, name: str, args: dict[str, object]) -> str:
        self.asked.append(name)
        return f"output of {name}"


def test_answer_right_away() -> None:
    chat = FakeChat([reply("final answer")])
    result = run_agent(chat, RecordingToolBox(), "task", max_steps=5)
    assert result.text == "final answer"
    assert chat.sent[0] == ("task", None)  # the task is the first thing sent


def test_tools_are_run_and_their_output_sent_back() -> None:
    chat = FakeChat([tool_call("git_log"), tool_call("git_show", sha="abc1234"), reply("done")])
    tools = RecordingToolBox()
    result = run_agent(chat, tools, "task", max_steps=5)
    assert result.text == "done"
    assert tools.asked == ["git_log", "git_show"]  # in the order the model asked
    _, results = chat.sent[1]
    assert results is not None and results[0][1] == "output of git_log"


def test_step_limit_then_ask_for_the_answer() -> None:
    chat = FakeChat([tool_call("git_log")] * 4 + [reply("forced answer")])
    tools = RecordingToolBox()
    result = run_agent(chat, tools, "task", max_steps=3)
    assert len(tools.asked) == 3  # never more tool runs than max_steps
    nudge, skipped = chat.sent[-1]
    assert nudge == FINAL_NUDGE  # then: "answer now"...
    assert skipped is not None and skipped[0][1].startswith("Not run")  # ...and "not run" replies
    assert result.text == "forced answer"


def test_answer_on_the_last_allowed_step_needs_no_nudge() -> None:
    chat = FakeChat([tool_call("git_log")] * 3 + [reply("just in time")])
    result = run_agent(chat, RecordingToolBox(), "task", max_steps=3)
    assert result.text == "just in time"
    assert all(text != FINAL_NUDGE for text, _ in chat.sent)
