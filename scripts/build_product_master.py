"""製品マスタ（Google Sheets から書き出した JSON）＋ AUDAC 追加分 → 統合製品マスタ xlsx。
使い方: python3 scripts/build_product_master.py <sheets_values.json> <audac_v2.xlsx> <out.xlsx>
"""
import json, sys, collections
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from keys import BRAND_CODES, BRAND_ALIASES, canon_brand, brand_code, normalize_model, match_key

FONT = "Noto Sans JP"
src, audac_xlsx, out = sys.argv[1:4]
rows = json.load(open(src, encoding="utf-8"))["values"]
hdr, body = rows[0], rows[1:]
recs = [dict(zip(hdr, r + [""] * (len(hdr) - len(r)))) for r in body]
wb_a = openpyxl.load_workbook(audac_xlsx)
ws_a = wb_a.worksheets[0]
ah = [c.value for c in ws_a[1]]
for r in ws_a.iter_rows(min_row=2, values_only=True):
    d = dict(zip(ah, r))
    d["出典"] = "スピーカー比較マスター（AUDAC追加分 v2）"
    recs.append({k: ("" if d.get(k) is None else d.get(k)) for k in hdr})

OWN = {"AUDAC": "自社（提案試作）", "d&b audiotechnik": "別カテゴリー"}
cols = ["製品ID", "旧ID", "ブランドコード", "ブランド", "型番（表示）", "正規化型番", "照合キー", "色・派生",
        "区分", "カテゴリ", "採用価格(円・税抜)", "仕切価格(円)", "価格の根拠", "出典", "内部コード",
        "自社取扱フラグ", "要確認"]
out_rows, seen = [], collections.Counter()
for d in recs:
    b = canon_brand(d["ブランド"])
    base, note, flag = normalize_model(d["型番"])
    pid = f"PRD-{brand_code(b)}-{base}"
    seen[pid] += 1
    out_rows.append([pid, d["製品ID"], brand_code(b), b, d["型番"], base, match_key(d["型番"]), note,
                     d["区分"], d["カテゴリ"], d["採用価格(円・税抜)"], d["仕切価格(円)"], d["価格の根拠"],
                     d["出典"], d["内部コード"], OWN.get(b, "未確認"), "複数型番を1行に記載" if flag else ""])
dups = {k for k, v in seen.items() if v > 1}
for r in out_rows:
    if r[0] in dups:
        r[16] = (r[16] + "／" if r[16] else "") + "製品IDが重複（旧IDで区別が必要）"
    if r[3] == "Sonance" and r[5] == "VXXT8RW":
        r[16] = (r[16] + "／" if r[16] else "") + "ブランドはSonanceで確定（2026-12-11 確認）"

wb = openpyxl.Workbook()
def sheet(title, header, data, widths=None):
    ws = wb.create_sheet(title)
    ws.append(header)
    for r in data:
        ws.append([int(v) if isinstance(v, str) and v.isdigit() else v for v in r])
    for row in ws.iter_rows():
        for c in row:
            c.font = Font(name=FONT, size=10)
    for c in ws[1]:
        c.font = Font(name=FONT, size=10, bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="1F3864")
        c.alignment = Alignment(wrap_text=True, vertical="center")
    ws.freeze_panes = "B2"
    for i, w in enumerate(widths or [], 1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = w
    if data:
        ws.auto_filter.ref = ws.dimensions
    return ws

wb.remove(wb.active)
readme = [
    ["このファイルについて", "02 製品マスタ（756型番）と AUDAC スピーカー追加分（5型番）を、共通の製品IDでまとめた統合版です。元の製品マスタ・比較マスターは編集していません。"],
    ["製品ID", "PRD-{ブランドコード3文字}-{正規化型番}。色違い（B/W）は1つにまとめ、屋外(-O/-WR)・Dante(-D)は別IDにします。"],
    ["旧ID", "元マスタの p_～ / amp_～。日報・フォーキャストの既存データはこの列で引き当てます。"],
    ["照合キー", "正規化型番から英数字以外を除いたもの。日報・ボイスメモの型番はこのキーで突き合わせます。"],
    ["自社取扱フラグ", "AUDAC＝自社（提案試作）、d&b＝別カテゴリー、その他＝未確認（自社取扱か競合かを今後記入）。"],
    ["正本", "マスタ本体はこのスプレッドシート（Google Drive）。命名規則とスクリプトは GitHub construction_list（docs/key-rules.md, scripts/keys.py）。"],
    ["生成", "scripts/build_product_master.py で生成（2026-12-11）。手で直した行は『要確認』列にメモを残してください。"],
]
sheet("説明", ["項目", "内容"], readme, [18, 110])
sheet("統合製品マスタ", cols, out_rows, [26, 26, 8, 14, 26, 20, 18, 30, 8, 12, 12, 12, 14, 26, 8, 16, 30])
brands = collections.Counter(r[3] for r in out_rows)
sheet("ブランド表", ["ブランドコード", "ブランド", "型番数", "自社取扱フラグ", "国内取扱状況", "別名"],
      [[c, b, brands.get(b, 0), OWN.get(b, "未確認"), "未確定（比較マスター記載）" if b == "AUDAC" else "",
        "、".join(k for k, v in BRAND_ALIASES.items() if v == b)] for b, c in BRAND_CODES.items()],
      [12, 20, 8, 18, 24, 40])
alias = []
for r in out_rows:
    if r[7].startswith("色違い"):
        for v in r[7].split(": ", 1)[1].split(" / "):
            alias.append([v, r[0], "色違い"])
    alias.append([r[1], r[0], "旧ID"])
sheet("型番別名辞書", ["表記（旧ID・色違い・話し言葉）", "製品ID", "種類"], alias, [34, 28, 10])
sheet("施設マスタ（雛形）", ["施設ID", "施設名（正式）", "正規化施設名", "別名", "都道府県コード", "都道府県", "市区町村",
      "施設種別", "運営者 企業ID", "出典（Notion記事ID）", "備考"], [], [16, 28, 24, 24, 10, 10, 12, 12, 20, 24, 20])
sheet("企業マスタ（雛形）", ["企業ID", "法人番号", "企業名（正式）", "正規化企業名", "別名", "役割（設計/施工/運営/発注者/販売店）",
      "都道府県", "備考"], [], [24, 16, 28, 24, 24, 22, 10, 20])
wb.save(out)
print(len(out_rows), "rows;", len(dups), "duplicate IDs:", sorted(dups)[:10])
