"""Bedrock calls answered by the local Ollama models."""

import math

import pytest
import requests
from conftest import CHAT_MODEL, EMBED_MODEL, OLLAMA, require_model

pytestmark = pytest.mark.model

# Any Bedrock model ID works locally: Floci sends them all to the configured Ollama model.
MODEL_ID = "us.anthropic.claude-local-test"
SEARCH_TOOL = {
    "toolSpec": {
        "name": "search_documents",
        "description": "Search the company's documents. Use this for any question about company policy.",
        "inputSchema": {
            "json": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}
        },
    }
}


@pytest.fixture(scope="module")
def converse(aws):
    require_model(CHAT_MODEL)
    client = aws("bedrock-runtime")
    return lambda messages, **kwargs: client.converse(
        modelId=MODEL_ID,
        messages=messages,
        inferenceConfig={"maxTokens": 2048, "temperature": 0},
        **kwargs,
    )


def embed(texts: list[str]) -> list[list[float]]:
    body = {"model": EMBED_MODEL, "input": texts}
    response = requests.post(f"{OLLAMA}/api/embed", json=body, timeout=120)
    response.raise_for_status()
    return response.json()["embeddings"]


def cosine(a: list[float], b: list[float]) -> float:
    return math.sumprod(a, b) / (math.hypot(*a) * math.hypot(*b))


def test_embeddings_match_the_database_column_and_rank_by_meaning():
    require_model(EMBED_MODEL)
    question, related, unrelated = embed(
        [
            "How many vacation days do I get?",
            "Employees have 25 days of annual leave.",
            "The server uses port 8080.",
        ]
    )
    assert len(question) == 1024
    assert cosine(question, related) > cosine(question, unrelated)


def test_model_calls_a_tool_and_uses_its_result(converse):
    tools = {"tools": [SEARCH_TOOL]}
    messages = [
        {"role": "user", "content": [{"text": "How many days of annual leave does our policy give?"}]}
    ]

    first = converse(messages, toolConfig=tools)
    assert first["stopReason"] == "tool_use"
    call = next(block["toolUse"] for block in first["output"]["message"]["content"] if "toolUse" in block)
    assert call["name"] == "search_documents"
    assert call["input"]["query"]

    result = {
        "toolUseId": call["toolUseId"],
        "content": [{"text": "Leave policy: employees get 27 days a year."}],
    }
    messages += [first["output"]["message"], {"role": "user", "content": [{"toolResult": result}]}]
    second = converse(messages, toolConfig=tools)
    answer = " ".join(block.get("text", "") for block in second["output"]["message"]["content"])
    assert second["stopReason"] == "end_turn"
    assert "27" in answer
