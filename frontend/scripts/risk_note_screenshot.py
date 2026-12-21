"""Risk notu kartının ekran görüntüleri (geliştirme aracı; gerçek OpenAI ÇAĞRILMAZ).

POST /loans/explain yanıtı TARAYICIDA Playwright route ile sahte/sabit bir yanıtla değiştirilir (mock yalnız bu
betikte; uygulama kodunda yok). Kredi: GET /loans/options'taki SENTETİK örnek kredi. Değerlendirme gerçek API'den.

Kullanım (önce API ve `npm run dev` çalışıyor olmalı):
    python frontend/scripts/risk_note_screenshot.py CIKTI_DIZINI [--adres http://localhost:5173]

Üretir: risk_note_verified.png (doğrulandı), risk_note_failed_stale.png (doğrulama başarısız + güncel değil).
Ayrıca 503'te kartın gizlendiğini ve konsol hatası olmadığını kontrol eder.
"""
import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

# Sahte notlar: metin sabit, sayılar gösterim amaçlı (gerçek bir LLM çıktısı değildir).
VERIFIED = {
    "metin": "Bu kredinin 36 ay içinde batma olasılığı %0,85. Bu oran, 2005–2012 kuşaklarının ilk 36 aydaki "
             "ortalamasının (%2,54) 0,3 katıdır. 36 ay içinde erken kapanış olasılığı %31,2. Model açısından, "
             "24. aydaki katkılara göre riski en çok azaltan etkenler Kredi skoru (740) ve Güncel LTV (78,4); "
             "riski en çok artıran etken Faiz farkı, kredi − piyasa (0,62).",
    "etkenler": [{"ozellik_kodu": "borrower_credit_score_at_origination", "yon": "azaltiyor"},
                 {"ozellik_kodu": "guncel_ltv", "yon": "azaltiyor"},
                 {"ozellik_kodu": "faiz_farki", "yon": "artiriyor"}],
    "dogrulama": {"sayilar_gecti": True, "etkenler_gecti": True, "kapsama": 3, "kiyas_gecti": True, "hatalar": []},
}
FAILED = {
    **VERIFIED,
    "dogrulama": {"sayilar_gecti": False, "etkenler_gecti": True, "kapsama": 3, "kiyas_gecti": False,
                  "hatalar": ["Doğrulanamayan sayı: %1,1",
                              "Cümle metinde birebir yok: Bu oran, 2005–2012 kuşaklarının ilk 36 aydaki "
                              "ortalamasının (%2,54) 0,3 katıdır."]},
}


def fulfill(body: dict, status: int = 200):
    return lambda route: route.fulfill(status=status, content_type="application/json", body=json.dumps(body))


def evaluate_example(page, address: str):
    page.goto(address + "/kredi", wait_until="networkidle")
    page.get_by_role("button", name="Örnek kredi ile doldur").click()
    page.get_by_role("button", name="Değerlendir").click()
    page.wait_for_selector(".risk-note", timeout=20_000)


def main():
    out = Path(sys.argv[1])
    address = sys.argv[sys.argv.index("--adres") + 1] if "--adres" in sys.argv else "http://localhost:5173"
    out.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(viewport={"width": 1280, "height": 900}, reduced_motion="reduce")
        page = context.new_page()
        page.on("console", lambda m: m.type == "error" and errors.append(m.text))
        page.on("pageerror", lambda e: errors.append(str(e)))

        # 1) doğrulandı
        page.route("**/loans/explain", fulfill(VERIFIED))
        evaluate_example(page, address)
        page.get_by_role("button", name="Risk notu oluştur").click()
        page.wait_for_selector(".risk-note-badge")
        page.locator(".risk-note").scroll_into_view_if_needed()
        page.locator(".risk-note").screenshot(path=str(out / "risk_note_verified.png"))
        print("kaydedildi: risk_note_verified.png")

        # 2) doğrulama başarısız + form değişti -> "güncel değil"
        page.unroute("**/loans/explain")
        page.route("**/loans/explain", fulfill(FAILED))
        page.get_by_role("button", name="Notu yeniden oluştur").click()
        page.wait_for_selector(".risk-note-badge-fail")
        page.locator("#alan-kredi_skoru").fill("700")
        page.locator(".risk-note-badge-fail summary").click()
        assert page.locator(".risk-note-stale").is_visible(), "güncel değil işareti görünmedi"
        page.locator(".risk-note").screenshot(path=str(out / "risk_note_failed_stale.png"))
        print("kaydedildi: risk_note_failed_stale.png")
        context.close()

        # 3) 503 (LLM yok) -> kart gizlenir
        context = browser.new_context(viewport={"width": 1280, "height": 900})
        page = context.new_page()
        page.route("**/loans/explain", fulfill({"detail": {"code": "llm_not_configured", "message": "yok"}}, 503))
        evaluate_example(page, address)
        page.get_by_role("button", name="Risk notu oluştur").click()
        page.wait_for_selector(".risk-note", state="detached", timeout=10_000)
        print("kontrol: 503 sonrası kart gizlendi")
        context.close()
        browser.close()

    # 503'ün kendisi tarayıcı konsoluna ağ hatası yazar; onun dışındakiler sorun
    real = [e for e in errors if "503" not in e]
    print("konsol hataları:", real or "yok")


if __name__ == "__main__":
    main()
