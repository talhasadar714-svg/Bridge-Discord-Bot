# Discord AI Asistan Botu

Discord'da `/ai` komutuyla doğal dilde sunucu yönetimi yapan yapay zeka botu.
Gemini, Claude (Anthropic) ve ChatGPT (OpenAI) destekler.

## Özellikler
- `/ai` ile kanal açma/silme, rol oluşturma/verme/alma/silme, duyuru gönderme, ban, atma, üye bilgisi, hava durumu (Open-Meteo, API anahtarı gerekmez).
- Yönetim işlemleri önce kullanıcının gerçek Discord yetkisini kontrol eder, sonra onay butonu gösterir.
- Üye adıyla, görünen adla, kullanıcı adıyla, etiketle veya ID ile bulunabilir.
- `/settings` ile her sunucu kendi API anahtarını tanımlayabilir (şifreli saklanır).
- Varsayılan sağlayıcı `.env` içindeki `AI_PROVIDER` ile seçilir: `gemini`, `anthropic`, `openai`.
- Çoklu dil: Kullanıcı hangi dilde yazarsa bot o dilde cevap verir (Türkçe, İngilizce, Almanca, Fransızca, İspanyolca, İtalyanca, Portekizce, Rusça, Arapça; diğer dillerde model kendi algılar).

## Kurulum
1. https://discord.com/developers/applications -> New Application -> Bot sekmesinden token al.
2. OAuth2 -> URL Generator: scope `bot` + `applications.commands`, gerekli izinler (Kanalları Yönet, Rolleri Yönet, Mesajları Yönet, Üyeleri At/Yasakla, Mesaj Gönder). Linkle botu sunucuna ekle.
3. Discord'da Gelişmiş -> Geliştirici Modu'nu aç, sunucuya sağ tık -> "Sunucu ID'sini kopyala".
4. Developer Portal -> Bot -> Privileged Gateway Intents -> "Server Members Intent" aç.
5. Terminalde:

   python -m venv .venv
   .venv\Scripts\activate        (Mac/Linux: source .venv/bin/activate)
   pip install -r requirements.txt
   copy .env.example .env        (Mac/Linux: cp)
   python bot.py

6. `.env` dosyasını doldur:
   - `DISCORD_TOKEN`, `GUILD_ID`
   - `AI_PROVIDER=gemini` (veya `anthropic`, `openai`)
   - Seçtiğin sağlayıcının anahtarı:
     - Gemini: `GEMINI_API_KEY`
     - Claude: `ANTHROPIC_API_KEY`
     - ChatGPT: `OPENAI_API_KEY`

## Sağlayıcı ayarları

### Gemini (varsayılan)
```
AI_PROVIDER=gemini
GEMINI_API_KEY=...
GEMINI_MODEL=gemini-3.8-flash
GEMINI_FALLBACK_MODELS=gemini-3.5-flash-lite,gemini-2.5-flash
```

### Claude
```
AI_PROVIDER=anthropic
ANTHROPIC_API_KEY=sk-ant-...
ANTHROPIC_MODEL=claude-opus-4-8
ANTHROPIC_FALLBACK_MODELS=claude-sonnet-4-6,claude-opus-4-5
```

### ChatGPT
```
AI_PROVIDER=openai
OPENAI_API_KEY=sk-...
OPENAI_MODEL=gpt-5.1
OPENAI_FALLBACK_MODELS=gpt-5-mini,gpt-4.1
```

`AI_PROVIDER` boşsa anahtarı bulunan ilk sağlayıcı seçilir (sıra: Gemini, Claude, ChatGPT).

## Komutlar
- `/ai <request> [member]` — Yapay zekaya doğal dille bir şey yaptır.
- `/settings key` — Sunucu için kendi Gemini/Claude/ChatGPT anahtarını gir. Modal'da:
  - API anahtarı
  - Sağlayıcı: `gemini`, `claude`, `chatgpt` (boşsa bot varsayılanı)
  - Model (boşsa varsayılan)
- `/settings show` — Kayıtlı sağlayıcı, maskeli anahtar ve model.
- `/settings model <name>` — Kayıtlı sağlayıcı için modeli değiştir.
- `/settings delete` — Sunucu anahtarını sil, bot varsayılanına dön.

## Model listeleme
Anahtarının erişebildiği modelleri görmek için:

```
python modeller.py             # Gemini
python modeller.py claude      # Claude
python modeller.py chatgpt     # ChatGPT
```

## Notlar
- Claude ve ChatGPT için resmi SDK kullanılır (`anthropic`, `openai`).
- BYOK kayıtlarında eski (sadece Gemini) kayıtlar otomatik Gemini sayılır.
- Sunucu anahtarı yoksa `.env` varsayılanı kullanılır.
- Tüm ayar mesajları sadece komutu yazana görünür (ephemeral).
