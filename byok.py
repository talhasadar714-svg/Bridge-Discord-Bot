"""
BYOK (Bring Your Own Key): her sunucu kendi AI API anahtarini /settings ile tanimlar.

Saglayicilar: Gemini, Claude (Anthropic), ChatGPT (OpenAI).

Guvenlik:
  - Anahtari sadece 'Sunucuyu Yonet' yetkisi olanlar girebilir.
  - Anahtar sifreli saklanir (Fernet). Sifreleme anahtari:
      1) .env'deki BYOK_MASTER_KEY (gecerliyse)
      2) byok.key dosyasi (yoksa ilk acilista uretilir)
  - Anahtar kaydedilmeden once gercek bir istekle dogrulanir.
  - Anahtar loga veya kanala yazilmaz; gosterilirken sadece son 4 karakter.
  - Tum ayar mesajlari ephemeral (sadece komutu yazana gorunur).
"""
import asyncio
import hashlib
import json
import logging
import os
import re
import time
from pathlib import Path
from types import SimpleNamespace

import discord
from discord import app_commands

import providers

try:
    from cryptography.fernet import Fernet, InvalidToken
except ImportError:
    Fernet = None
    InvalidToken = Exception

log = logging.getLogger("dj.byok")
BASE = Path(__file__).parent
STORE = BASE / "byok.json"
KEY_FILE = BASE / "byok.key"
VALIDATE_TIMEOUT = 12.0
FALLBACK_MODELS = ("gemini-2.5-flash",)  # Gemini: secilen model hata verirse anahtarin kendisini bununla dener
KEY_RE = re.compile(r"[\x21-\x7e]{20,200}")
MODEL_RE = re.compile(r"[a-z0-9][a-z0-9.\-]{2,60}")

PROVIDER_LABELS = {"gemini": "Gemini", "anthropic": "Claude", "openai": "ChatGPT"}


def normalize_provider(raw) -> str | None:
    n = str(raw or "").strip().lower()
    return {
        "gemini": "gemini", "google": "gemini",
        "claude": "anthropic", "anthropic": "anthropic",
        "chatgpt": "openai", "gpt": "openai", "openai": "openai",
    }.get(n)


def has_manage(member) -> bool:
    gp = member.guild_permissions
    return bool(gp.administrator or gp.manage_guild)


def mask(key: str) -> str:
    return f"...{key[-4:]}" if len(key) >= 8 else "****"


def scrub(text, key: str) -> str:
    s = str(text)
    return s.replace(key, "[key]") if key else s


def load_master_key() -> tuple[str, str]:
    """(master_key, source). Source: env | file | generated | none"""
    if Fernet is None:
        return "", "none"
    raw = os.getenv("BYOK_MASTER_KEY", "").strip().strip('"').strip("'")
    if raw:
        try:
            Fernet(raw.encode())
            return raw, "env"
        except Exception:
            log.error("[byok] BYOK_MASTER_KEY is invalid, ignoring it. Remove that line from .env.")
    if KEY_FILE.exists():
        return KEY_FILE.read_text(encoding="utf-8").strip(), "file"
    raw = Fernet.generate_key().decode()
    KEY_FILE.write_text(raw, encoding="utf-8")
    log.warning("[byok] byok.key generated. Do not lose this file and do not upload it to GitHub.")
    return raw, "generated"


# --------------------------------------------------------------------------
# Sifreli depo
# --------------------------------------------------------------------------
class KeyStore:
    def __init__(self):
        self.fernet = None
        if Fernet is None:
            log.warning("[byok] 'cryptography' package is missing: python -m pip install cryptography")
        else:
            raw, source = load_master_key()
            try:
                self.fernet = Fernet(raw.encode())
                log.info("[byok] Encryption key ready (source=%s)", source)
            except Exception:
                log.error("[byok] Encryption key is invalid (source=%s).", source)
        self.data = self._load()

    @property
    def enabled(self) -> bool:
        return self.fernet is not None

    def _load(self) -> dict:
        try:
            return json.loads(STORE.read_text(encoding="utf-8")) if STORE.exists() else {}
        except Exception:
            log.exception("[byok] Could not read byok.json")
            return {}

    def _save(self) -> None:
        tmp = STORE.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=2), encoding="utf-8")
        tmp.replace(STORE)

    def get(self, guild_id: int):
        """(anahtar|None, model|None, saglayici). Eski kayitlar Gemini sayilir."""
        rec = self.data.get(str(guild_id))
        if not rec or not self.fernet:
            return None, None, "gemini"
        try:
            key = self.fernet.decrypt(rec["key"].encode()).decode()
            return key, rec.get("model"), normalize_provider(rec.get("provider")) or "gemini"
        except (InvalidToken, KeyError):
            log.error("[byok] guild=%s could not decrypt key (the encryption key may have changed)", guild_id)
            return None, None, "gemini"

    def info(self, guild_id: int) -> dict | None:
        rec = self.data.get(str(guild_id))
        if not rec:
            return None
        return {
            "mask": rec.get("mask", "?"),
            "model": rec.get("model"),
            "provider": normalize_provider(rec.get("provider")) or "gemini",
            "updated": rec.get("updated"),
        }

    def set(self, guild_id: int, provider: str, key: str, model: str, by: int) -> None:
        self.data[str(guild_id)] = {
            "provider": provider,
            "key": self.fernet.encrypt(key.encode()).decode(),
            "mask": mask(key),
            "model": model,
            "updated": int(time.time()),
            "by": by,
        }
        self._save()

    def set_model(self, guild_id: int, model: str) -> bool:
        rec = self.data.get(str(guild_id))
        if not rec:
            return False
        rec["model"] = model
        rec["updated"] = int(time.time())
        self._save()
        return True

    def clear(self, guild_id: int) -> bool:
        if self.data.pop(str(guild_id), None) is None:
            return False
        self._save()
        return True


# --------------------------------------------------------------------------
# Sunucuya gore istemci secimi
# --------------------------------------------------------------------------
class Resolver:
    """Sunucu icin (client, model, saglayici) doner. Anahtar yoksa None."""

    def __init__(self, store: KeyStore, build_for, provider_ready, default_provider: str, default_model: str):
        self.store = store
        self.build_for = build_for
        self.provider_ready = provider_ready
        self.default_provider = default_provider
        self.default_model = default_model
        self._cache: dict[int, tuple[str, str, object]] = {}

    def for_guild(self, guild_id: int):
        key, model, provider = self.store.get(guild_id)
        if not key:
            return None
        fp = hashlib.sha256(f"{provider}:{key}".encode()).hexdigest()
        hit = self._cache.get(guild_id)
        if not hit or hit[0] != fp:
            hit = (fp, provider, self.build_for(provider, key))
            self._cache[guild_id] = hit
        return hit[2], model, hit[1]


async def _ping(client, model: str) -> None:
    await asyncio.wait_for(
        client.aio.models.generate_content(model=model, contents="ping",
                                           config={"max_output_tokens": 16}),
        timeout=VALIDATE_TIMEOUT)


async def validate_gemini(client, model: str, key: str) -> tuple[bool, str]:
    """Gemini anahtarini kucuk bir istekle dener; model hatasiysa yedek modelle tekrar dener."""
    last = None  # (tur, kod, ayrinti)
    for m in (model, *[x for x in FALLBACK_MODELS if x != model]):
        try:
            await _ping(client, m)
            if m != model:
                return False, (f"Anahtar calisiyor ama '{model}' modeli su an hata veriyor "
                               f"('{m}' calisti). Model alanina {m} yazip tekrar dene.")
            return True, "Anahtar dogrulandi."
        except (asyncio.TimeoutError, TimeoutError):
            log.warning("[byok] Validation timeout model=%s", m)
            last = ("timeout", None, "zaman asimi")
        except Exception as e:
            msg = scrub(e, key)
            code = getattr(e, "code", None)
            log.warning("[byok] Validation error model=%s: %s code=%s message=%s",
                        m, type(e).__name__, code, msg[:400])
            low = msg.lower()
            if "api key" in low or "api_key" in low or "permission" in low or code in (401, 403):
                return False, "Anahtar gecersiz veya bu modele erisimi yok."
            if code == 404 or "not found" in low:
                last = ("notfound", code, f"Model bulunamadi: {m}")
                continue
            if code == 429 or "resource_exhausted" in low:
                return False, "Anahtarin kotasi dolu. Kaydedilmedi, biraz sonra tekrar dene."
            last = ("server", code, msg[:150])
    kind, code, detail = last or ("?", None, "bilinmiyor")
    if kind == "timeout":
        return False, "Dogrulama zaman asimina ugradi. Biraz sonra tekrar dene."
    return False, f"Dogrulama basarisiz (kod {code}): {detail}"


async def validate_key(provider: str, build_for, model: str, key: str) -> tuple[bool, str]:
    """Saglayiciya gore anahtar dogrulamasi."""
    try:
        client = build_for(provider, key)
    except Exception as e:
        return False, f"Istemci kurulamadi: {str(e)[:120]}"
    if provider == "gemini":
        return await validate_gemini(client, model, key)
    return await providers.validate(client, model)


# --------------------------------------------------------------------------
# Discord arayuzu
# --------------------------------------------------------------------------
class KeyModal(discord.ui.Modal, title="AI API key"):
    api_key = discord.ui.TextInput(label="API key", placeholder="AIza... / sk-ant-... / sk-...",
                                   min_length=20, max_length=200)
    provider = discord.ui.TextInput(label="Provider: gemini, claude or chatgpt", required=False,
                                    max_length=20, placeholder="gemini")
    model = discord.ui.TextInput(label="Model (leave empty for default)", required=False,
                                 max_length=60, placeholder="gemini-2.5-flash")

    def __init__(self, svc):
        super().__init__()
        self.svc = svc

    async def on_submit(self, inter: discord.Interaction):
        if not inter.guild or not has_manage(inter.user):
            await inter.response.send_message("Bu islem icin 'Sunucuyu Yonet' yetkisi gerekir.", ephemeral=True)
            return
        raw_provider = (self.provider.value or "").strip()
        provider = normalize_provider(raw_provider) if raw_provider else self.svc.default_provider
        if provider is None:
            await inter.response.send_message(
                "Saglayici gecersiz. 'gemini', 'claude' veya 'chatgpt' yaz.", ephemeral=True)
            return
        if not self.svc.provider_ready(provider):
            await inter.response.send_message(
                f"{PROVIDER_LABELS[provider]} SDK'si kurulu degil. Bot sahibi requirements.txt'i kurmali "
                "(pip install -r requirements.txt).", ephemeral=True)
            return
        key = re.sub(r"\s+", "", self.api_key.value).strip('"').strip("'")
        model = (self.model.value or "").strip() or self.svc.default_model_for(provider)
        if not KEY_RE.fullmatch(key):
            await inter.response.send_message("Anahtar bicimi gecersiz.", ephemeral=True)
            return
        if not MODEL_RE.fullmatch(model):
            await inter.response.send_message("Model adi gecersiz. Ornek: gemini-2.5-flash", ephemeral=True)
            return
        await inter.response.defer(ephemeral=True, thinking=True)
        ok, msg = await validate_key(provider, self.svc.build_for, model, key)
        if not ok:
            log.warning("[byok] guild=%s provider=%s validation failed: %s", inter.guild_id, provider, msg)
            await inter.followup.send(msg, ephemeral=True)
            return
        self.svc.store.set(inter.guild_id, provider, key, model, by=inter.user.id)
        log.info("[byok] guild=%s key saved (%s), provider=%s, model=%s, by=%s",
                 inter.guild_id, mask(key), provider, model, inter.user.id)
        await inter.followup.send(
            f"Kaydedildi. Saglayici: {PROVIDER_LABELS[provider]}, anahtar: {mask(key)}, model: {model}. "
            "/ai artik bu sunucuda bu ayari kullanacak.", ephemeral=True)


class SettingsGroup(app_commands.Group):
    def __init__(self, svc):
        super().__init__(name="settings", description="Server AI settings (your own Gemini/Claude/ChatGPT key)")
        self.svc = svc

    def _guard(self, inter: discord.Interaction) -> str | None:
        if not inter.guild:
            return "Bu komut sadece sunucuda kullanilir."
        if not has_manage(inter.user):
            return "Bu komut icin 'Sunucuyu Yonet' yetkisi gerekir."
        return None

    @app_commands.command(name="key", description="Set the AI API key for this server (only you can see it)")
    async def key_cmd(self, inter: discord.Interaction):
        err = self._guard(inter)
        if err:
            await inter.response.send_message(err, ephemeral=True)
            return
        if not self.svc.store.enabled:
            await inter.response.send_message(
                "Kayit sistemi hazir degil: bot sahibi 'cryptography' paketini kurmali "
                "(python -m pip install cryptography) ve botu yeniden baslatmali.", ephemeral=True)
            return
        await inter.response.send_modal(KeyModal(self.svc))

    @app_commands.command(name="show", description="Show the server's AI settings (key is masked)")
    async def show_cmd(self, inter: discord.Interaction):
        err = self._guard(inter)
        if err:
            await inter.response.send_message(err, ephemeral=True)
            return
        info = self.svc.store.info(inter.guild_id)
        if not info:
            await inter.response.send_message(
                f"Bu sunucuda kendi anahtarin yok, bot varsayilani kullaniliyor "
                f"({PROVIDER_LABELS[self.svc.default_provider]}, {self.svc.default_model}).",
                ephemeral=True)
            return
        await inter.response.send_message(
            f"Saglayici: {PROVIDER_LABELS[info['provider']]}\n"
            f"Anahtar: {info['mask']}\nModel: {info['model']}\n"
            f"Son guncelleme: <t:{info['updated']}:f>", ephemeral=True)

    @app_commands.command(name="model", description="Change the model used with the server's own key")
    @app_commands.rename(ad="name")
    @app_commands.describe(ad="Example: gemini-2.5-flash, claude-opus-4-8, gpt-5.1")
    async def model(self, inter: discord.Interaction, ad: str):
        err = self._guard(inter)
        if err:
            await inter.response.send_message(err, ephemeral=True)
            return
        ad = ad.strip()
        if not MODEL_RE.fullmatch(ad):
            await inter.response.send_message("Model adi gecersiz. Ornek: claude-opus-4-8", ephemeral=True)
            return
        key, _, provider = self.svc.store.get(inter.guild_id)
        if not key:
            await inter.response.send_message("Once /settings key ile anahtarini tanimla.", ephemeral=True)
            return
        await inter.response.defer(ephemeral=True, thinking=True)
        ok, msg = await validate_key(provider, self.svc.build_for, ad, key)
        if not ok:
            await inter.followup.send(msg, ephemeral=True)
            return
        self.svc.store.set_model(inter.guild_id, ad)
        log.info("[byok] guild=%s model changed: %s, provider=%s, by=%s", inter.guild_id, ad, provider, inter.user.id)
        await inter.followup.send(f"Model guncellendi: {ad} ({PROVIDER_LABELS[provider]})", ephemeral=True)

    @app_commands.command(name="delete", description="Delete the server's own key (reverts to the bot default)")
    async def delete_cmd(self, inter: discord.Interaction):
        err = self._guard(inter)
        if err:
            await inter.response.send_message(err, ephemeral=True)
            return
        if self.svc.store.clear(inter.guild_id):
            log.info("[byok] guild=%s key deleted, by=%s", inter.guild_id, inter.user.id)
            await inter.response.send_message("Anahtar silindi. Bot varsayilani kullanilacak.", ephemeral=True)
        else:
            await inter.response.send_message("Silinecek bir anahtar yok.", ephemeral=True)


def setup(bot, guild_obj, build_for, provider_ready, default_provider: str, default_model: str):
    store = KeyStore()

    def default_model_for(provider: str) -> str:
        if provider == default_provider:
            return default_model
        if provider == "gemini":
            return os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
        if provider == "anthropic":
            return os.getenv("ANTHROPIC_MODEL", providers.DEFAULT_ANTHROPIC_MODEL)
        return os.getenv("OPENAI_MODEL", providers.DEFAULT_OPENAI_MODEL)

    svc = SimpleNamespace(store=store, build_for=build_for, provider_ready=provider_ready,
                          default_provider=default_provider, default_model=default_model,
                          default_model_for=default_model_for)
    bot.tree.add_command(SettingsGroup(svc), guild=guild_obj)
    return Resolver(store, build_for, provider_ready, default_provider, default_model)
