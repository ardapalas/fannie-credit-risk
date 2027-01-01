"""LLM'in yazdığı metni verilen sayılara ve etkenlere karşı doğrular. Saf mantık, bağımlılıksız.

Genel amaçlı: risk notu (POST /loans/explain) ve değerlendirme betiği kullanır; ileride Sor da kullanabilir.

Sayı kontrolü
- İzin verilen sayılar, LLM'e verilen BİÇİMLENDİRİLMİŞ metinlerden aynı ayıklayıcıyla çıkarılır
  (allowed_numbers); böylece iki taraf aynı kurallarla okunur.
- Türkçe biçim: ondalık virgül (6,8), binlik nokta (250.000) veya boşluk (250 000). İngilizce yazım
  (6.8, 250,000) da okunur; belirsiz yazımlarda ("6.875", "250,000") iki yorum da aday olur.
- Yüzde: sayının hemen önünde/arkasında % veya önünde "yüzde" varsa yüzde sayılır. İki tarafın yüzde
  işareti aynıysa değerler doğrudan, farklıysa YALNIZ ×100 eşdeğerliğiyle karşılaştırılır (%6,8 <-> 0,068;
  düz "3", "%2,9"u karşılamaz).
- "bin" / "milyon" çarpanı: "250 bin" = 250.000 (tolerans da çarpılır).
- Yuvarlama: metinde d ondalık yazılmışsa ±0,5·10^-d tolerans ("%7" 6,8'i karşılar, "%6,83" 6,8'i
  karşılamaz: verilmeyen hassasiyet uydurmadır).
- İşaret karşılaştırılmaz (mutlak değer): "%10 düşüş" ile "-10" aynı büyüklüktür; yön kelimeleri
  sayı kontrolünün işi değildir.

Etken kontrolü
- Her iddia (kod, yön) verilen ilk k etken içinde olmalı ve yönü katkının işaretiyle aynı olmalı.
- Kapsama: ilk n (varsayılan 3) etkenden kaçının iddialarda anıldığı.
- factors_from_text: serbest metinden iddia çıkaran SEZGİSEL eşleştirici (ad + aynı cümlede yön kelimesi).
  Kendisi de hata yapabilir; doğruluğu değerlendirme betiğinde elle etiketlenmiş örnekle ölçülür.
"""
import re
from dataclasses import dataclass, field
from typing import Iterable, Literal

Direction = Literal["artiriyor", "azaltiyor"]
INCREASES: Direction = "artiriyor"
DECREASES: Direction = "azaltiyor"

_SPACES = "   "          # normal, bölünmez ve dar bölünmez boşluk (binlik ayırıcı olabilir)

# Rakamla başlayıp rakamla biten belirteç. Binlik gruplu yazım önce denenir. Harf/rakam/ayırıcıdan
# hemen sonra başlamaz ("2005Q1" -> sadece 2005; "1,5" içindeki "5" ayrı sayılmaz).
_NUMBER_RE = re.compile(
    rf"(?<![\w.,])(\d{{1,3}}(?:[.,{_SPACES}]\d{{3}})+(?:[.,]\d+)?(?!\d)|\d+(?:[.,]\d+)?)(?![\d])")
_PERCENT_WORD_RE = re.compile(r"yüzde\s*$", re.IGNORECASE)
_MULTIPLIER_RE = re.compile(r"\s*(bin|milyon)(?!\w)|\s*(?=binde|bininci)")   # 'binde' çarpan değil
_MULTIPLIER = {"bin": 3, "milyon": 6}


@dataclass(frozen=True)
class NumberMention:
    text: str                                    # metinde yazıldığı gibi (yüzde işaretiyle)
    candidates: tuple[tuple[float, int], ...]    # olası (değer, ondalık sayısı) yorumları
    percent: bool


@dataclass(frozen=True)
class NumberCheck:
    total: int
    matched: int
    unmatched: tuple[str, ...]

    @property
    def passed(self) -> bool:
        return not self.unmatched


@dataclass(frozen=True)
class Factor:
    """Modelin verdiği etken: kod, Türkçe ad ve katkı (pozitif: riski artırır)."""
    code: str
    name: str
    contribution: float

    @property
    def direction(self) -> Direction | None:
        if self.contribution > 0:
            return INCREASES
        if self.contribution < 0:
            return DECREASES
        return None


@dataclass(frozen=True)
class FactorClaim:
    """Metnin (veya LLM'in yapılandırılmış çıktısının) bir etken hakkındaki iddiası."""
    code: str
    direction: Direction


@dataclass(frozen=True)
class FactorCheck:
    total: int                  # farklı etken iddiası sayısı
    correct: int                # ilk k içinde ve yönü doğru
    errors: tuple[str, ...]

    @property
    def passed(self) -> bool:
        return not self.errors


@dataclass(frozen=True)
class VerificationResult:
    numbers: NumberCheck
    factors: FactorCheck
    coverage: int               # ilk n etkenden anılan sayısı
    coverage_of: int            # n
    errors: tuple[str, ...] = field(default=())
    missing_phrases: tuple[str, ...] = field(default=())   # birebir geçmesi gerekip geçmeyen cümleler

    @property
    def phrases_passed(self) -> bool:
        return not self.missing_phrases

    @property
    def passed(self) -> bool:
        return self.numbers.passed and self.factors.passed and self.phrases_passed


# --- sayılar ------------------------------------------------------------------------------------

def _decimal(int_part: str, frac: str) -> tuple[float, int]:
    return float(f"{int_part}.{frac}"), len(frac)


def _candidates(token: str) -> tuple[tuple[float, int], ...]:
    """Bir sayı belirtecinin olası yorumları: (değer, metinde yazılan ondalık sayısı)."""
    s = "".join(ch for ch in token if ch not in _SPACES)    # boşluk yalnız binlik ayırıcı olabilir
    if "." in s and "," in s:                               # sondaki ayırıcı ondalıktır
        dec = "," if s.rfind(",") > s.rfind(".") else "."
        thousands = "." if dec == "," else ","
        int_part, frac = s.replace(thousands, "").split(dec)
        return (_decimal(int_part, frac),)
    for sep in (",", "."):
        if sep in s:
            parts = s.split(sep)
            if len(parts) > 2:                              # 1.234.567: binlik
                return ((float("".join(parts)), 0),)
            int_part, frac = parts
            if len(frac) == 3 and len(int_part) <= 3:       # 6.875 / 250,000: belirsiz, iki yorum
                return ((float(int_part + frac), 0), _decimal(int_part, frac))
            return (_decimal(int_part, frac),)
    return ((float(s), 0),)


def _is_percent(text: str, start: int, end: int) -> bool:
    before, after = text[max(0, start - 2):start], text[end:end + 2]
    return "%" in before or after.lstrip(_SPACES).startswith("%") or bool(_PERCENT_WORD_RE.search(text[:start]))


def extract_numbers(text: str) -> list[NumberMention]:
    """Metindeki sayılar (sırayla). Ör. 'Batma olasılığı %6,8, ortalamanın 2,3 katı' -> 6,8 (yüzde), 2,3."""
    out = []
    for m in _NUMBER_RE.finditer(text):
        pct = _is_percent(text, m.start(), m.end())
        shown, candidates = m.group(1), _candidates(m.group(1))
        mult = _MULTIPLIER_RE.match(text, m.end())
        if mult and mult.group(1):          # 250 bin -> (250000, -3): tolerans 0,5·10^3
            e = _MULTIPLIER[mult.group(1)]
            candidates = tuple((v * 10 ** e, d - e) for v, d in candidates)
            shown += " " + mult.group(1)
        if pct:
            shown = ("%" + shown) if "%" in text[max(0, m.start() - 2):m.start()] else (shown + "%")
        out.append(NumberMention(shown, candidates, pct))
    return out


def allowed_numbers(texts: Iterable[str]) -> list[NumberMention]:
    """LLM'e verilen biçimlendirilmiş metinlerdeki sayılar: metinde geçebilecek sayıların listesi."""
    return [n for t in texts for n in extract_numbers(t)]


def _close(value: float, decimals: int, target: float, scale: float = 1.0) -> bool:
    """value (metinde decimals ondalıkla yazılmış), target'ın yuvarlanmış hali olabilir mi?"""
    return abs(abs(value) - abs(target)) <= scale * 0.5 * 10 ** -decimals + 1e-9


def _matches(mention: NumberMention, allowed: NumberMention) -> bool:
    for value, decimals in mention.candidates:
        for target, _ in allowed.candidates:
            if mention.percent == allowed.percent:
                if _close(value, decimals, target):
                    return True
            elif mention.percent:
                if _close(value, decimals, target * 100):
                    return True         # metin %6,8 ; verilen 0,068
            elif _close(value * 100, decimals, target, scale=100):
                return True             # metin 0,068 ; verilen %6,8
    return False


def check_numbers(text: str, allowed: list[NumberMention]) -> NumberCheck:
    mentions = extract_numbers(text)
    unmatched = tuple(m.text for m in mentions if not any(_matches(m, a) for a in allowed))
    return NumberCheck(total=len(mentions), matched=len(mentions) - len(unmatched), unmatched=unmatched)


# --- etkenler -----------------------------------------------------------------------------------

def check_factors(claims: Iterable[FactorClaim], top: list[Factor], k: int) -> FactorCheck:
    """Her iddia ilk k etken içinde mi ve yönü katkının işaretiyle aynı mı? Aynı etken bir kez sayılır;
    aynı etkene iki farklı yön verilmişse çelişki hatasıdır."""
    allowed = {f.code: f for f in top[:k]}
    by_code: dict[str, set[str]] = {}
    for c in claims:
        by_code.setdefault(c.code, set()).add(c.direction)
    errors, correct = [], 0
    for code, directions in by_code.items():
        factor = allowed.get(code)
        if factor is None:
            errors.append(f"İlk {k} etken dışında: {code}")
        elif len(directions) > 1:
            errors.append(f"Çelişkili yön: {factor.name}")
        elif factor.direction not in directions:
            said = next(iter(directions))
            errors.append(f"Yön hatası: {factor.name} (model: {_tr(factor.direction)}, metin: {_tr(said)})")
        else:
            correct += 1
    return FactorCheck(total=len(by_code), correct=correct, errors=tuple(errors))


def _tr(direction: str | None) -> str:
    return {INCREASES: "artırıyor", DECREASES: "azaltıyor"}.get(direction, "etkisiz")


def coverage(claims: Iterable[FactorClaim], top: list[Factor], n: int = 3) -> int:
    """İlk n etkenden kaçı iddialarda anılmış (yönden bağımsız)."""
    said = {c.code for c in claims}
    return sum(f.code in said for f in top[:n])


def contains_phrase(text: str, phrase: str) -> bool:
    """Cümle metinde BİREBİR geçiyor mu. Yalnız boşluk farkı (satır sonu, çift boşluk, NBSP) ve cümle sonundaki
    nokta tolere edilir; harf, sayı, tire ve noktalama aynı olmalı."""
    def norm(t: str) -> str:
        return " ".join(t.split())
    return norm(phrase).rstrip(".") in norm(text)


def verify(text: str, claims: list[FactorClaim], allowed: list[NumberMention], top: list[Factor],
           k: int, coverage_n: int = 3, required_phrases: tuple[str, ...] = ()) -> VerificationResult:
    numbers = check_numbers(text, allowed)
    factors = check_factors(claims, top, k)
    missing = tuple(p for p in required_phrases if not contains_phrase(text, p))
    errors = (tuple(f"Doğrulanamayan sayı: {u}" for u in numbers.unmatched) + factors.errors
              + tuple(f"Cümle metinde birebir yok: {p}" for p in missing))
    return VerificationResult(numbers, factors, coverage(claims, top, coverage_n), min(coverage_n, len(top)), errors,
                              missing)


# --- serbest metinden etken çıkarma (sezgisel) --------------------------------------------------

_INCREASE_WORDS = ("artır", "artıran", "yükselt", "yükselten")
_DECREASE_WORDS = ("azalt", "azaltan", "düşür", "düşüren", "hafiflet")
_DIRECTION_RE = re.compile("|".join(sorted((re.escape(w) for w in _INCREASE_WORDS + _DECREASE_WORDS),
                                           key=len, reverse=True)))
# Cümle sonu: . ! ? ; (rakamdan sonraki nokta sıra sayısıdır: "24. ay")
_SENTENCE_RE = re.compile(r"(?<!\d)[.!?;](?=\s|$)|\n")


def _lower_tr(text: str) -> str:
    return text.replace("I", "ı").replace("İ", "i").lower()


def _short_name(name: str) -> str:
    """'Faiz farkı (kredi − piyasa)' -> 'faiz farkı' (parantezli açıklama metinde genelde yazılmaz)."""
    return _lower_tr(re.sub(r"\s*\(.*?\)", "", name)).strip()


def _direction_of(word: str) -> Direction:
    return INCREASES if any(word.startswith(w) for w in _INCREASE_WORDS) else DECREASES


# 'artıran etken(ler) [ise] A ve B': sıfat biçimi, araya başka söz girmeden adın ÖNÜNDE -> sonraki adları niteler
_PARTICIPLE_RE = re.compile(r"artıran|yükselten|azaltan|düşüren|hafifleten")
_LEADS_NAME_RE = re.compile(r"(\s+etken\w*(\s+(ise|de|da|olarak|sırasıyla|şunlar\w*))*\s*[:,]?)?\s*")
# 'artıran etkenler arasında A': yalnız önünde yönsüz ad yoksa ('A, artıran etkenler arasında' geriye bakar)
_LEADS_AMONG_RE = re.compile(r"\s+etken\w*\s+arasında(\s+(ise|da))?\s*[:,]?\s*")
_BOTH_WAYS_RE = re.compile(r"(veya|ya da|ve)\s*$")          # 'artıran veya azaltan etkenler': yön bildirmez


def factors_from_text(text: str, names: dict[str, str]) -> list[FactorClaim]:
    """Serbest metinden (kod, yön) iddiaları. names: TÜM bilinen etken kodları -> Türkçe ad (ilk k dışı
    etkenler de yakalansın diye). Kural: her cümlede adları uzundan kısaya bulur (bulunan yer maskelenir:
    'Güncel LTV' içindeki 'LTV' ayrıca sayılmaz), sonra adları ve yön kelimelerini soldan sağa okur:
    - 'riski azaltan etkenler A ve B, artıran etken ise C': adın önündeki sıfat, bir sonraki yön kelimesine
      kadar gelen adları niteler (A, B azaltıyor; C artırıyor);
    - 'A ve B riski azaltıyor, C artırıyor': diğer yön kelimeleri kendinden önceki, yönü henüz bulunmamış
      adları niteler. Sonda yönü bulunmamış ad kalırsa cümledeki son yön kelimesini alır.
    Yön bulunamayan ad atlanır. 'artış' yön kelimesi sayılmaz: şoklar 'işsizlikte artış' diye anlatılır.
    2026-12-30: önceki kural listenin son adına bir sonraki parçanın yönünü veriyordu (elle etiketlenen
    15 notun 9'unda hata); değerlendirme sonuçları görüldükten sonra düzeltildi."""
    patterns = sorted(((code, _short_name(n)) for code, n in names.items() if _short_name(n)),
                      key=lambda x: len(x[1]), reverse=True)
    claims: list[FactorClaim] = []
    for sentence in _SENTENCE_RE.split(_lower_tr(text)):
        masked, found = sentence, []
        for code, short in patterns:
            for m in re.finditer(rf"(?<!\w){re.escape(short)}", masked):
                found.append((m.start(), m.end(), code))
                masked = masked[:m.start()] + "\0" * (m.end() - m.start()) + masked[m.end():]
        found.sort()
        words = [(m.start(), m.group()) for m in _DIRECTION_RE.finditer(sentence)]
        directions: list[Direction | None] = [None] * len(found)
        leading: Direction | None = None        # adın önündeki sıfatın yönü
        pending: list[int] = []                 # yönü henüz bulunmamış adlar
        for pos, i, word in sorted([(s, i, None) for i, (s, _, _) in enumerate(found)]
                                   + [(p, -1, w) for p, w in words], key=lambda e: e[0]):
            if word is None:
                if leading:
                    directions[i] = leading
                else:
                    pending.append(i)
                continue
            participle = _PARTICIPLE_RE.match(sentence, pos)
            next_name = next((s for s, _, _ in found if s > pos), None)
            leads = participle and next_name is not None and (
                _LEADS_NAME_RE.fullmatch(sentence, participle.end(), next_name)
                or not pending and not _BOTH_WAYS_RE.search(sentence, 0, pos)
                and _LEADS_AMONG_RE.fullmatch(sentence, participle.end(), next_name))
            if leads:
                leading = _direction_of(word)
            else:
                leading = None
                for j in pending:
                    directions[j] = _direction_of(word)
                pending = []
        for j in pending:
            directions[j] = _direction_of(words[-1][1]) if words else None
        claims += [FactorClaim(code, d) for (_, _, code), d in zip(found, directions) if d]
    return claims
