"""共通キーの正規化と発番ルール（docs/key-rules.md の実装）。

使い方:
    from keys import brand_code, normalize_model, match_key, product_id
"""
import re
import unicodedata

# ブランドコード（英大文字3文字）。追加時は docs/key-rules.md の表も更新する。
BRAND_CODES = {
    "AUDAC": "AUD", "d&b audiotechnik": "DNB", "JBL": "JBL", "Sonance": "SON",
    "YAMAHA": "YAM", "Renkus-Heinz": "RHZ", "Powersoft": "PWS", "BOSE": "BOS",
    "Crown": "CRW", "CODA Audio": "COD", "Electro-Voice": "EVO",
    "Lab.gruppen": "LAB", "Martin Audio": "MAR", "MC²": "MC2", "XTA": "XTA",
}
# ブランド表記ゆれ → 正式名
BRAND_ALIASES = {
    "ヤマハ": "YAMAHA", "yamaha": "YAMAHA", "RH": "Renkus-Heinz", "レンカスハインツ": "Renkus-Heinz",
    "EV": "Electro-Voice", "エレクトロボイス": "Electro-Voice", "ボーズ": "BOSE", "Bose": "BOSE",
    "d&b": "d&b audiotechnik", "db": "d&b audiotechnik", "オーダック": "AUDAC",
    "ソナンス": "Sonance", "MC2": "MC²", "Martin": "Martin Audio", "CODA": "CODA Audio",
}

COLOR_CHARS = {"B", "W"}  # 黒／白の色記号


def canon_brand(name: str) -> str:
    n = unicodedata.normalize("NFKC", (name or "").strip())
    return BRAND_ALIASES.get(n, BRAND_ALIASES.get(name, name.strip()))


def brand_code(name: str) -> str:
    return BRAND_CODES[canon_brand(name)]


def _clean(s: str) -> str:
    s = unicodedata.normalize("NFKC", s).upper().strip()
    s = re.sub(r"\+$", "-PLUS", s)              # 末尾の + は上位版（Mezzo 322 A+ など）
    s = re.sub(r"\s*\+\s*", "+", s)
    s = s.replace("/", "-")                      # AC28/95 のような指向角違いは別型番
    s = re.sub(r"[\s_]+", "-", s)          # 空白・アンダースコア → ハイフン
    s = s.replace("+", "-")
    s = re.sub(r"[^A-Z0-9\-\.]", "", s)
    return re.sub(r"-{2,}", "-", s).strip("-")


def _merge_color_pair(a: str, b: str):
    """色違い2型番から共通の基本型番を返す。該当しなければ None。"""
    if len(a) == len(b):
        diff = [i for i, (x, y) in enumerate(zip(a, b)) if x != y]
        if len(diff) == 1 and {a[diff[0]], b[diff[0]]} <= COLOR_CHARS:
            i = diff[0]
            return a[:i] + a[i + 1:]
    short, long_ = sorted((a, b), key=len)
    if len(long_) == len(short) + 1 and long_[-1] in COLOR_CHARS and long_.startswith(short):
        return short
    if len(long_) == len(short) + 1:  # VS4 / VS4W のように途中に色記号が入る場合
        for i, ch in enumerate(long_):
            if ch in COLOR_CHARS and long_[:i] + long_[i + 1:] == short:
                return short
    return None


def normalize_model(model: str):
    """表示型番 → (正規化型番, 派生メモ, 要確認フラグ)。

    - 'VXL1B-16P / VXL1W-16P' → 'VXL1-16P'（色違いを1つにまとめる）
    - '-WR' '_O'（屋外）'-D'（Dante）は別型番として残す
    """
    m = re.match(r"^(.*\S)\s+B/W$", model.strip())   # 'NS-AW592 B/W' 形式の色表記
    if m:
        return _clean(m.group(1)), "色違い: B / W", False
    parts = [p for p in re.split(r"\s+/\s+", model) if p.strip()]  # 空白つきの / だけを型番の区切りとみなす
    cleaned = [_clean(p) for p in parts]
    if len(cleaned) == 1:
        return cleaned[0], "", False
    if len(cleaned) == 2:
        base = _merge_color_pair(*cleaned)
        if base:
            return base, "色違い: " + " / ".join(cleaned), False
    return cleaned[0], "複数型番: " + " / ".join(cleaned), True


def match_key(model: str) -> str:
    """突合用キー（英数字のみ）。日報の話し言葉もこのキーで比べる。"""
    base, _, _ = normalize_model(model)
    return re.sub(r"[^A-Z0-9]", "", base)


def product_id(brand: str, model: str) -> str:
    base, _, _ = normalize_model(model)
    return f"PRD-{brand_code(brand)}-{base}"


def facility_id(pref_code: int, seq: int) -> str:
    return f"FAC-{pref_code:02d}-{seq:05d}"


def org_id(corporate_number: str = None, seq: int = None) -> str:
    if corporate_number:
        n = re.sub(r"\D", "", corporate_number)
        assert len(n) == 13, "法人番号は13桁"
        return f"ORG-{n}"
    return f"ORG-X{seq:06d}"


def project_id(seq: int) -> str:
    return f"D{seq:04d}"


ORG_SUFFIXES = ["株式会社", "(株)", "（株）", "㈱", "有限会社", "(有)", "合同会社", "共同企業体", "JV"]
FACILITY_NOISE = ["（仮称）", "(仮称)", "仮称"]


def normalize_org(name: str) -> str:
    s = unicodedata.normalize("NFKC", name)
    for x in ORG_SUFFIXES:
        s = s.replace(unicodedata.normalize("NFKC", x), "")
    return re.sub(r"\s+", "", s)


PREFS = ["北海道", "青森県", "岩手県", "宮城県", "秋田県", "山形県", "福島県", "茨城県", "栃木県", "群馬県",
         "埼玉県", "千葉県", "東京都", "神奈川県", "新潟県", "富山県", "石川県", "福井県", "山梨県", "長野県",
         "岐阜県", "静岡県", "愛知県", "三重県", "滋賀県", "京都府", "大阪府", "兵庫県", "奈良県", "和歌山県",
         "鳥取県", "島根県", "岡山県", "広島県", "山口県", "徳島県", "香川県", "愛媛県", "高知県", "福岡県",
         "佐賀県", "長崎県", "熊本県", "大分県", "宮崎県", "鹿児島県", "沖縄県"]
PREF_CODES = {p: i + 1 for i, p in enumerate(PREFS)}  # JIS X 0401。不明・複数は 0


def pref_code(pref: str) -> int:
    return PREF_CODES.get(pref or "", 0)


# 住所を表す括弧書き（「（千葉県船橋市）」など）は施設名から外す
_ADDR = re.compile(r"[（(][^（）()]*(都|道|府|県|市|区|町|村|\d)[^（）()]*[）)]")
_NOISE_WORDS = ["計画地", "計画", "事業", "プロジェクト"]


def normalize_facility(name: str) -> str:
    """施設名の比較用キー。表示名はそのまま残し、このキーで突き合わせる。"""
    s = unicodedata.normalize("NFKC", name or "")
    for x in FACILITY_NOISE:
        s = s.replace(unicodedata.normalize("NFKC", x), "")
    s = _ADDR.sub("", s)
    s = re.split(r"[、,]", s)[0]                    # 「施設名、所在地」形式
    s = re.sub(r"[（(][^（）()]*[）)]", "", s)      # 残りの括弧書きは別名として facility_aliases へ
    return _squash(s)


def _squash(s: str) -> str:
    s = re.sub(r"[\s・/／\-]", "", s)
    s = re.sub(r"(?<=市)(の|内)", "", s)           # 「津市の～」「津市内～」
    for w in _NOISE_WORDS:
        s = s.replace(w, "")
    return s.upper()


def facility_aliases(name: str) -> list:
    """括弧書きの別名（「ナゴヤ劇場 by PARCO（旧名古屋四季劇場）」の後半など）を返す。"""
    s = unicodedata.normalize("NFKC", name or "")
    for x in FACILITY_NOISE:
        s = s.replace(unicodedata.normalize("NFKC", x), "")
    s = _ADDR.sub("", s)
    out = []
    for a in re.findall(r"[（(]([^（）()]*)[）)]", s):
        a = re.sub(r"^旧\s*", "", a)
        if a:
            out.append(_squash(a))
    return out


if __name__ == "__main__":
    for m in ["VXL1B-16P / VXL1W-16P", "VC4NB / VC4NW", "VS4 / VS4W", "KYRA12_O", "L1 Pro32 + SUB2", "XMV8280-D"]:
        print(m, "→", normalize_model(m), match_key(m))
    print(normalize_facility("（仮称）豊橋新アリーナ"), normalize_org("前田建設工業株式会社"))
