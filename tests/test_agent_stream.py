import json
from types import SimpleNamespace

import httpx
from openai import OpenAI

from enterprise_rag.agent import TOOL_SCHEMAS
from enterprise_rag.agent_model import DeepSeekAgentModel


def test_model_stream():
    def respond(request):
        assert json.loads(request.content)["stream"]
        lines = []
        for i, delta in enumerate(
            [{"role": "assistant", "content": "原"}, {"content": "文"}, {}]
        ):
            frame = {
                "id": "test",
                "model": "fake",
                "created": 1,
                "object": "chat.completion.chunk",
                "choices": [
                    {
                        "index": 0,
                        "delta": delta,
                        "finish_reason": "stop" if i == 2 else None,
                    }
                ],
            }
            lines.append("data: " + json.dumps(frame) + "\n\n")
        return httpx.Response(
            200,
            headers={"Content-Type": "text/event-stream"},
            text="".join(lines) + "data: [DONE]\n\n",
        )

    with OpenAI(
        api_key="test", http_client=httpx.Client(transport=httpx.MockTransport(respond))
    ) as client:
        agent = DeepSeekAgentModel(SimpleNamespace(client=client, model="fake"))
        chunks = []
        result = agent.stream(
            [{"role": "user", "content": "test"}], TOOL_SCHEMAS, chunks.append
        )
        assert chunks == ["原", "文"]
        assert result.content == "原文"
