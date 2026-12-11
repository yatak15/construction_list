"""ニュースDB（Notion）の営業対象・要調査記事から施設マスタを作り、フォーキャストの案件と照合し、次アクション一覧を出す。

使い方:
    python3 scripts/build_facility_master.py news.tsv forecast.tsv out.xlsx 2026-12-11

入力（TSV、1行目は見出し）:
    news.tsv     : id f p c k w s r pub bid tag
                   （Notion記事ID、施設名・所在地、都道府県、市区町村、施設種別、工事種別、確認ステータス、
                     音響関連度、記事公開日、開札日、要約先頭の【段階／時期】）
    forecast.tsv : 案件ID 施設・顧客 案件区分 ステージ 受注予定月 施工連携候補

突合は docs/key-rules.md の4段階に従う。
    段階2（自動）: 正規化した施設名（または別名）が一致し、都道府県が一致し、市区町村が一致または片方が空欄
    段階3（候補）: 一方が他方を含む、または類似度 0.85 以上。人が承認するまで別の施設IDのまま
フォーキャストには都道府県の列がないため、名称が一致しても段階3（候補）として扱う。
"""
import csv, sys, re, datetime, difflib, collections
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from keys import normalize_facility, facility_aliases, pref_code, facility_id

FONT = "Noto Sans JP"
SIM = 0.85
news_p, fc_p, out_p, today_s = sys.argv[1:5]
TODAY = datetime.date.fromisoformat(today_s)
NOTION = "https://app.notion.com/p/"

news = list(csv.DictReader(open(news_p, encoding="utf-8"), delimiter="\t"))
fcs = list(csv.DictReader(open(fc_p, encoding="utf-8"), delimiter="\t"))
rows = [r for r in news if r["f"].strip()]
nameless = [r for r in news if not r["f"].strip()]
for r in rows:
    r["key"] = normalize_facility(r["f"])
    r["alias"] = facility_aliases(r["f"])
    m = re.match(r"【([^／】]*)(?:／([^】]*))?】", r["tag"] or "")
    r["phase"], r["when"] = (m.group(1), m.group(2) or "") if m else ("", "")


MIN_ALIAS = 6     # 「新アリーナ」「アリーナ棟」のような短い一般名は別名として使わない
MIN_CONTAIN = 7   # 「市民文化会館」が「前橋市民文化会館」に含まれる、のような誤候補を防ぐ


def names(r):
    return {r["key"], *(a for a in r["alias"] if len(a) >= MIN_ALIAS)} - {""}


def contains(a, b):
    s, l = sorted((a, b), key=len)
    return len(s) >= MIN_CONTAIN and s in l


def similar(na, nb):
    best = 0.0
    for a in na:
        for b in nb:
            if a == b:
                return 1.0, "名称一致"
            if contains(a, b):
                best = max(best, 0.95)
            if min(len(a), len(b)) >= MIN_CONTAIN:   # 短い一般名どうしの類似度は使わない
                best = max(best, difflib.SequenceMatcher(None, a, b).ratio())
    return best, ("一方が他方を含む" if best == 0.95 else f"類似度 {best:.2f}")


# --- ニュース内の名寄せ（段階2で自動結合、段階3は候補） ---
parent = list(range(len(rows)))
def find(i):
    while parent[i] != i:
        parent[i] = parent[parent[i]]
        i = parent[i]
    return i

cand_pairs = []
for i in range(len(rows)):
    for j in range(i + 1, len(rows)):
        a, b = rows[i], rows[j]
        if a["p"] != b["p"] or pref_code(a["p"]) == 0:
            continue
        city_ok = not a["c"] or not b["c"] or a["c"] == b["c"]
        score, why = similar(names(a), names(b))
        if score == 1.0 and city_ok:
            parent[find(i)] = find(j)
        elif score >= SIM and city_ok:
            cand_pairs.append((i, j, score, why))

clusters = collections.defaultdict(list)
for i in range(len(rows)):
    clusters[find(i)].append(i)

STATUS_RANK = {"営業対象": 2, "要調査": 1}
REL_RANK = {"高": 3, "中": 2, "低": 1}
def rep_key(r):
    return (STATUS_RANK.get(r["s"], 0), REL_RANK.get(r["r"], 0), r["pub"])

facs, seq = [], collections.Counter()
for root, idx in sorted(clusters.items(), key=lambda kv: (pref_code(rows[kv[1][0]]["p"]), min(rows[i]["pub"] for i in kv[1]))):
    members = [rows[i] for i in idx]
    rep = max(members, key=rep_key)
    pc = pref_code(rep["p"])
    seq[pc] += 1
    fid = facility_id(pc, seq[pc])
    for m in members:
        m["fid"] = fid
    latest = max(members, key=lambda r: r["pub"])
    bids = sorted(m["bid"] for m in members if m["bid"])
    facs.append({
        "fid": fid, "name": rep["f"], "key": rep["key"],
        "alias": "、".join(sorted({m["f"] for m in members} - {rep["f"]} | {a for m in members for a in m["alias"] if len(a) >= MIN_ALIAS})),
        "pc": pc, "p": rep["p"], "c": next((m["c"] for m in members if m["c"]), ""), "k": rep["k"],
        "s": rep["s"], "r": max((m["r"] for m in members), key=lambda x: REL_RANK.get(x, 0)),
        "phase": latest["phase"] or rep["phase"], "when": latest["when"] or rep["when"],
        "bid": bids[-1] if bids else "", "n": len(members), "ids": [m["id"] for m in members],
        "latest": latest["id"], "names": set().union(*(names(m) for m in members)),
    })
fac_by_id = {f["fid"]: f for f in facs}

# --- フォーキャスト案件との照合（都道府県がないため全件「候補」） ---
fc_unique = {}
for r in fcs:
    fc_unique.setdefault(r["案件ID"], r)
fc_links = []
for pid, r in fc_unique.items():
    nm = {normalize_facility(r["施設・顧客"]), *(a for a in facility_aliases(r["施設・顧客"]) if len(a) >= MIN_ALIAS)} - {""}
    hits = []
    for f in facs:
        score, why = similar(nm, f["names"])
        if score >= SIM:
            hits.append((score, why, f))
    for score, why, f in sorted(hits, key=lambda h: -h[0])[:3]:
        fc_links.append((pid, r, f, score, why))
links_by_fac = collections.defaultdict(list)
for pid, r, f, score, why in fc_links:
    links_by_fac[f["fid"]].append(f"{pid}（{r['ステージ']}）")


# --- 次アクション ---
def action(f):
    if f["bid"]:
        d = (datetime.date.fromisoformat(f["bid"]) - TODAY).days
        if d < 0:
            return f"開札済み。結果（落札者）を確認する"
        if d <= 30:
            return f"開札まで{d}日。見積・入札参加者への資料提供を急ぐ"
        if d <= 60:
            return f"開札まで{d}日。比較表を作り、入札参加予定の施工会社に渡す"
        if d <= 90:
            return f"開札まで{d}日。仕様書に入るよう設計側に提案する（スペックイン）"
        return f"開札まで{d}日。情報収集を続ける"
    ph = f["phase"]
    if ph in ("計画・発表", "PFI提案概要", "契約・スケジュール"):
        return "設計者・発注者を特定し、仕様に入るよう提案資料を届ける（スペックイン）"
    if ph in ("着工・工事中", "工事再開"):
        return "施工会社・電気設備業者を特定し、比較表と見積を出す"
    if ph == "開業直前":
        return "新設案件としては時期を逸している可能性。開業後の更新・追加提案として記録する"
    if ph == "無関係":
        return "音響との関連が低い。見送りを検討する"
    return "記事を読み、段階（計画／工事中など）を判定する"


def priority(f):
    linked = bool(links_by_fac.get(f["fid"]))
    soon = f["bid"] and 0 <= (datetime.date.fromisoformat(f["bid"]) - TODAY).days <= 90
    if (f["s"] == "営業対象" and (f["r"] == "高" or linked)) or soon:
        return "A"
    if f["s"] == "営業対象" or f["r"] == "高" or linked:
        return "B"
    return "C"


for f in facs:
    f["act"] = action(f)
    f["prio"] = priority(f)
    if links_by_fac.get(f["fid"]):
        f["act"] = "既存案件 " + "・".join(links_by_fac[f["fid"]]) + " と照合候補。同じ施設か確かめ、記事の時期・施工者を案件に反映する。" + f["act"]

# --- 出力 ---
wb = openpyxl.Workbook()
wb.remove(wb.active)
def sheet(title, header, data, widths):
    ws = wb.create_sheet(title)
    ws.append(header)
    for r in data:
        ws.append(r)
    for row in ws.iter_rows():
        for c in row:
            c.font = Font(name=FONT, size=10)
            c.alignment = Alignment(vertical="top", wrap_text=True)
    for c in ws[1]:
        c.font = Font(name=FONT, size=10, bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="1F3864")
    ws.freeze_panes = "A2"
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = w
    if data:
        ws.auto_filter.ref = ws.dimensions
    return ws

cnt = collections.Counter(f["prio"] for f in facs)
sheet("説明", ["項目", "内容"], [
    ["作成日", today_s],
    ["対象", f"Notion「建築ニュース音響関連度判定」の確認ステータスが営業対象・要調査の記事 {len(news)}件（施設名なし {len(nameless)}件を除く）"],
    ["施設マスタ", f"{len(facs)}施設。同じ都道府県で名称（正規化後）または別名が一致し、市区町村が矛盾しない記事を同じ施設IDにまとめた"],
    ["施設ID", "FAC-{都道府県コード2桁}-{連番5桁}。都道府県が不明・複数の記事は 00"],
    ["名寄せ候補", f"{len(cand_pairs)}組。名前が似ているが自動では結合していない組。『判定』列に 同一／別 を記入してください"],
    ["案件との照合", f"フォーキャスト（演習用サンプル）{len(fc_unique)}案件のうち {len({l[0] for l in fc_links})}案件に施設の候補あり。フォーキャストに都道府県がないため、すべて要確認"],
    ["次アクション", f"優先度 A {cnt['A']}件、B {cnt['B']}件、C {cnt['C']}件。段階と時期はニュースDBの要約冒頭【段階／時期】をそのまま使っており、AI判定の結果です（未検証）"],
    ["優先度", "A＝営業対象かつ（関連度 高 または 既存案件と照合候補）、または開札まで90日以内。B＝営業対象・関連度 高・案件照合のいずれか。C＝それ以外"],
    ["元データ", "Notion の DB とフォーキャストは編集していません。生成スクリプト：construction_list scripts/build_facility_master.py"],
], [16, 110])
order = {"A": 0, "B": 1, "C": 2}
sheet("次アクション一覧",
      ["優先度", "施設ID", "施設名", "都道府県", "市区町村", "施設種別", "段階", "時期", "開札日", "確認ステータス",
       "音響関連度", "記事数", "照合候補の案件", "次アクション", "最新記事"],
      [[f["prio"], f["fid"], f["name"], f["p"], f["c"], f["k"], f["phase"], f["when"], f["bid"], f["s"], f["r"],
        f["n"], "、".join(links_by_fac.get(f["fid"], [])), f["act"], NOTION + f["latest"]]
       for f in sorted(facs, key=lambda f: (order[f["prio"]], -STATUS_RANK.get(f["s"], 0), -REL_RANK.get(f["r"], 0), f["fid"]))],
      [7, 15, 36, 9, 10, 16, 12, 16, 11, 11, 8, 6, 22, 60, 30])
sheet("施設マスタ",
      ["施設ID", "施設名（代表）", "正規化施設名", "別名", "都道府県コード", "都道府県", "市区町村", "施設種別",
       "運営者 企業ID", "出典記事数", "出典（Notion記事ID）", "備考"],
      [[f["fid"], f["name"], f["key"], f["alias"], f["pc"], f["p"], f["c"], f["k"], "", f["n"], "、".join(f["ids"]),
        "都道府県不明" if f["pc"] == 0 else ""] for f in facs],
      [15, 36, 28, 40, 8, 9, 10, 16, 14, 8, 40, 14])
sheet("記事×施設",
      ["Notion記事ID", "記事URL", "記事の施設名", "施設ID", "確認ステータス", "音響関連度", "記事公開日", "段階", "時期", "開札日"],
      [[r["id"], NOTION + r["id"], r["f"], r["fid"], r["s"], r["r"], r["pub"], r["phase"], r["when"], r["bid"]]
       for r in sorted(rows, key=lambda r: (r["fid"], r["pub"]))]
      + [[r["id"], NOTION + r["id"], "（施設名なし）", "", r["s"], r["r"], r["pub"], "", "", r["bid"]] for r in nameless],
      [34, 30, 40, 15, 11, 8, 11, 12, 16, 11])
sheet("名寄せ候補（要承認）",
      ["施設ID A", "施設名 A", "施設ID B", "施設名 B", "都道府県", "理由", "判定（同一／別）"],
      sorted({(rows[i]["fid"], rows[i]["f"], rows[j]["fid"], rows[j]["f"], rows[i]["p"], why, "")
              for i, j, s, why in cand_pairs if rows[i]["fid"] != rows[j]["fid"]}),
      [15, 40, 15, 40, 9, 16, 14])
sheet("案件×施設 照合候補",
      ["案件ID", "施設・顧客（フォーキャスト）", "案件ステージ", "受注予定月", "施工連携候補", "候補 施設ID", "候補 施設名",
       "都道府県", "根拠", "判定（同一／別）"],
      [[pid, r["施設・顧客"], r["ステージ"], r["受注予定月"], r["施工連携候補"], f["fid"], f["name"], f["p"], why, ""]
       for pid, r, f, score, why in fc_links],
      [8, 30, 12, 10, 28, 15, 36, 9, 14, 14])
wb.save(out_p)
print(f"facilities={len(facs)} merged_from={len(rows)} nameless={len(nameless)} cand_pairs={len(cand_pairs)} "
      f"fc_links={len(fc_links)} prio={dict(cnt)}")
