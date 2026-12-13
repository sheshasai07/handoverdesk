"""CrewAI adapter imported only for chat workspace tasks."""
from crewai import BaseLLM
from pydantic import PrivateAttr
from .openrouter import OpenRouterClient


class OpenRouterLLM(BaseLLM):
    _client: object = PrivateAttr()

    def __init__(self, **options):
        client = OpenRouterClient(**options)
        super().__init__(model=client.model, temperature=0, provider="openrouter", context_window_size=1048576)
        self._client = client

    def call(self, messages, tools=None, callbacks=None, available_functions=None, from_task=None, from_agent=None, response_model=None):
        return self._client.complete(messages, tools=tools, response_model=response_model, visible=self._client.agent == "Supervisor")

    def supports_function_calling(self):
        return True

    def supports_stop_words(self):
        return False

    def supports_multimodal(self):
        return True
