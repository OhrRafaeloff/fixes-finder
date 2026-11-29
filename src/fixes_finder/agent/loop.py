"""The agent loop: the heart of every "LLM agent". Your piece is `run_agent`.

The pattern (same in every agent framework):
    1. send the task to the model
    2. if it asks for tools: run them, send the outputs back, go to 2
    3. if it answers in plain text: done
A step limit stops a model that never stops calling tools.
"""

from fixes_finder.agent.prompt import FINAL_NUDGE
from fixes_finder.agent.tools import ToolBox
from fixes_finder.llm.base import Chat, LLMResponse

__all__ = ["FINAL_NUDGE", "run_agent"]


def run_agent(chat: Chat, toolbox: ToolBox, task: str, max_steps: int) -> LLMResponse:
    """Run the loop and return the model's LAST response (the one with the answer text).

    Tools you have:
        response = chat.send(user_text=task)           # start the conversation
        response.tool_calls                            # list of ToolCall; empty = model is done
        call.name, call.args                           # which tool, with what arguments
        toolbox.call(call.name, call.args)             # runs the tool, returns its output text
        response = chat.send(tool_results=results)     # results = [(call, output), ...]
        response = chat.send(user_text=FINAL_NUDGE)    # if steps run out: ask for the answer now
    """
    response = chat.send(user_text=task)

    for _step in range(max_steps):  # "_" = we only count, we never use the number
        if not response.tool_calls:
            return response

        result = []
        for call in response.tool_calls:
            output = toolbox.call(call.name, call.args)
            result.append((call, output))
        response = chat.send(tool_results=result)

    if not response.tool_calls:  # it answered right after the last allowed step
        return response
    # Still asking for tools: Gemini requires an answer to every tool call, so we
    # reply "not run" to each one, together with the "answer now" message.
    skipped = [(call, "Not run: out of tool calls.") for call in response.tool_calls]
    return chat.send(user_text=FINAL_NUDGE, tool_results=skipped)
