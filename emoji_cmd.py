"""
/emoji-ekle komutu: cihazından seçtiğin görselleri sunucuya özel emoji olarak ekler.

Kullanım: /emoji-ekle gorsel:<dosya seç> [isim:<ad>] [gorsel2..gorsel5:<dosya>]
  - Tek görselde 'isim' ile emoji adını belirleyebilirsin; boş bırakırsan dosya adı kullanılır.
  - Birden fazla görselde adlar dosya adından alınır.
  - Güvenlik: kullanıcının GERÇEK Discord yetkisine ('Emojileri ve Çıkartmaları Yönet') bakılır.
"""
import asyncio
import logging
import re
import unicodedata
from typing import Optional

import discord
from discord import app_commands

log = logging.getLogger("dj.emoji")

MAX_BYTES = 256 * 1024  # Discord emoji dosya sınırı: 256 KiB
ALLOWED_TYPES = {"image/png", "image/jpeg", "image/gif", "image/webp"}
ALLOWED_EXT = (".png", ".jpg", ".jpeg", ".gif", ".webp")
PERM_NAMES = ("manage_expressions", "manage_emojis_and_stickers", "manage_emojis")  # discord.py sürümüne göre

_TR = {0xE7: "c", 0x11F: "g", 0x131: "i", 0xF6: "o", 0x15F: "s", 0xFC: "u"}  # ç ğ ı ö ş ü


def has_emoji_perm(perms: discord.Permissions) -> bool:
    return bool(perms.administrator or any(getattr(perms, n, False) for n in PERM_NAMES))


def clean_emoji_name(raw: str, fallback: str = "emoji") -> str:
    """Emoji adı: sadece harf, rakam ve alt çizgi; 2-32 karakter."""
    s = str(raw or "").replace("\u0130", "i").replace("I", "\u0131").lower()
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c)).translate(_TR)
    s = re.sub(r"[\s\-.]+", "_", s)
    s = re.sub(r"[^a-z0-9_]", "", s).strip("_")[:32]
    return s if len(s) >= 2 else fallback


def unique_name(guild: discord.Guild, base: str, extra=()) -> str:
    """Sunucudaki (ve aynı istekte az önce seçilen 'extra') adlarla çakışmayan bir ad döndürür."""
    taken = {e.name.lower() for e in guild.emojis} | {str(x).lower() for x in extra}
    if base.lower() not in taken:
        return base
    for i in range(2, 100):
        suffix = f"_{i}"
        cand = base[:32 - len(suffix)] + suffix
        if cand.lower() not in taken:
            return cand
    return base


def is_animated(att: discord.Attachment) -> bool:
    return (att.content_type or "").split(";")[0] == "image/gif" or att.filename.lower().endswith(".gif")


def check_attachment(att: discord.Attachment) -> Optional[str]:
    ctype = (att.content_type or "").split(";")[0].lower()
    if ctype and ctype not in ALLOWED_TYPES:
        return "Sadece PNG, JPG, GIF veya WEBP görseller eklenebilir."
    if not ctype and not att.filename.lower().endswith(ALLOWED_EXT):
        return "Sadece PNG, JPG, GIF veya WEBP görseller eklenebilir."
    if att.size > MAX_BYTES:
        return f"Dosya çok büyük ({att.size // 1024} KB). Discord emoji sınırı 256 KB; görseli küçültüp tekrar dene."
    return None


def setup(bot, guild_obj) -> None:
    @bot.tree.command(name="emoji-ekle", description="Cihazından seçtiğin görselleri sunucuya emoji olarak ekle",
                      guild=guild_obj)
    @app_commands.guild_only()
    @app_commands.describe(
        gorsel="Emoji yapılacak görsel (PNG, JPG, GIF, WEBP; en fazla 256 KB)",
        isim="Emoji adı (sadece tek görselde; boşsa dosya adı kullanılır)",
        gorsel2="İsteğe bağlı: ikinci görsel",
        gorsel3="İsteğe bağlı: üçüncü görsel",
        gorsel4="İsteğe bağlı: dördüncü görsel",
        gorsel5="İsteğe bağlı: beşinci görsel",
    )
    async def emoji_ekle(
        inter: discord.Interaction,
        gorsel: discord.Attachment,
        isim: Optional[str] = None,
        gorsel2: Optional[discord.Attachment] = None,
        gorsel3: Optional[discord.Attachment] = None,
        gorsel4: Optional[discord.Attachment] = None,
        gorsel5: Optional[discord.Attachment] = None,
    ):
        guild = inter.guild
        if guild is None:
            await inter.response.send_message("Bu komut sadece sunucuda kullanılabilir.", ephemeral=True)
            return
        if not has_emoji_perm(inter.user.guild_permissions):
            await inter.response.send_message(
                "Bu komut için 'Emojileri ve Çıkartmaları Yönet' yetkin olmalı.", ephemeral=True)
            return
        if not has_emoji_perm(guild.me.guild_permissions):
            await inter.response.send_message(
                "Botun 'Emojileri ve Çıkartmaları Yönet' yetkisi yok. Bota bu yetkiyi ver.", ephemeral=True)
            return

        files = [a for a in (gorsel, gorsel2, gorsel3, gorsel4, gorsel5) if a is not None]
        await inter.response.defer(thinking=True)
        single_name = clean_emoji_name(isim) if (isim and len(files) == 1) else None
        reason = f"/emoji-ekle: {inter.user} ({inter.user.id})"
        lines, added = [], 0

        for att in files:
            err = check_attachment(att)
            if err:
                lines.append(f"❌ **{discord.utils.escape_markdown(att.filename)}**: {err}")
                continue
            animated = is_animated(att)
            used = sum(1 for e in guild.emojis if e.animated == animated)
            if used >= guild.emoji_limit:
                kind = "hareketli" if animated else "normal"
                lines.append(f"❌ **{discord.utils.escape_markdown(att.filename)}**: "
                             f"Sunucunun {kind} emoji limiti ({guild.emoji_limit}) dolu.")
                continue
            stem = att.filename.rsplit(".", 1)[0]
            name = unique_name(guild, single_name or clean_emoji_name(stem))
            try:
                data = await att.read()
                emoji = await guild.create_custom_emoji(name=name, image=data, reason=reason)
            except discord.Forbidden:
                lines.append(f"❌ **{name}**: Discord izin vermedi (botun yetkisi yetersiz).")
                continue
            except discord.HTTPException as e:
                log.warning("[emoji] could not add %r: %s", att.filename, e)
                lines.append(f"❌ **{name}**: Discord hatası: {str(e)[:150]}")
                continue
            except Exception:
                log.exception("[emoji] unexpected error for %r", att.filename)
                lines.append(f"❌ **{name}**: Beklenmeyen bir hata oluştu.")
                continue
            added += 1
            lines.append(f"✅ {emoji} `:{emoji.name}:` eklendi")
            await asyncio.sleep(0.5)  # Discord hız sınırına takılmamak için

        head = f"**{added}/{len(files)}** emoji eklendi."
        await inter.followup.send(head + "\n" + "\n".join(lines),
                                  allowed_mentions=discord.AllowedMentions.none())
