"""Kullanicinin mesaj dilini algilar ve sabit bot metinlerini o dile cevirir.

Desteklenen diller: Turkce, Ingilizce, Almanca, Fransizca, Ispanyolca,
Italyanca, Portekizce, Rusca, Arapca. Diger dillerde varsayilan Ingilizce kullanilir;
model cevaplari ise zaten her dilde uretilir (ai_agent.SYSTEM dil kurali).
"""
import re

DEFAULT = "tr"

# Dile ozgu sik kelimeler (kucuk harf, aksansiz karsiliklar dahil)
_MARKERS = {
    "tr": {"merhaba", "selam", "nasilsin", "nasil", "nedir", "ne", "bir", "kanal", "lutfen",
           "tesekkur", "tesekkurler", "evet", "hayir", "istiyorum", "ac", "kapat", "sil",
           "rol", "ver", "uye", "sunucu", "yardim", "gunaydin", "iyi", "geceler", "tamam"},
    "en": {"hello", "hi", "hey", "please", "thanks", "thank", "yes", "no", "what", "how",
           "the", "and", "you", "your", "channel", "role", "server", "member", "delete",
           "create", "kick", "ban", "help", "good", "morning", "night", "want", "need"},
    "de": {"hallo", "danke", "bitte", "ja", "nein", "was", "wie", "und", "der", "die",
           "das", "ich", "nicht", "kanal", "rolle", "server", "hilfe", "guten", "morgen"},
    "fr": {"bonjour", "salut", "merci", "oui", "non", "quoi", "comment", "et", "le", "la",
           "les", "je", "vous", "canal", "role", "serveur", "aide", "bon", "soir"},
    "es": {"hola", "gracias", "por", "favor", "si", "no", "que", "como", "y", "el", "la",
           "los", "las", "yo", "tu", "canal", "rol", "servidor", "ayuda", "buenos", "dias"},
    "it": {"ciao", "grazie", "per", "favore", "si", "no", "che", "come", "e", "il", "la",
           "lo", "gli", "io", "tu", "canale", "ruolo", "server", "aiuto", "buongiorno"},
    "pt": {"ola", "obrigado", "obrigada", "por", "favor", "sim", "nao", "que", "como", "e",
           "o", "a", "os", "as", "eu", "voce", "canal", "cargo", "servidor", "ajuda", "bom"},
    "ru": {"привет", "здравствуйте", "спасибо", "да", "нет", "что", "как", "и", "я", "ты",
           "канал", "роль", "сервер", "помощь", "доброе", "утро", "пожалуйста"},
    "ar": {"مرحبا", "السلام", "شكرا", "نعم", "لا", "ماذا", "كيف", "و", "انا", "قناة",
           "دور", "خادم", "مساعدة", "صباح", "الخير", "من", "فضلك"},
}

_WORD_RE = re.compile(r"[^\W\d_]+", re.UNICODE)


def detect(text: str, fallback: str = DEFAULT) -> str:
    """Metnin dilini dondurur. Kisa/belirsiz metinlerde fallback."""
    words = [w.lower() for w in _WORD_RE.findall(str(text or ""))]
    if not words:
        return fallback
    scores = {lang: 0 for lang in _MARKERS}
    for w in words:
        for lang, vocab in _MARKERS.items():
            if w in vocab:
                scores[lang] += 1
    best = max(scores, key=scores.get)
    if scores[best] == 0:
        # Latin alfabesi disinda bir yaziysa ve isaret bulunamadiysa basit sezgisel kontrol.
        if any("\u0400" <= ch <= "\u04ff" for ch in text):
            return "ru"
        if any("\u0600" <= ch <= "\u06ff" for ch in text):
            return "ar"
        return fallback
    # Turkce'ye ozgu karakterler varsa ve skorlar yakinssa Turkce'yi one al.
    if any(ch in text for ch in "çğıöşüÇĞİÖŞ") and scores["tr"] >= scores[best] - 1:
        return "tr"
    return best


# Kullanicinin diliyle gosterilen sabit metinler.
_TEXTS = {
    "tr": {
        "no_tool": "Araç çağrılmadı: hiçbir işlem yapılmadı.",
        "no_response": "Cevap alınamadı (model boş döndü).",
        "too_many_steps": "Bu istek çok fazla adım gerektirdi. Daha basit yazar mısın?",
        "timeout": "AI zamanında cevap vermedi. Biraz sonra tekrar dene.",
        "error": "Bir hata oluştu. Ayrıntı terminaldeki [ai] loglarında.",
        "rate": "Çok hızlı. {sec} saniye bekle.",
        "hour_limit": "Saatlik AI limitine ({limit}) ulaştın. Biraz sonra tekrar dene.",
        "done": "Tamam.",
        "confirm": "Şu işlemler için onayın gerekiyor:",
        "failed": "AI isteği başarısız",
    },
    "en": {
        "no_tool": "No tool was called: nothing was done.",
        "no_response": "No response received (the model returned empty).",
        "too_many_steps": "This request required too many steps. Could you make it simpler?",
        "timeout": "The AI did not respond in time. Please try again later.",
        "error": "An error occurred. Details are in the terminal [ai] logs.",
        "rate": "Too fast. Please wait {sec} seconds.",
        "hour_limit": "You reached the hourly AI limit ({limit}). Please try again later.",
        "done": "Done.",
        "confirm": "The following actions need your approval:",
        "failed": "AI request failed",
    },
    "de": {
        "no_tool": "Kein Tool wurde aufgerufen: Es wurde nichts ausgefuehrt.",
        "no_response": "Keine Antwort erhalten (das Modell war leer).",
        "too_many_steps": "Diese Anfrage brauchte zu viele Schritte. Kannst du sie einfacher formulieren?",
        "timeout": "Die KI hat nicht rechtzeitig geantwortet. Bitte spaeter erneut versuchen.",
        "error": "Ein Fehler ist aufgetreten. Details stehen in den Terminal-[ai]-Logs.",
        "rate": "Zu schnell. Bitte warte {sec} Sekunden.",
        "hour_limit": "Du hast das stuendliche KI-Limit ({limit}) erreicht. Bitte spaeter erneut versuchen.",
        "done": "Erledigt.",
        "confirm": "Folgende Aktionen benoetigen deine Bestaetigung:",
        "failed": "KI-Anfrage fehlgeschlagen",
    },
    "fr": {
        "no_tool": "Aucun outil n'a ete appele : rien n'a ete fait.",
        "no_response": "Aucune reponse recue (le modele a renvoye vide).",
        "too_many_steps": "Cette demande necessite trop d'etapes. Peux-tu la simplifier ?",
        "timeout": "L'IA n'a pas repondu a temps. Reessaie plus tard.",
        "error": "Une erreur est survenue. Details dans les logs [ai] du terminal.",
        "rate": "Trop rapide. Attends {sec} secondes.",
        "hour_limit": "Tu as atteint la limite horaire d'IA ({limit}). Reessaie plus tard.",
        "done": "Termine.",
        "confirm": "Les actions suivantes necessitent ton approbation :",
        "failed": "Echec de la requete IA",
    },
    "es": {
        "no_tool": "No se llamo a ninguna herramienta: no se hizo nada.",
        "no_response": "No se recibio respuesta (el modelo devolvio vacio).",
        "too_many_steps": "Esta solicitud requirio demasiados pasos. Puedes simplificarla?",
        "timeout": "La IA no respondio a tiempo. Intentalo de nuevo mas tarde.",
        "error": "Ocurrio un error. Detalles en los registros [ai] de la terminal.",
        "rate": "Demasiado rapido. Espera {sec} segundos.",
        "hour_limit": "Alcanzaste el limite de IA por hora ({limit}). Intentalo mas tarde.",
        "done": "Hecho.",
        "confirm": "Las siguientes acciones necesitan tu aprobacion:",
        "failed": "La solicitud de IA fallo",
    },
    "it": {
        "no_tool": "Nessuno strumento chiamato: non e stato fatto nulla.",
        "no_response": "Nessuna risposta ricevuta (il modello ha restituito vuoto).",
        "too_many_steps": "Questa richiesta ha richiesto troppi passaggi. Puoi semplificarla?",
        "timeout": "L'IA non ha risposto in tempo. Riprova piu tardi.",
        "error": "Si e verificato un errore. Dettagli nei log [ai] del terminale.",
        "rate": "Troppo veloce. Attendi {sec} secondi.",
        "hour_limit": "Hai raggiunto il limite orario IA ({limit}). Riprova piu tardi.",
        "done": "Fatto.",
        "confirm": "Le seguenti azioni richiedono la tua approvazione:",
        "failed": "Richiesta IA non riuscita",
    },
    "pt": {
        "no_tool": "Nenhuma ferramenta foi chamada: nada foi feito.",
        "no_response": "Nenhuma resposta recebida (o modelo retornou vazio).",
        "too_many_steps": "Este pedido exigiu muitos passos. Podes simplificar?",
        "timeout": "A IA nao respondeu a tempo. Tenta novamente mais tarde.",
        "error": "Ocorreu um erro. Detalhes nos logs [ai] do terminal.",
        "rate": "Muito rapido. Espera {sec} segundos.",
        "hour_limit": "Atingiste o limite horario de IA ({limit}). Tenta mais tarde.",
        "done": "Feito.",
        "confirm": "As seguintes acoes precisam da tua aprovacao:",
        "failed": "O pedido de IA falhou",
    },
    "ru": {
        "no_tool": "Инструмент не был вызван: ничего не сделано.",
        "no_response": "Ответ не получен (модель вернула пусто).",
        "too_many_steps": "Запрос потребовал слишком много шагов. Можно проще?",
        "timeout": "ИИ не ответил вовремя. Попробуй позже.",
        "error": "Произошла ошибка. Подробности в логах [ai] в терминале.",
        "rate": "Слишком быстро. Подожди {sec} сек.",
        "hour_limit": "Достигнут часовой лимит ИИ ({limit}). Попробуй позже.",
        "done": "Готово.",
        "confirm": "Следующие действия требуют твоего подтверждения:",
        "failed": "Запрос к ИИ не удался",
    },
    "ar": {
        "no_tool": "لم يتم استدعاء أي أداة: لم يتم تنفيذ أي شيء.",
        "no_response": "لم يتم تلقي رد (أعاد النموذج فارغًا).",
        "too_many_steps": "تطلب هذا الطلب خطوات كثيرة جدًا. هل يمكنك تبسيطه؟",
        "timeout": "لم يستجب الذكاء الاصطناعي في الوقت المحدد. حاول مرة أخرى لاحقًا.",
        "error": "حدث خطأ. التفاصيل في سجلات [ai] في الطرفية.",
        "rate": "سريع جدًا. انتظر {sec} ثانية.",
        "hour_limit": "لقد وصلت إلى الحد الساعي للذكاء الاصطناعي ({limit}). حاول لاحقًا.",
        "done": "تم.",
        "confirm": "الإجراءات التالية تحتاج إلى موافقتك:",
        "failed": "فشل طلب الذكاء الاصطناعي",
    },
}


def t(lang: str, key: str, **kwargs) -> str:
    """Anahtari verilen dile cevirir; dil yoksa Ingilizce, o da yoksa Turkce."""
    table = _TEXTS.get(lang) or _TEXTS["en"]
    text = table.get(key) or _TEXTS["en"].get(key) or _TEXTS[DEFAULT].get(key, key)
    return text.format(**kwargs) if kwargs else text
