"""Yapay zeka saglayici adaptörleri: Claude (Anthropic) ve ChatGPT (OpenAI).

Her adaptör ayni sozlesmeyi uygular:
  - run_agent(models, user_text, execute, tools, system) -> str
  - ping(model) -> None (anahtar dogrulama)

execute(name, args), ai_agent.execute tarafindan saglanir. Boylece arac guvenligi
(yetki, onay butonu) saglayicidan bagimsizdir.
"""
import asyncio
import json
import importlib.util
import logging
import os
import time

log = logging.getLogger("dj.providers")

MAX_ROUNDS = 4
MAX_TOOL_OUTPUT = 3000
BAD_COOLDOWN = 300

DEFAULT_OPENAI_MODEL = "gpt-5.1"
DEFAULT_ANTHROPIC_MODEL = "claude-opus-4-8"
FALLBACK_ANTHROPIC = ("claude-sonnet-4-6", "claude-opus-4-5")
FALLBACK_OPENAI = ("gpt-5-mini", "gpt-4.1")

# Anthropic sabit max_tokens ister; dusuk deger arac cagrisini keser.
ANTHROPIC_MAX_TOKENS = int(os.getenv("ANTHROPIC_MAX_TOKENS", "4096"))
OPENAI_MAX_TOKENS = int(os.getenv("OPENAI_MAX_TOKENS", "4096"))
CLIENT_TIMEOUT = float(os.getenv("AI_CALL_TIMEOUT", "20"))

_bad_until: dict[str, float] = {}

# RAM tasarrufu: SDK'lar ancak gercekten kullanilacagi zaman yuklenir (import maliyeti yuksek).
AsyncAnthropic = None
AsyncOpenAI = None


def _load_anthropic():
    global AsyncAnthropic
    if AsyncAnthropic is None:
        try:
            from anthropic import AsyncAnthropic as _cls
        except ImportError:
            return None
        AsyncAnthropic = _cls
    return AsyncAnthropic


def _load_openai():
    global AsyncOpenAI
    if AsyncOpenAI is None:
        try:
            from openai import AsyncOpenAI as _cls
        except ImportError:
            return None
        AsyncOpenAI = _cls
    return AsyncOpenAI


def _installed(module: str) -> bool:
    try:
        return importlib.util.find_spec(module) is not None
    except (ImportError, ValueError):
        return False


def available(name: str) -> bool:
    if name == "anthropic":
        return _installed("anthropic")
    if name == "openai":
        return _installed("openai")
    return False


# --------------------------------------------------------------------------
# Hata yardimcilari
# --------------------------------------------------------------------------
def is_timeout(e: Exception) -> bool:
    return isinstance(e, (asyncio.TimeoutError, TimeoutError)) or "timeout" in type(e).__name__.lower()


def _status(e: Exception):
    return getattr(e, "status_code", None) or getattr(e, "code", None)


def is_retryable(e: Exception) -> bool:
    if is_timeout(e):
        return True
    code = _status(e)
    if isinstance(code, int) and code in {408, 409, 429, 500, 502, 503, 504}:
        return True
    msg = str(e).lower()
    return any(h in msg for h in ("overloaded", "rate limit", "rate_limit", "unavailable",
                                  "deadline", "internal", "capacity"))


def friendly_error(provider: str, e: Exception) -> str:
    label = {"openai": "ChatGPT", "anthropic": "Claude", "gemini": "Gemini"}.get(provider, provider)
    code = _status(e)
    low = str(e).lower()
    if code == 401 or "api key" in low or "invalid x-api-key" in low or "authentication" in low:
        return f"{label} API anahtari gecersiz. Anahtari kontrol et (/settings key ya da .env)."
    if code == 403 or "permission" in low:
        return f"{label} API anahtarinin bu modele erisimi yok."
    if code == 404 or "not_found" in low or "does not exist" in low:
        return f"{label} modeli bulunamadi. /settings model veya .env model adini kontrol et."
    if code == 429 or "rate_limit" in low or "quota" in low or "credit" in low:
        return f"{label} kotasi/kredisi doldu veya cok hizli istek geldi. Biraz sonra tekrar dene."
    if is_timeout(e):
        return f"{label} zamaninda cevap vermedi. Biraz sonra tekrar dene."
    return f"{label} hatasi ({type(e).__name__}). Ayrinti terminaldeki [ai] loglarinda."


async def _try_models(scope: str, models: list[str], call):
    """call(model) -> cevap. Retry edilebilir hatada siradaki modele gecer."""
    if isinstance(models, str):
        models = [models]
    now = time.time()
    order = [m for m in models if _bad_until.get(f"{scope}:{m}", 0) <= now] or list(models)
    last = None
    for m in order:
        ck = f"{scope}:{m}"
        t0 = time.time()
        try:
            resp = await call(m)
        except Exception as e:
            last = e
            if is_retryable(e):
                _bad_until[ck] = time.time() + BAD_COOLDOWN
                log.warning("[ai] %s failed (%s, %.1f s): %s", m, type(e).__name__,
                            time.time() - t0, str(e)[:120])
                continue
            raise
        _bad_until.pop(ck, None)
        log.info("[ai] model=%s %.1f s", m, time.time() - t0)
        if m != models[0]:
            log.warning("[ai] Fallback model used instead of primary model: %s", m)
        return resp
    raise last


# --------------------------------------------------------------------------
# Anthropic (Claude)
# --------------------------------------------------------------------------
class AnthropicClient:
    def __init__(self, api_key: str, timeout: float = CLIENT_TIMEOUT):
        cls = _load_anthropic()
        if cls is None:
            raise RuntimeError("anthropic package is not installed")
        self._client = cls(api_key=api_key, timeout=timeout, max_retries=0)

    def _tools(self, tools: list[dict]) -> list[dict]:
        return [{"name": t["name"], "description": t["description"],
                 "input_schema": t["input_schema"]} for t in tools]

    async def run_agent(self, models, user_text: str, execute, tools: list[dict], system: str) -> str:
        messages = [{"role": "user", "content": user_text}]
        for _ in range(MAX_ROUNDS):
            resp = await _try_models(
                f"anthropic:{id(self._client)}", models,
                lambda m: asyncio.wait_for(
                    self._client.messages.create(
                        model=m,
                        max_tokens=ANTHROPIC_MAX_TOKENS,
                        system=system,
                        tools=self._tools(tools),
                        messages=messages,
                    ),
                    timeout=CLIENT_TIMEOUT + 5,
                ),
            )
            blocks = list(resp.content or [])
            calls = [b for b in blocks if getattr(b, "type", None) == "tool_use"]
            if not calls:
                text = "".join(getattr(b, "text", "") for b in blocks
                               if getattr(b, "type", None) == "text")
                return text.strip() or "Cevap alinamadi (model bos dondu)."
            messages.append({"role": "assistant", "content": blocks})
            results = []
            for block in calls:
                args = dict(getattr(block, "input", None) or {})
                out = str(await execute(block.name, args))
                log.info("[ai] tool: %s %s -> %s", block.name, args, out[:200])
                results.append({
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": out[:MAX_TOOL_OUTPUT],
                })
            messages.append({"role": "user", "content": results})
        return "Bu istek cok fazla adim gerektirdi. Daha basit yazar misin?"

    async def ping(self, model: str) -> None:
        await asyncio.wait_for(
            self._client.messages.create(
                model=model,
                max_tokens=8,
                messages=[{"role": "user", "content": "ping"}],
            ),
            timeout=12.0,
        )


# --------------------------------------------------------------------------
# OpenAI (ChatGPT)
# --------------------------------------------------------------------------
class OpenAIClient:
    def __init__(self, api_key: str, timeout: float = CLIENT_TIMEOUT):
        cls = _load_openai()
        if cls is None:
            raise RuntimeError("openai package is not installed")
        self._client = cls(api_key=api_key, timeout=timeout, max_retries=0)

    def _tools(self, tools: list[dict]) -> list[dict]:
        return [{"type": "function", "function": {
            "name": t["name"],
            "description": t["description"],
            "parameters": t["input_schema"],
        }} for t in tools]

    @staticmethod
    def _model_kwargs(model: str) -> dict:
        # o-serisi ve gpt-5 ailesi max_completion_tokens kullanir.
        name = model.lower()
        if name.startswith(("o1", "o3", "o4", "gpt-5")):
            return {"max_completion_tokens": OPENAI_MAX_TOKENS}
        return {"max_tokens": OPENAI_MAX_TOKENS}

    async def run_agent(self, models, user_text: str, execute, tools: list[dict], system: str) -> str:
        messages = [{"role": "system", "content": system},
                    {"role": "user", "content": user_text}]
        for _ in range(MAX_ROUNDS):
            async def call(m):
                return await asyncio.wait_for(
                    self._client.chat.completions.create(
                        model=m,
                        messages=messages,
                        tools=self._tools(tools),
                        **self._model_kwargs(m),
                    ),
                    timeout=CLIENT_TIMEOUT + 5,
                )

            resp = await _try_models(f"openai:{id(self._client)}", models, call)
            msg = resp.choices[0].message
            calls = list(getattr(msg, "tool_calls", None) or [])
            if not calls:
                return (msg.content or "").strip() or "Cevap alinamadi (model bos dondu)."
            messages.append({
                "role": "assistant",
                "content": msg.content or None,
                "tool_calls": [{
                    "id": c.id,
                    "type": "function",
                    "function": {"name": c.function.name,
                                 "arguments": c.function.arguments or "{}"},
                } for c in calls],
            })
            for c in calls:
                try:
                    args = json.loads(c.function.arguments or "{}")
                except Exception:
                    args = {}
                out = str(await execute(c.function.name, args))
                log.info("[ai] tool: %s %s -> %s", c.function.name, args, out[:200])
                messages.append({
                    "role": "tool",
                    "tool_call_id": c.id,
                    "content": out[:MAX_TOOL_OUTPUT],
                })
        return "Bu istek cok fazla adim gerektirdi. Daha basit yazar misin?"

    async def ping(self, model: str) -> None:
        await asyncio.wait_for(
            self._client.chat.completions.create(
                model=model,
                messages=[{"role": "user", "content": "ping"}],
                **self._model_kwargs(model),
            ),
            timeout=12.0,
        )


# --------------------------------------------------------------------------
# Fabrika ve dogrulama
# --------------------------------------------------------------------------
def build_provider(name: str, api_key: str, timeout: float = CLIENT_TIMEOUT):
    if name == "anthropic":
        return AnthropicClient(api_key, timeout)
    if name == "openai":
        return OpenAIClient(api_key, timeout)
    raise ValueError(f"Unknown provider: {name}")


async def validate(client, model: str) -> tuple[bool, str]:
    try:
        await client.ping(model)
        return True, "Anahtar dogrulandi."
    except Exception as e:
        code = _status(e)
        low = str(e).lower()
        if code in (401, 403) or "api key" in low or "invalid x-api-key" in low or "authentication" in low:
            return False, "Anahtar gecersiz veya bu modele erisimi yok."
        if code == 404 or "not_found" in low or "does not exist" in low:
            return False, f"Model bulunamadi: {model}"
        if code == 429 or "rate_limit" in low or "quota" in low or "credit" in low:
            return False, "Anahtarin kotasi/kredisi dolu. Kaydedilmedi, biraz sonra tekrar dene."
        if is_timeout(e):
            return False, "Dogrulama zaman asimina ugradi. Biraz sonra tekrar dene."
        return False, f"Dogrulama basarisiz: {str(e)[:150]}"
