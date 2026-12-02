"""The language models behind the agents (LangChain chat models).

    local   Qwen through Ollama (default; data stays on the machine)
    cloud   Amazon Bedrock, Anthropic or OpenAI (only when the platform offers it and the company owner opts in)

If the cloud model fails, the call falls back to the local model, and the answer says which one replied.
"""

from __future__ import annotations

import json
import logging
import re
import uuid
from dataclasses import dataclass

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage

from app.config import Settings

log = logging.getLogger("agents")


class ModelUnavailable(Exception):
    pass


def local_model(settings: Settings) -> BaseChatModel:
    from langchain_ollama import ChatOllama

    return ChatOllama(model=settings.ollama_model, base_url=settings.ollama_url, temperature=0.1,
                      client_kwargs={"timeout": settings.llm_timeout_seconds})


def cloud_model(settings: Settings) -> BaseChatModel:
    if settings.cloud_provider == "anthropic":
        if not settings.anthropic_api_key:
            raise ModelUnavailable("No Anthropic API key set (AGENTS_ANTHROPIC_API_KEY)")
        from langchain_anthropic import ChatAnthropic

        return ChatAnthropic(model=settings.anthropic_model, api_key=settings.anthropic_api_key, max_tokens=1500,
                             timeout=settings.llm_timeout_seconds)
    if settings.cloud_provider == "openai":
        if not settings.openai_api_key:
            raise ModelUnavailable("No OpenAI API key set (AGENTS_OPENAI_API_KEY)")
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(model=settings.openai_model, api_key=settings.openai_api_key,
                          base_url=settings.openai_base_url, timeout=settings.llm_timeout_seconds)
    from langchain_aws import ChatBedrockConverse

    return ChatBedrockConverse(model=settings.bedrock_model_id, region_name=settings.bedrock_region,
                               temperature=0.1, max_tokens=1500)


def bedrock_client(region: str):
    import boto3  # only needed when a cloud model is switched on

    return boto3.client("bedrock-runtime", region_name=region)


CLOUD_NAMES = {"bedrock": "Amazon Bedrock", "anthropic": "Anthropic", "openai": "OpenAI"}
LOCAL_NAME = "Local model (Qwen)"


@dataclass
class Backend:
    name: str
    model: BaseChatModel


class Models:
    """Calls the chosen model with tools; falls back from cloud to local; repairs common small-model slips."""

    def __init__(self, primary: Backend, fallback: Backend | None = None):
        self.primary, self.fallback = primary, fallback
        self.used: str = primary.name

    def invoke(self, messages: list[BaseMessage], tools: list[dict]) -> AIMessage:
        reply = self._call(messages, tools)
        if not reply.tool_calls and not _text(reply).strip():
            # Small local models sometimes reply with nothing: ask once more.
            reply = self._call(messages + [HumanMessage(
                "Continue: call a tool if you need data, otherwise give your answer now.")], tools)
        return reply

    def _call(self, messages: list[BaseMessage], tools: list[dict]) -> AIMessage:
        backends = [self.primary] + ([self.fallback] if self.fallback else [])
        last_error: Exception | None = None
        for backend in backends:
            try:
                model = backend.model.bind_tools(tools) if tools else backend.model
                reply = model.invoke(messages)
                self.used = backend.name
                return repair_tool_calls(reply)
            except Exception as error:  # every provider raises its own error types
                last_error = error
                log.warning("model %s failed: %s", backend.name, error)
                if backend is self.primary and self.fallback:
                    from app.metrics import MODEL_FALLBACKS

                    MODEL_FALLBACKS.inc()
        raise ModelUnavailable(_explain(last_error))


def _explain(error: Exception | None) -> str:
    text = str(error)
    if "not found" in text.lower() and "model" in text.lower():
        return f"{text} (run `ollama pull <model>` or set OLLAMA_MODEL to a name from `ollama list`)"
    return text


def _text(message: AIMessage) -> str:
    content = message.content
    if isinstance(content, list):  # Anthropic and Bedrock return a list of blocks
        return "".join(part.get("text", "") for part in content if isinstance(part, dict))
    return content or ""


def text_of(message: AIMessage) -> str:
    return _text(message).strip()


TOOL_CALL_TAG = re.compile(r"<tool_call>\s*(\{.*?\})\s*</tool_call>", re.S)


def repair_tool_calls(reply: AIMessage) -> AIMessage:
    """Small Qwen models sometimes write the tool call as text (<tool_call>{...}</tool_call>, or bare JSON)
    instead of a real tool call. Turn that text into the tool call it was meant to be."""
    if reply.tool_calls:
        return reply
    text = _text(reply)
    found = TOOL_CALL_TAG.findall(text)
    candidates = found or ([text.strip()] if text.strip().startswith("{") else [])
    calls = []
    for candidate in candidates:
        try:
            data = json.loads(candidate)
        except ValueError:
            continue
        if isinstance(data, dict) and isinstance(data.get("name"), str):
            arguments = data.get("arguments") or data.get("parameters") or {}
            calls.append({"name": data["name"], "args": arguments if isinstance(arguments, dict) else {},
                          "id": uuid.uuid4().hex, "type": "tool_call"})
    if not calls:
        return reply
    return AIMessage(content=TOOL_CALL_TAG.sub("", text).strip() if found else "", tool_calls=calls)
