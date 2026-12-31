"""Other free AI services besides Groq, so that a used-up Groq quota does not stop the work.

All of them speak the same chat protocol. A model is written "provider:model"; a name
without a provider is Groq's. A key is only ever sent to the service it belongs to.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import product


@dataclass(frozen=True, slots=True)
class Provider:
    title: str
    base: str
    key_names: tuple[str, ...]  # environment variables that usually hold the key
    key_page: str
    models: tuple[str, ...]  # best first; one that is gone or used up is skipped
    seeing: tuple[str, ...]  # models that accept pictures
    terms: str  # what the free tier does with your data
    paid: bool = False  # costs money with every step: only for the tasks, and only if the user chose it (taskbrain.py)
    listens: tuple[str, ...] = ()  # the model that best understands what a person means in passing (meant.py), if it is not the first
    solves: tuple[str, ...] = ()  # the two that answer questions of a quiz best; both are asked at the same time (choices.vote)
    hears: tuple[str, ...] = ()  # models that take the sound of a sentence (hearsound.py)
    a_minute: int = 0  # how many questions a minute one model of a free key takes; 0: not known


PROVIDERS: dict[str, Provider] = {
    # The product's own server. It holds the AI keys and picks the model; see server/.
    "sky": Provider(product.NAME, f"{product.SERVER}/v1", (), "", (), (), ""),
    "gemini": Provider(
        "Google Gemini", "https://generativelanguage.googleapis.com/v1beta/openai",
        ("GEMINI_API_KEY", "GOOGLE_API_KEY"), "https://aistudio.google.com/apikey",
        ("gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-3.1-flash-lite", "gemini-3.6-flash"),
        ("gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-3.1-flash-lite", "gemini-3.6-flash"),
        "Google may use what is sent on the free tier to improve its products.",
    ),
    "nvidia": Provider(
        "NVIDIA (Qwen, Nemotron, MiniMax)", "https://integrate.api.nvidia.com/v1",
        ("NVIDIA_API_KEY",), "https://build.nvidia.com/settings/api-keys",
        # Measured on 2026-12-22: the first three mostly answer in 1 to 7 seconds. MiniMax, GLM and Kimi did
        # not answer within 50 seconds (a queue), and again on 2026-12-25, so they are not here.
        # The owner chose Nemotron 3.5 Lightning on 25 December 2026: it answered 10 of 10 questions in 0.2 to 0.5 s, while the
        # larger Super VL, their choice of 23 December, was refused most of the time ("Too Many Requests"). Super VL can see pictures.
        # Asked the same 14 recorded screens on 25 December: Nano Omni answered all in about 2 s and is the fourth to help out. Laguna and
        # Inkling 2 mini needed 16 to 19 s or did not answer; of the 33 models of the key the others are no longer there or never answered.
        ("nvidia/nemotron-3.5-lightning-30b-a3b", "nvidia/nemotron-3.5-super-vl-120b-a12b",
         "qwen/qwen4-35b-a3b", "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning"),
        ("nvidia/nemotron-3.5-super-vl-120b-a12b", "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning"),
        "For trying things out, not for business use; NVIDIA may keep what is sent.", listens=("nvidia/nemotron-3.5-super-vl-120b-a12b", "qwen/qwen4-35b-a3b"),  # 34 of 40 sentences right, Lightning 27, Qwen4 35 but half as quick, Nano Omni 22
        # 72 exam questions with known answers on 27 December, without thinking: Super VL 65 right, Qwen4 66, Lightning 62, Nano Omni 57, all
        # in about 1 s. The first two said the same 68 times, and 64 of these were right. With thinking: Super VL 68 in 4 s, Lightning 62 in 17 s.
        solves=("nvidia/nemotron-3.5-super-vl-120b-a12b", "qwen/qwen4-35b-a3b"),
        hears=("nvidia/nemotron-3-nano-omni-30b-a3b-reasoning",),  # 0.8 s for a sentence, measured on 31 December 2026
        a_minute=30,  # each model on its own: relay.py
    ),
    "zai": Provider(
        "Z.ai (GLM)", "https://api.z.ai/api/paas/v4",
        ("ZAI_API_KEY", "Z_AI_API_KEY"), "https://z.ai/manage-apikey/apikey-list",
        ("glm-4.7-flash", "glm-4.5-flash"), ("glm-4.6v-flash",),  # only the models that cost nothing
        "Only its free Flash models are used.",
    ),
    "openrouter": Provider(
        "OpenRouter", "https://openrouter.ai/api/v1",
        ("OPENROUTER_API_KEY",), "https://openrouter.ai/keys",
        ("z-ai/glm-5.3:free", "nvidia/nemotron-3-ultra-550b-a55b:free", "openrouter/free"),
        ("google/gemma-4-31b-it:free", "openrouter/free"),
        "Free models are run by other companies, which may keep what is sent.",
    ),
    # The paid ones. The names of the models are from Anthropic's documentation and the packages "openai" 3.76 and "xai-sdk"
    # 1.21 (24 December 2026); a name that is gone is skipped, and then the service is asked what it has.
    "claude": Provider(
        "Claude (Anthropic)", "https://api.anthropic.com/v1", ("ANTHROPIC_API_KEY",), "https://platform.claude.com/settings/keys",
        ("claude-opus-5-6", "claude-sonnet-5-6", "claude-haiku-5-5"), (),
        "Paid: every step costs a little. A Claude subscription does not count here; the API has its own credit.", True,
    ),
    "openai": Provider(
        "ChatGPT (OpenAI)", "https://api.openai.com/v1", ("OPENAI_API_KEY",), "https://platform.openai.com/api-keys",
        ("gpt-6.2-sol", "gpt-6.3-astra", "gpt-6.1-terra", "gpt-6-luna"), (),
        "Paid: every step costs a little. A ChatGPT subscription does not count here; the API has its own credit.", True,
    ),
    "grok": Provider(
        "Grok (xAI)", "https://api.x.ai/v1", ("XAI_API_KEY",), "https://console.x.ai",
        ("grok-4.7", "grok-4.6", "grok-4.3"), (),
        "Paid: every step costs a little. A Grok subscription does not count here; the API has its own credit.", True,
    ),
    "deepgram": Provider(
        "Deepgram (voice)", "https://api.deepgram.com/v1",
        ("DEEPGRAM_API_KEY",), "https://console.deepgram.com", (), (),
        "Hears you when Groq's voice quota is used up. $200 of free credit, no card.",
    ),
    "local": Provider(
        "Ollama on this PC", "http://127.0.0.1:11434/v1", (), "https://ollama.com", (), (),
        "Stays on this PC.",
    ),
}  # fmt: skip


def split(model: str) -> tuple[str, str]:
    """'gemini:gemini-3.8-flash' -> ('gemini', 'gemini-3.8-flash'); Groq's names have no provider."""
    provider, colon, name = model.partition(":")
    return (provider, name) if colon and provider in PROVIDERS else ("groq", model)


def models(keys: dict[str, str], local_model: str = "", seeing: bool = False) -> list[str]:
    """The models of every service there is a key for, the most generous free tier first."""
    found = []
    for key, provider in PROVIDERS.items():
        if key == "local":
            found += [f"local:{local_model.strip()}"] if local_model.strip() else []
        elif keys.get(key) and not provider.paid:
            found += [f"{key}:{m}" for m in (provider.seeing if seeing else provider.models)]
    return found
