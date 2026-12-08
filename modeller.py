"""Saglayici anahtarinin erisebildigi modelleri listeler.
Calistir: python modeller.py  (anahtari terminale yapistir, sohbete yazma)

Saglayici secimi:
  python modeller.py             (varsayilan: gemini)
  python modeller.py claude
  python modeller.py chatgpt
"""
import sys


def list_gemini(key: str) -> None:
    from google import genai
    client = genai.Client(api_key=key)
    for m in client.models.list():
        if "generateContent" in (m.supported_actions or []):
            print(m.name.replace("models/", ""))


def list_anthropic(key: str) -> None:
    import anthropic
    client = anthropic.Anthropic(api_key=key)
    for m in client.models.list(limit=100):
        print(m.id)


def list_openai(key: str) -> None:
    from openai import OpenAI
    client = OpenAI(api_key=key)
    for m in client.models.list():
        print(m.id)


def main() -> None:
    choice = (sys.argv[1] if len(sys.argv) > 1 else "gemini").strip().lower()
    if choice in ("claude", "anthropic"):
        provider = "claude"
    elif choice in ("chatgpt", "gpt", "openai"):
        provider = "chatgpt"
    elif choice in ("gemini", "google"):
        provider = "gemini"
    else:
        print(f"Bilinmeyen saglayici: {choice}. gemini | claude | chatgpt")
        return
    key = input(f"{provider} API anahtari: ").strip()
    if provider == "claude":
        list_anthropic(key)
    elif provider == "chatgpt":
        list_openai(key)
    else:
        list_gemini(key)


if __name__ == "__main__":
    main()
