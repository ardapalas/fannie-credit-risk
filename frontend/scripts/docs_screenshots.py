"""README'deki ekran görüntüleri (docs/screenshots). Önce API ve `npm run dev` çalışıyor olmalı.

    python frontend/scripts/docs_screenshots.py                    # 5 sayfa; OpenAI çağrılmaz
    python frontend/scripts/docs_screenshots.py --llm              # soru-cevap + risk notu: yalnız maliyet tahmini
    python frontend/scripts/docs_screenshots.py --llm --run        # GERÇEK OpenAI (kullanıcı onayıyla)
    python frontend/scripts/docs_screenshots.py --llm --replay     # kayıtlı gerçek yanıtlarla yeniden çek, çağrı yok

Gerçek yanıtlar data/eval/docs_screenshots/ altına kaydedilir (git dışı); metinleri elle değiştirilmez.
Risk notundaki kredi SENTETİK "Orta risk" profilidir. --out DIZIN ve --cache DIZIN denemeler içindir.
"""
import argparse
import json
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
PAGES = {"genel-bakis": "/", "kusaklar": "/kusaklar", "eyalet-haritasi": "/harita", "senaryo-analizi": "/senaryo"}
QUESTION = "Test döneminde batma AUC'si en yüksek model hangisi?"   # AskPanel.tsx EXAMPLES ile aynı
VIEWPORT = {"width": 1280, "height": 900}
# Maliyet üst sınırı: /ask en çok 1 sınıflandırma + 4 tur, /loans/explain 1 çağrı; fiyat explain_eval.py ile aynı
MAX_CALLS, INPUT_TOKENS, OUTPUT_TOKENS = 6, 8_000, 1_850
PRICE_INPUT, PRICE_OUTPUT = 1.00, 5.00                               # USD / 1M token


def print_cost() -> None:
    usd = MAX_CALLS * (INPUT_TOKENS * PRICE_INPUT + OUTPUT_TOKENS * PRICE_OUTPUT) / 1e6
    print(f"en çok {MAX_CALLS} OpenAI çağrısı, çağrı başına ~{INPUT_TOKENS:,} girdi / ~{OUTPUT_TOKENS:,} çıktı tokenı "
          f"varsayımıyla tahmini üst sınır ${usd:.2f}")


def save_page(page, path: Path) -> None:
    """Tam sayfa: pencere sayfa boyuna getirilir, sabit "Soru sor" butonu içeriğin ortasında kalmaz."""
    height = page.evaluate("document.documentElement.scrollHeight")
    page.set_viewport_size({"width": VIEWPORT["width"], "height": height})
    page.wait_for_timeout(600)
    page.screenshot(path=str(path))
    page.set_viewport_size(VIEWPORT)
    print("kaydedildi:", path.name)


def evaluate_sample(page, address: str) -> None:
    page.goto(address + "/kredi", wait_until="networkidle")
    page.get_by_role("button", name="Orta risk").click()
    page.get_by_role("button", name="Değerlendir", exact=True).click()
    page.wait_for_selector(".recharts-surface", timeout=20_000)
    page.wait_for_timeout(400)


def capture_pages(page, address: str, out: Path) -> None:
    for name, path in PAGES.items():
        page.goto(address + path, wait_until="networkidle")
        page.wait_for_selector(".recharts-surface, .harita-kap svg, table", timeout=15_000)
        page.wait_for_timeout(400)
        if name == "genel-bakis":                                   # yalnız ilk ekran (hero)
            page.screenshot(path=str(out / f"{name}.png"))
            print("kaydedildi:", f"{name}.png")
        else:
            save_page(page, out / f"{name}.png")
    evaluate_sample(page, address)
    save_page(page, out / "kredi-degerlendirme.png")


def click_and_wait(page, url: str, button: str, cache: Path, replay: bool) -> dict:
    """Butona basar. replay: kayıtlı yanıt; değilse gerçek çağrı ve yanıtın kaydı."""
    if replay:
        body = cache.read_text(encoding="utf-8")
        page.route(url, lambda r: r.fulfill(status=200, content_type="application/json", body=body))
    with page.expect_response(url, timeout=120_000) as info:
        page.get_by_role("button", name=button).click()
    if info.value.status != 200:
        raise SystemExit(f"{url}: HTTP {info.value.status}")
    body = info.value.json()
    if not replay:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(body, ensure_ascii=False, indent=1), encoding="utf-8")
    return body


def capture_llm(page, address: str, out: Path, cache: Path, replay: bool) -> None:
    page.goto(address + "/", wait_until="networkidle")
    page.wait_for_timeout(800)
    page.get_by_role("button", name="Soru sor").click()
    print(json.dumps(click_and_wait(page, "**/ask", QUESTION, cache / "ask.json", replay), ensure_ascii=False)[:1500])
    page.wait_for_timeout(600)
    page.screenshot(path=str(out / "soru-cevap.png"))
    print("kaydedildi: soru-cevap.png")

    evaluate_sample(page, address)
    note = click_and_wait(page, "**/loans/explain", "Risk notu oluştur", cache / "explain.json", replay)
    print(json.dumps(note, ensure_ascii=False)[:2500])
    page.wait_for_selector(".risk-note-badge")
    page.add_style_tag(content=".ask-button { display: none !important }")
    page.locator(".risk-note").screenshot(path=str(out / "risk-notu.png"))
    print("kaydedildi: risk-notu.png")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--llm", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--replay", action="store_true")
    ap.add_argument("--address", default="http://localhost:5173")
    ap.add_argument("--out", type=Path, default=ROOT / "docs" / "screenshots")
    ap.add_argument("--cache", type=Path, default=ROOT / "data" / "eval" / "docs_screenshots")
    a = ap.parse_args()
    if a.llm and not a.replay:
        print_cost()
        if not a.run:
            return
    a.out.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_context(viewport=VIEWPORT, reduced_motion="reduce", locale="tr-TR").new_page()
        page.on("console", lambda m: m.type == "error" and errors.append(m.text))
        page.on("pageerror", lambda e: errors.append(str(e)))
        if a.llm:
            capture_llm(page, a.address, a.out, a.cache, a.replay)
        else:
            capture_pages(page, a.address, a.out)
        browser.close()
    print("konsol hataları:", errors or "yok")


if __name__ == "__main__":
    main()
