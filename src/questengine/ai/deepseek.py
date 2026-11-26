"""DeepSeek Chat Completions adapter."""
import json

from questengine.ai.compatible import CompatibleMaster, ProviderError


class DeepSeekMaster(CompatibleMaster):
    def __init__(self, api_key: str, model: str = "deepseek-flash", language: str = "ru"):
        super().__init__("https://api.deepseek.com", api_key, model, timeout=25, language=language)

    def _payload(self, system: str, data: dict, json_output: bool) -> dict:
        payload = super()._payload(system, data, json_output)
        payload["thinking"] = {"type": "disabled"}
        payload["max_tokens"] = 128 if json_output else 400
        if json_output:
            payload["response_format"] = {"type": "json_object"}
        return payload

    def check(self) -> None:
        raw = self._ask('Return only JSON {"ok": true}.', {"test": "connection"}, json_output=True)
        try:
            result = json.loads(raw)
        except ValueError:
            raise ProviderError("DeepSeek returned invalid test JSON") from None
        if not isinstance(result, dict) or set(result) != {"ok"} or result["ok"] is not True:
            raise ProviderError("DeepSeek returned an unexpected test response")
