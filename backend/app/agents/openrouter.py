"""Chat-only OpenRouter transport with streaming tools and opaque reasoning replay."""
from copy import deepcopy
import json
import os
from uuid import uuid4
import requests

from .events import StreamCancelled, answer_text

ENDPOINT = "https://openrouter.ai/api/v1/chat/completions"
DEFAULT_MODEL = "meta/muse-ember-1.1:free"


class OpenRouterError(RuntimeError):
    pass


class OpenRouterClient:
    def __init__(self, *, agent="Supervisor", on_event=None, cancelled=None, stream=True, attachments=None):
        self.key = os.getenv("OPENROUTER_API_KEY", "").strip()
        if not self.key:
            raise OpenRouterError("Set OPENROUTER_API_KEY in backend/.env to enable Chat")
        self.model = (os.getenv("CREWAI_MODEL") or DEFAULT_MODEL).removeprefix("openrouter/")
        self.agent, self.on_event, self.cancelled = agent, on_event, cancelled
        self.stream, self.attachments = stream, attachments or []
        self.originals = {}

    def check(self):
        if self.cancelled and self.cancelled():
            raise StreamCancelled()

    def emit(self, event):
        self.check()
        if self.on_event:
            self.on_event({"agent": self.agent, **event})

    @staticmethod
    def message_key(message):
        if message.get("tool_calls"):
            return "tools:" + ",".join(call.get("id", "") for call in message["tool_calls"])
        return "text:" + str(message.get("content", ""))

    def prepare(self, messages):
        result = []
        for source in messages:
            message = deepcopy(source)
            if message.get("role") == "assistant":
                original = self.originals.get(self.message_key(message))
                if original:
                    message = deepcopy(original)
            result.append(message)
        if self.attachments:
            for message in reversed(result):
                if message.get("role") == "user":
                    content = message.get("content", "")
                    message["content"] = ([{"type":"text","text":content}] if isinstance(content, str) else content) + [item.part() for item in self.attachments]
                    break
        return result

    def _stream_message(self, response, stream_id, visible):
        text, tools, reasoning = [], {}, {}
        public = ""
        finish, ended = None, False
        for raw in response.iter_lines(chunk_size=1, decode_unicode=True):
            self.check()
            if isinstance(raw, bytes):
                raw = raw.decode("utf-8")
            if not raw or not raw.startswith("data:"):
                continue
            value = raw[5:].strip()
            if value == "[DONE]":
                ended = True
                break
            try:
                item = json.loads(value)
            except ValueError:
                raise OpenRouterError("OpenRouter returned an invalid stream") from None
            if item.get("error"):
                raise OpenRouterError("The model stream failed. Please retry the request.")
            for choice in item.get("choices", []):
                finish = choice.get("finish_reason") or finish
                delta = choice.get("delta", {})
                if isinstance(delta.get("content"), str):
                    text.append(delta["content"])
                    if visible:
                        updated = answer_text("".join(text))
                        if updated.startswith(public) and len(updated) > len(public):
                            self.emit({"type":"delta","stream_id":stream_id,"text":updated[len(public):]})
                            public = updated
                for fragment in delta.get("tool_calls") or []:
                    index = fragment.get("index", 0)
                    call = tools.setdefault(index, {"id":"", "type":"function", "function":{"name":"","arguments":""}})
                    if fragment.get("id"):
                        call["id"] += fragment["id"]
                    for key in ("name", "arguments"):
                        call["function"][key] += fragment.get("function", {}).get(key, "")
                for part in delta.get("reasoning_details") or []:
                    detail = reasoning.setdefault(part.get("index", len(reasoning)), {})
                    for key, value in part.items():
                        if key in ("text", "data", "signature") and isinstance(value, str):
                            detail[key] = detail.get(key, "") + value
                        else:
                            detail[key] = value
        if not ended or finish is None:
            raise OpenRouterError("The model stream ended before completion. Please retry.")
        message = {"role":"assistant", "content":"".join(text) or None}
        if tools:
            message["tool_calls"] = [tools[key] for key in sorted(tools)]
        if reasoning:
            message["reasoning_details"] = [reasoning[key] for key in sorted(reasoning)]
        return message, finish

    def complete(self, messages, *, tools=None, response_model=None, visible=False):
        self.check()
        try:
            max_tokens = int(os.getenv("OPENROUTER_MAX_TOKENS", "2000"))
        except ValueError:
            raise OpenRouterError("OPENROUTER_MAX_TOKENS must be an integer") from None
        if not 2000 <= max_tokens <= 524288:
            raise OpenRouterError("OPENROUTER_MAX_TOKENS must be at least 2000")
        effort = os.getenv("OPENROUTER_REASONING_EFFORT", "medium")
        if effort not in ("minimal", "low", "medium", "high", "xhigh", "max"):
            raise OpenRouterError("Invalid OpenRouter reasoning effort")
        stream_id = uuid4().hex
        self.emit({"type":"trace","stage":"model_started","status":"working","message":"Reviewing the request and available context"})
        if visible:
            self.emit({"type":"answer_start","stream_id":stream_id})
        payload = {"model":self.model,"messages":self.prepare(messages),"temperature":0,"max_tokens":max_tokens,"reasoning":{"effort":effort},"stream":self.stream}
        if tools:
            payload.update(tools=tools, parallel_tool_calls=False)
        if response_model:
            payload["response_format"] = {"type":"json_schema","json_schema":{"name":response_model.__name__,"schema":response_model.model_json_schema()}}
        try:
            response = requests.post(ENDPOINT, headers={"Authorization":"Bearer " + self.key,"Content-Type":"application/json","X-OpenRouter-Title":"HandOverDesk"}, json=payload, stream=self.stream, timeout=(10,120))
            with response:
                if response.status_code in (401, 403):
                    raise OpenRouterError("OpenRouter rejected the API key or model access")
                if response.status_code == 429:
                    raise OpenRouterError("OpenRouter rate limit reached. Retry shortly.")
                if not response.ok:
                    raise OpenRouterError(f"OpenRouter request failed (HTTP {response.status_code})")
                if self.stream:
                    response.encoding = "utf-8"
                    message, finish = self._stream_message(response, stream_id, visible)
                else:
                    choice = response.json()["choices"][0]
                    message, finish = choice["message"], choice.get("finish_reason")
        except requests.Timeout:
            raise OpenRouterError("The model timed out. Please retry.") from None
        except requests.RequestException:
            raise OpenRouterError("Could not reach OpenRouter. Please retry.") from None
        except (KeyError, IndexError, ValueError, TypeError):
            raise OpenRouterError("OpenRouter returned an invalid response") from None
        if finish == "length":
            raise OpenRouterError("The model reached its output limit. Shorten the request or raise OPENROUTER_MAX_TOKENS.")
        message["role"] = "assistant"
        self.originals[self.message_key(message)] = deepcopy(message)
        calls = message.get("tool_calls") or []
        if calls:
            if visible:
                self.emit({"type":"answer_start","stream_id":stream_id})
            if any(not call.get("id") or not isinstance(call.get("function", {}).get("arguments"), str) for call in calls):
                raise OpenRouterError("The model returned invalid tool calls")
            return calls
        content = message.get("content")
        if not isinstance(content, str) or not content.strip():
            raise OpenRouterError("The model returned no answer")
        public = answer_text(content)
        self.emit({"type":"trace","stage":"agent_response","stream_id":stream_id,"status":"completed","message":"Agent response ready",**({"output":public} if public else {})})
        if response_model:
            try:
                return response_model.model_validate_json(content)
            except ValueError:
                raise OpenRouterError("The model returned an invalid structured answer") from None
        return content
