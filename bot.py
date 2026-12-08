"""
Discord yapay zeka botu: /ai komutu (Gemini ile arac cagirma) ve /ayarlar (sunucu basina kendi anahtar).

Muzik, web paneli ve ses altyapisi kaldirildi. Geriye sadece:
  - ai_agent.py : /ai komutu
  - byok.py     : /ayarlar komutlari (ai_agent icinden yuklenir)
"""
import asyncio
import logging
import os
from pathlib import Path

import discord
from discord.ext import commands
from dotenv import load_dotenv

import ai_agent
import emoji_cmd

# Ses kullanmiyoruz: PyNaCl uyarisini gosterme
discord.VoiceClient.warn_nacl = False

load_dotenv()
TOKEN = os.environ["DISCORD_TOKEN"]
BASE = Path(__file__).parent
log = logging.getLogger("dj")


def setup_logs() -> None:
    """Terminale ve bot.log dosyasina log yazar."""
    discord.utils.setup_logging(level=logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s", "%H:%M:%S")
    fh = logging.FileHandler(BASE / "bot.log", mode="w", encoding="utf-8")
    fh.setFormatter(fmt)
    logging.getLogger().addHandler(fh)


intents = discord.Intents.default()
intents.members = True  # uye adiyla arama icin (Developer Portal'da Server Members Intent de acik olmali)
# RAM tasarrufu: baslangicta tum uyeleri yukleme (uye aramasi API ile yapiliyor) ve mesaj onbellegini kapat.
bot = commands.Bot(command_prefix="!", intents=intents, chunk_guilds_at_startup=False, max_messages=None)

# Komutlar belirli bir sunucuya bagli degil (guild=None): global agaca kaydedilir.
# Sonra her sunucuya (bot eklenince ve acilista) ayri ayri kopyalanip senkronlanir -> komutlar aninda gorunur.
ai_agent.setup(bot, None)  # registers the /ai and /settings commands
emoji_cmd.setup(bot, None)  # registers the /emoji-ekle command

_startup_synced = False


async def sync_guild(guild: discord.Guild) -> None:
    """Mevcut komutlari verilen sunucuya kopyalayip Discord ile senkronlar."""
    try:
        bot.tree.copy_global_to(guild=guild)
        synced = await bot.tree.sync(guild=guild)
        log.info("[commands] guild=%s (%s) synced (%d): %s", guild.name, guild.id, len(synced),
                 ", ".join(sorted(c.name for c in synced)))
    except discord.Forbidden:
        log.warning("[commands] guild=%s (%s): no permission. The bot must be invited with the 'applications.commands' scope.",
                    guild.name, guild.id)
    except Exception:
        log.exception("[commands] Sync FAILED for guild=%s (%s)", guild.name, guild.id)


@bot.event
async def on_guild_join(guild: discord.Guild):
    log.info("[commands] Joined new guild: %s (%s)", guild.name, guild.id)
    await sync_guild(guild)


@bot.event
async def on_ready():
    global _startup_synced
    print(f"Bot ready: {bot.user}")
    if _startup_synced:  # yeniden baglanmalarda tekrar senkronlama
        return
    _startup_synced = True
    for g in list(bot.guilds):  # bot kapaliyken eklendigi sunucular dahil hepsi
        await sync_guild(g)
        await asyncio.sleep(1)  # Discord hiz sinirina takilmamak icin


if __name__ == "__main__":
    setup_logs()
    log.info("Log file: %s", BASE / "bot.log")
    bot.run(TOKEN, log_handler=None)