"""LLM hataları: tüm LLM özellikleri (POST /ask, POST /loans/explain) ortak kullanır. Bağımlılıksız.

integration/llm/client.py OpenAI SDK hatalarını bu türlere çevirir; rest katmanı status + code ile
HTTP hatasına çevirir (arayüzde başlık özelliğe göre, gövde metni buradaki mesaj).
"""


class LlmError(Exception):
    """LLM'e ulaşılamadığında veya kullanılabilir cevap dönmediğinde."""
    status = 503
    code = "llm_error"
    message = "Yapay zekâ (LLM) servisi şu an kullanılamıyor."


class LlmNotConfigured(LlmError):
    code = "llm_not_configured"
    message = "Sunucuda OPENAI_API_KEY tanımlı olmadığı için yapay zekâ (LLM) özellikleri çalışmıyor."


class LlmAuthFailed(LlmError):
    code = "llm_auth_failed"
    message = "OpenAI, sunucudaki OPENAI_API_KEY anahtarını kabul etmedi."


class LlmUnreachable(LlmError):
    code = "llm_unreachable"
    message = "Yapay zekâ servisine (OpenAI) ulaşılamıyor; bağlantıyı kontrol edip tekrar deneyin."


class LlmRateLimited(LlmError):
    status = 429
    code = "llm_rate_limited"
    message = "Çok fazla istek gönderildi; biraz bekleyip tekrar deneyin."


class LlmNoAnswer(LlmError):
    """Model cevap vermeyi reddetti veya cevap yarım kaldı (ör. çıktı sınırı)."""
    status = 502
    code = "llm_no_answer"
    message = "Yapay zekâ servisi kullanılabilir bir cevap vermedi; tekrar deneyin."
