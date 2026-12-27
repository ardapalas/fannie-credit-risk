"""'Onceden belirlenen' bolumunu ve model-v2 dosyalarini dondurur; COVID tahmininden once denetler.

Kullanim (proje kokunden, COVID testinden ONCE bir kez):
    python src/covid/v2/prespecified.py
Cikti: reports/covid/v2/prespecified_sha256.txt (bolum + uc model). Varsa degistirilmez, yalniz karsilastirilir.
"""
import hashlib

import v2_paths as vp

START, END = "<!-- PRESPECIFIED:START -->", "<!-- PRESPECIFIED:END -->"


def section(text):
    text = text.replace("\r\n", "\n")
    assert text.count(START) == 1 and text.count(END) == 1, "bolum isaretleri eksik ya da birden cok"
    return text[text.index(START):text.index(END) + len(END)]


def current():
    text = section((vp.REPORTS / "README.md").read_text(encoding="utf-8"))
    lines = [f"{hashlib.sha256(text.encode('utf-8')).hexdigest()}  README.md#prespecified"]
    lines += [f"{hashlib.sha256(vp.model_path(s).read_bytes()).hexdigest()}  {vp.model_path(s).name}" for s in vp.SEEDS]
    return "\n".join(lines) + "\n"


def check():
    saved = vp.REPORTS / "prespecified_sha256.txt"
    assert saved.exists(), "once: python src/covid/v2/prespecified.py"
    assert saved.read_text(encoding="utf-8") == current(), "onceden belirlenen bolum ya da model-v2 dosyalari degismis"


def main():
    target = vp.REPORTS / "prespecified_sha256.txt"
    if not target.exists():
        target.write_text(current(), encoding="utf-8", newline="\n")
    check()
    print(target.read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
