"""Kredi degerlendirme: gecerli kodlar, Turkce adlar, ham alan eslemesi ve uyari kurallari (saf mantik).

Kodlar egitimde gorulen kategorilerdir (models/lgbm.joblib); uygulama acilisinda modeldekiyle ayni
olduklari kontrol edilir. Modeller dondurulmus oldugu icin bu listeler degismez.
"""
from dataclasses import dataclass

KODLAR: dict[str, dict[str, str]] = {
    "kanal": {"R": "Perakende (banka)", "C": "Muhabir", "B": "Aracı (broker)"},
    "kredi_amaci": {"P": "Satın alma", "C": "Nakit çekerek yeniden finansman", "R": "Yeniden finansman",
                    "U": "Belirtilmemiş yeniden finansman"},
    "oturma_durumu": {"P": "Ana konut", "S": "İkinci konut", "I": "Yatırım"},
    "konut_tipi": {"SF": "Müstakil", "PU": "Planlı site (PUD)", "CO": "Kat mülkiyeti (condo)",
                   "MH": "Prefabrik", "CP": "Kooperatif"},
    "ilk_ev": {"Y": "Evet", "N": "Hayır", "U": "Bilinmiyor"},
    "mi_tipi": {"1": "Borçlu öder", "2": "Kredi veren öder", "yok": "Yok"},
}
EYALETLER = ["AK", "AL", "AR", "AZ", "CA", "CO", "CT", "DC", "DE", "FL", "GA", "GU", "HI", "IA", "ID", "IL",
             "IN", "KS", "KY", "LA", "MA", "MD", "ME", "MI", "MN", "MO", "MS", "MT", "NC", "ND", "NE", "NH",
             "NJ", "NM", "NV", "NY", "OH", "OK", "OR", "PA", "PR", "RI", "SC", "SD", "TN", "TX", "UT", "VA",
             "VI", "VT", "WA", "WI", "WV", "WY"]

# API alani -> modeldeki kategori sutunu (acilista model.kategoriler ile karsilastirilir)
KATEGORI_SUTUNU = {"kanal": "channel", "kredi_amaci": "loan_purpose", "oturma_durumu": "occupancy_status",
                   "konut_tipi": "property_type", "ilk_ev": "first_time_home_buyer_indicator",
                   "mi_tipi": "mortgage_insurance_type", "eyalet": "property_state"}

# Turkce okunabilir ozellik adlari (aciklama / etkenler)
OZELLIK_ADI = {
    "yas": "Kredi yaşı (ay)", "original_interest_rate": "Faiz oranı", "original_upb": "Kredi tutarı",
    "original_loan_term": "Vade (ay)", "original_loan_to_value_ratio_ltv": "LTV (başlangıç)",
    "original_combined_loan_to_value_ratio_cltv": "CLTV (başlangıç)", "number_of_borrowers": "Borçlu sayısı",
    "debt_to_income_dti": "Borç / gelir", "borrower_credit_score_at_origination": "Kredi skoru",
    "mortgage_insurance_percentage": "Mortgage sigortası (%)", "skor_min": "En düşük borçlu skoru",
    "issizlik_eyalet": "Eyalet işsizliği", "faiz_farki": "Faiz farkı (kredi − piyasa)",
    "guncel_ltv": "Güncel LTV", "issizlik_degisim": "İşsizlik değişimi (başlangıçtan beri)",
    "dti_eksik": "Borç/gelir eksik", "skor_eksik": "Kredi skoru eksik", "ortak_borclu_var": "Ortak borçlu var",
    "ortak_skor_eksik": "Ortak borçlu skoru eksik", "mi_eksik": "Sigorta bilgisi eksik", "channel": "Kanal",
    "first_time_home_buyer_indicator": "İlk ev alıcısı", "loan_purpose": "Kredi amacı",
    "property_type": "Konut tipi", "occupancy_status": "Oturma durumu", "property_state": "Eyalet",
    "mortgage_insurance_type": "Sigorta tipi",
}

# API alani -> egitim_aralik.ozellik (uyari icin %1/%99 karsilastirmasi)
ARALIK_ALANI = {
    "kredi_skoru": ("borrower_credit_score_at_origination", "Kredi skoru"),
    "faiz": ("original_interest_rate", "Faiz oranı"),
    "tutar": ("original_upb", "Kredi tutarı"),
    "vade": ("original_loan_term", "Vade"),
    "ltv": ("original_loan_to_value_ratio_ltv", "LTV"),
    "cltv": ("original_combined_loan_to_value_ratio_cltv", "CLTV"),
    "borc_gelir": ("debt_to_income_dti", "Borç / gelir"),
    "borclu_sayisi": ("number_of_borrowers", "Borçlu sayısı"),
    "mi_yuzdesi": ("mortgage_insurance_percentage", "Mortgage sigortası yüzdesi"),
}

UFUK, GECIS, ACIKLAMA_AYI, EN_ETKILI = 60, 12, 24, 8
OZET_AYLARI = (12, 36, 60)
EGITIM_DONEMI = ("2005-01", "2012-12")   # modelin gordugu kredilerin verilis donemi (egitim + test)
PROTOTIP_NOTU = "Bu bir araştırma prototipidir, kredi kararı değildir; model 2005–2012 kredileriyle eğitildi."
ACIKLAMA_BIRIMI = ("Katkılar batma sınıfının HAM skoru (softmax logit) cinsindendir, olasılık değildir; "
                   "pozitif değer riski artırır, negatif azaltır.")


def ham_alanlar(g: dict) -> dict:
    """API girdisi -> prepare_data / build_dataset'teki ham alan adlari (eksikleri_isle girdisi)."""
    return {
        "borrower_credit_score_at_origination": g["kredi_skoru"],
        "co_borrower_credit_score_at_origination": g.get("ortak_borclu_skoru"),
        "number_of_borrowers": g["borclu_sayisi"],
        "debt_to_income_dti": g.get("borc_gelir"),
        "original_loan_to_value_ratio_ltv": g["ltv"],
        "original_combined_loan_to_value_ratio_cltv": g.get("cltv"),
        "mortgage_insurance_percentage": g.get("mi_yuzdesi"),
        "first_time_home_buyer_indicator": g["ilk_ev"],
        "mortgage_insurance_type": None if g["mi_tipi"] == "yok" else g["mi_tipi"],
        "original_interest_rate": g["faiz"],
        "original_upb": g["tutar"],
        "original_loan_term": g["vade"],
        "channel": g["kanal"],
        "loan_purpose": g["kredi_amaci"],
        "property_type": g["konut_tipi"],
        "occupancy_status": g["oturma_durumu"],
        "property_state": g["eyalet"],
    }


@dataclass(frozen=True)
class Aralik:
    p01: float
    p99: float


def uyarilar(g: dict, araliklar: dict[str, Aralik], kombinasyonlar: set[tuple[str, str, str]]) -> list[str]:
    """Girdi egitim verisinin disindaysa ya da soklar uygulandiysa okunabilir uyarilar."""
    u: list[str] = []
    if g["ltv"] > 97:
        u.append(f"LTV %{g['ltv']:g}: Fannie Mae'nin standart üst sınırı (%97) aşılıyor; eğitimde bu "
                 "düzeyde çok az kredi var, tahmin güvenilmez olabilir.")
    for alan, (ozellik, ad) in ARALIK_ALANI.items():
        v, a = g.get(alan), araliklar.get(ozellik)
        if v is None or a is None or (alan == "ltv" and v > 97):
            continue
        if v < a.p01 or v > a.p99:
            u.append(f"{ad} ({v:g}) eğitimdeki kredilerin %98'inin bulunduğu aralığın dışında "
                     f"({a.p01:g} – {a.p99:g}); model bu bölgede az veri gördü.")
    if (g["konut_tipi"], g["oturma_durumu"], g["kredi_amaci"]) not in kombinasyonlar:
        u.append("Bu konut tipi × oturma durumu × kredi amacı kombinasyonu eğitimde 30'dan az kredide "
                 "görüldü; tahmin güvenilmez olabilir.")
    if g.get("borc_gelir") is None:
        u.append("Borç / gelir boş: model bunu 'eksik' olarak işler (eğitimde eksik DTI'lı kredilerin riski).")
    if g["ltv"] > 80 and g.get("mi_yuzdesi") is None:
        u.append("LTV %80'in üzerinde ama sigorta yüzdesi boş: model bunu 'sigorta bilgisi eksik' olarak işler.")
    soklar = [(g["issizlik_artis"], "işsizlik +{:g} puan"), (g["ev_fiyati_degisim"], "ev fiyatı {:g}%"),
              (g["faiz_degisim"], "faiz {:+g} puan")]
    uygulanan = [m.format(v) for v, m in soklar if v != 0]
    if uygulanan:
        u.append(f"Şok uygulandı ({', '.join(uygulanan)}): ilk {GECIS} ayda doğrusal, sonra sabit. "
                 "Bu bir 'ya olursa' varsayımıdır, tahmin değildir.")
    if not EGITIM_DONEMI[0] <= g["degerlendirme_ay"] <= EGITIM_DONEMI[1]:
        u.append(f"Değerlendirme ayı ({g['degerlendirme_ay']}) modelin gördüğü kredi dönemi (2005–2012) "
                 "dışında; makro koşullar o ayın seviyesinde sabit tutulur.")
    return u
