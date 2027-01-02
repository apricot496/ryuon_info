"""箇条化した効果（c_cleansing_01 の items）を正規化する（試作）。

表示: 〔状況〕〔状況〕対象：効果（持続時間）効果量 (確率)
  - 持続時間は効果名の後ろに（Ns）（例: 速度上昇（7s）30%、無敵（6s）2回、継続回復（5s）8%/1s、骨折（10s）10000/行動）
  - 条件が複数（かつ）なら〔〕を並べる
  - ヒートゲージは陣営（味方全体／敵全体）で共通のゲージなので、ゲージの効果の対象は「編成」か「敵編成」。
    連撃数の加算も部隊で溜まるので「編成」。「自身」はキャラクター本人に影響する効果だけ
  - 対象: 味方は省略（補助3体 / 全体 / 自身）、敵は「敵」を付け絞り込みは []（敵[補助]3体）。
    優先条件は後ろの ()（敵2体(残HP低)）
  - モード条件は略さない（〔ドンパチ・タイマン時〕）。HACT・ヒートアクションは HA。CT は「BSのCT」「HAのCT」（HACT はヒートアクションと紛れるため）

試し実行: python chara_info/c_cleansing_02_normalize.py <サンプルJSON>
"""
from __future__ import annotations

import re

# ---------------------------------------------------------------- 言い換え（同じ意味の語をそろえる）
SYNONYMS = [
    (r"％", "%"), (r"（", "("), (r"）", ")"),
    (r"\(防いでも発動\)", ""),  # 省略してよい補足
    (r"残りHP", "残HP"), (r"ダメ―ジ", "ダメージ"), (r"%%", "%"),  # 公式の誤字
    (r"(カウンター|反射|かばう|不死|再起)[＆&・](?=(?:カウンター|反射|かばう|不死|再起)無視)", r"\1無視＆"),  # カウンター＆かばう無視
    (r"会心(?=を)", "会心率"),
    (r"バトルスキル・ヒートアクション", "BS・HA"),
    (r"BS・HACT", "BS・HA"),
    (r"ヒートアクション|HACT", "HA"),
    (r"バトルスキル", "BS"),
    (r"スキルクールタイム|BSのクールタイム|スキルCT|BSCT", "BSCT"),
]

# 文末の「(ドンパチ・タイマン時)」もモード条件
MODE_TAIL_RE = re.compile(r"[(（](ドンパチ・タイマン|ドンパチ|タイマン)(?:の)?(襲撃部隊|迎撃部隊)?(?:編成)?時[)）]$")
# 文末のモード条件の書き方違い → そろえた形
MODE_TAIL_SUBS = [
    (re.compile(r"\((?:ドンパチ時・タイマン時|タイマン・ドンパチ時|ドンパチ・タイマン時専用(?:BS|HA))\)$"), "ドンパチ・タイマン時"),
    (re.compile(r"\(ドンパチ・救援(?:イベント)?時\)$"), "ドンパチ・救援イベント時"),
    (re.compile(r"\(究極闘技時\)$"), "究極闘技時"),
]
MODE_RE = re.compile(r"^(?:【(?P<only>タイマン|ドンパチ)専用】|【(?P<hen>襲撃|迎撃)編成時】|(?P<bare>襲撃|迎撃)部隊(?:編成)?(?:時[、に]?|の(?=攻撃時|防衛時))|(?P<mode>ドンパチ・タイマン|ドンパチ|タイマン)(?:の)?(?P<unit>襲撃部隊|迎撃部隊)?(?:編成)?(?:時|で|の(?=バトル|自身|味方|敵|BS|HA|通常|被|攻撃))[、に]?)")

# ---------------------------------------------------------------- 対象
STATUS_T = r"麻痺|出血|打撲|混乱|封印|骨折|回復不可|拘束|魅了|失神|睡眠|暗闇|伝染|恐怖|泥酔|裂傷"
TARGET_RE = re.compile(
    r"^(?P<select>(?:残HP|HP|BSCT|HACT|CT|攻撃力|防御力|速度|会心率)(?:の|が)(?:低い|高い)(?:敵|味方)優先で|(?:残HP|HP|BSCT|HACT|CT|攻撃力|防御力|速度|会心率)?(?:の|が)?(?:低い|高い)|(?:状態異常|特殊効果|マイナス効果|" + STATUS_T + r")(?:状態|中)?の(?:味方|敵)優先で|(?:攻撃|防御|回復|補助)タイプ(?:の(?:敵|味方))?優先で|.{1,8}状態の敵を優先で|.{1,12}?の特性を持つ(?:敵|味方)優先で)?"
    r"(?P<filter>(?:(?:攻撃|防御|回復|補助)(?:・(?:攻撃|防御|回復|補助))*タイプ(?:以外)?|.属性|(?:男性|女性)(?:キャラ)?|異性|.+?の?特性を持つ|[^の]{1,8}特性|(?:状態異常|特殊効果|マイナス効果|無敵|再起|不死|挑発|かばう|強壮|反射|カウンター|" + STATUS_T + r")(?:状態中|状態|中)?)の?)?"
    r"(?P<side>敵味方|全味方|味方|敵|自身|自分|迎撃部隊|襲撃部隊|ボス)"
    r"(?P<filter2>(?:攻撃|防御|回復|補助)タイプ|.属性|男性|女性|リーダー)?"
    r"(?P<count>単体|全体|全員|\d+体)?"
)
SELECT_SHORT = {"速度が高い": "速度高", "攻撃力が高い": "攻撃力高", "防御力が高い": "防御力高", "防御力の低い": "防御力低",
                "防御力が低い": "防御力低", "HPの低い": "HP低", "HPの高い": "HP高", "BSCTが高い": "BSCT高", "残HPの低い": "残HP低", "残HPが低い": "残HP低", "HPが低い": "HP低", "残HPの高い": "残HP高", "残HPが高い": "残HP高",
                "BSCTの高い": "BSCT高", "BSCTの低い": "BSCT低", "攻撃力の高い": "攻撃力高", "速度の高い": "速度高"}


def target_parts(target: str) -> dict:
    t = re.sub(r"[(（](自身(?:を)?除く|自身含む|ボス除く)[)）]", "", target)
    t = re.sub(r"^一度のBSやHAで受ける|^さらに", "", t)
    t = re.sub(r"(味方|敵)優先で(?=\d+体)", r"\1優先で\1", t)  # 状態異常の味方優先で2体 → 〜優先で味方2体
    sm = re.match(r"^自身と(?=.*味方)|(?<=.)と自身$", t)
    if sm:  # 「自身と残HPの低い味方1体」: 自身にも掛かる
        return {**target_parts(t[sm.end():] if sm.start() == 0 else t[:sm.start()]), "also_self": True, "text": target}
    hm = re.match(r"^(?:残)?HP([\d.]+%(?:以上|以下))の", t)
    if hm:  # HP50%以下の攻撃タイプの味方 → 攻撃タイプ(残HP50%以下)
        return {**target_parts(t[hm.end():]), "select": f"残HP{hm.group(1)}", "text": target}
    excl0 = t.startswith("自身を除く")
    t = re.sub(r"^自身を除く", "", t)
    most = re.match(r"^(?:(残HP|HP|BSCT|攻撃力|防御力|速度|会心率)[がの]最も|最も(残HP|HP|BSCT|攻撃力|防御力|速度|会心率)[のが])(高い|低い)", t)
    if most:  # 攻撃力が最も高い味方 → 味方(攻撃力最高)
        p = target_parts(t[most.end():])
        p["select"] = (most.group(1) or most.group(2)) + ("最高" if most.group(3) == "高い" else "最低")
        return {**p, "text": target}
    m = TARGET_RE.search(t)
    if not m:
        return {"side": "", "filter": "", "count": "", "select": "", "text": target}
    side = {"全味方": "味方", "自分": "自身"}.get(m["side"], m["side"])
    count = m["count"] or ("全体" if m["side"] == "全味方" else "")
    select = (m["select"] or "").replace("優先で", "優先")
    sm = re.match(r"^(残HP|HP|BSCT|HACT|CT|攻撃力|防御力|速度|会心率)(?:の|が)(高い|低い)", select)
    if sm:  # 防御力の高い敵優先 → 防御力高
        select = ("BSCT" if sm.group(1) == "CT" else sm.group(1)) + sm.group(2)[0]
    select = SELECT_SHORT.get(select, re.sub(r"の特性を持つ|(の)?(味方|敵)", "", select))
    filt = (re.sub(r"の?特性(?:を持つ)?", "", (m["filter"] or "").rstrip("の")).replace("キャラ", "") + (m["filter2"] or "")).strip()
    excl = re.search(r"自身(?:を)?除く", target) or excl0
    return {"side": side, "filter": filt, "count": count, "select": select,
            "exclude_self": bool(excl), "text": target}


def target_label(p: dict) -> str:
    if p.get("also_self"):
        return "自身＋" + target_label({**p, "also_self": False})
    side, filt, count = p["side"], p["filter"], p["count"]
    if not side:
        return "（戦闘外）"
    if side == "自身":
        return "自身"
    if side in ("編成", "敵編成", "迎撃部隊", "襲撃部隊", "攻撃対象", "ボス"):
        return side
    if side == "敵":
        s = "敵" + (f"[{filt}]" if filt else "") + (count or "")
    else:
        s = (filt or "") + (count or ("" if filt else "味方"))
        if p.get("exclude_self") and not filt and not s.startswith("味方"):
            s = "味方" + s  # 味方2体(自身除く)
    if side == "敵味方":
        s = "敵味方" + (f"[{filt}]" if filt else "") + (count or "全体")
    if p.get("exclude_self"):
        s += "(自身除く)"
    if p["select"]:
        s += f"({p['select']})"
    return s


# ---------------------------------------------------------------- 効果
STAT = r"攻撃力|防御力|速度|会心率|会心威力|回避率|命中率|最大HP"
STATUS = r"麻痺|出血|打撲|混乱|封印|骨折|回復不可|拘束|魅了|失神|睡眠|暗闇|伝染|恐怖|泥酔|裂傷"
RM = (r"(?:プラス効果|マイナス効果予防|マイナス効果|無敵|カウンター|再起|不死|強壮|反射|継続回復|かばう|挑発"
      r"|状態異常予防|特殊効果予防|状態異常|特殊効果)")
PMOD = r"(?:防御力?(?:[\d.]+%)?無視|強壮貫通|貫通|回避不可|カウンター無視|反射無視|かばう無視|再起無視|不死無視)"
PER = r"(?:(?P<per>(?:[^\d×をへに、]|を持つ){1,16}?人数)×)?"  # 「敵生存人数×3%」
EFFECTS = [
    # (正規表現, category, effect の作り方)。名前付きグループ: dur(秒) val unit prob hits
    # 攻撃: 「攻撃の仕方＋攻撃」を名前に（回避不可攻撃600%×2回 / 防御力攻撃500%）
    # 失神(BS/HAの攻撃を受けるたびにBSCTが4%後退し…): 中の「BSCTが4%後退」を効果と読まないよう先に見る
    (re.compile(r"(?:(?P<prob>\d+)%(?:の確率)?で)?(?P<dur>[\d.]+)秒間の(?P<status>失神)\((?P<detail>[^)]*)\)"), "状態異常", None),
    (re.compile(r"無敵が無敵\(治癒(?:(?P<v3>[\d.]+)%)?\)に変化(?:\(無敵に攻撃を受けた際に自身のHPを(?P<val>[\d.]+)%回復\))?"), "プラス効果", "無敵→無敵(治癒)"),
    (re.compile(r"(?:(?P<pmods>" + PMOD + r")(?:で|の|、)*)?" + PER + r"(?:(?:ランダムに)?(?P<rhits>\d+)回)?(?P<base>攻撃力|防御力|速度|最大HP)(?P<val>[\d.]+)%(?:で(?P<hits>\d+)(?:回の?)?連打|で(?P<hits3>\d+)回(?=攻撃)|で(?P<hits4>\d+)回の)?(?:の|で)?"
                r"(?P<mods>(?:貫通|回避不可|防御力?無視|強壮貫通|再起無視|カウンター無視|反射無視|かばう無視|不死無視|会心|連打|[＆&・での]|\([^)]*\))*)(?:の(?P<hits2>\d+)(?:回の?)?連打)?(?P<kind>攻撃|追撃|(?<=連打)(?=$))(?:\((?P<adet>[^)]*)\))?"), "攻撃", None),
    (re.compile(r"(?:(?P<mods>防御力?無視|貫通|回避不可)で)?(?<![\d.])(?P<val>[\d.]+)%(?P<kind>攻撃|追撃)$"), "攻撃", "前置き修飾の攻撃"),
    # 敵出血者×5%の攻撃力で敵全体追撃 / 敵編成の体属性数×5%の攻撃力で敵2体追撃
    (re.compile(r"(?P<per>[^\d×]{1,12}?)×(?P<val>[\d.]+)%の攻撃力で(?P<tgt>敵(?:全体|単体|\d+体)?)に?"
                r"(?P<mods>(?:貫通|回避不可|防御力?無視)*)(?P<kind>攻撃|追撃)"), "攻撃", "人数比例の攻撃"),
    # BS・HA の効果を強める・弱める（無敵枚数増加・強壮値増加・不死確率低減 など）
    (re.compile(r"(?P<bsrc>BS・HA|BS|HA)(?:による|で発動した|の)(?P<what>無敵|強壮|不死|反射|消費ゲージ増加|かばう|" + STATUS + r")(?:の|による)?"
                r"(?P<attr>効果|強壮値|発動確率|効果時間|ダメージ|攻撃が当たる確率の減少効果|与ダメージ)?を(?P<val>[\d.]+)(?P<unit>%|回|秒)?(?P<dir>増加|強化|上昇|低減|減少)"), "BS・HA強化", None),
    (re.compile(r"(?P<what>反射)の与ダメージを(?P<val>[\d.]+)(?P<unit>%)(?P<dir>強化|増加)"), "BS・HA強化", None),
    (re.compile(r"強壮に強靭の効果を追加"), "プラス効果", "強壮→強靭"),
    (re.compile(r"被ダメージの(?P<val>[\d.]+)%を(?:(?P<dur>[\d.]+)秒間)?蓄積"), "プラス効果", "蓄積"),
    (re.compile(r"獲得Ptに総連撃数の(?P<val>[\d.]+)%加算"), "戦闘外", "獲得Pt"),
    (re.compile(r"^効果無し$"), "その他", "効果無し"),
    (re.compile(r"総回復量(?P<val>[\d.]+)%分の固定ダメージ"), "攻撃", "総回復量固定ダメージ"),
    (re.compile(r"(?:(?P<per>[^\d×、へに]{1,20}?(?:者数|人数))×)?(?P<mu0>無属性で)?(?P<unavoid>回避不可で)?(?P<val>\d+)の?(?P<mu>無属性)?(?P<pen>貫通)?固定ダメージ"
                r"(?:(?:で|を|の)?(?:(?P<tgt>敵(?:全体|単体|\d+体)?)[にへ]?)?追撃)?"), "攻撃", "固定ダメージ"),
    (re.compile(r"(?P<kind2>(?:状態異常|特殊効果)と(?:特殊効果|状態異常)|状態異常|特殊効果|マイナス効果|" + STATUS + r")(?:状態)?になる確率(?:を|が)" + PER + r"(?P<val>[\d.]+)%減少"), "耐性", None),
    (re.compile(r"(?P<per>(?:[^\d×をへに、]|を持つ){1,16}?人数)×(?P<val>[\d.]+)%(?P<kind2>状態異常|特殊効果)になる確率を?減少"), "耐性", None),
    (re.compile(r"被(?P<kind2>状態異常|特殊効果)確率を(?P<val>[\d.]+)%減少"), "耐性", None),
    (re.compile(r"(?P<inflict>状態異常|特殊効果)(?:にする確率|の付与確率)(?:を|が)(?P<val>[\d.]+)%上昇"), "状態異常", None),
    (re.compile(r"(?:(?P<dur>[\d.]+)秒間)?状態異常を除く(?:相手|敵)?へ?のダメージを(?P<val>[\d.]+)%増幅"), "ステータス", "ダメージ増幅"),
    (re.compile(r"(?:(?P<dur>[\d.]+)秒間の?)?(?P<taunt>挑発と)?カウンター(?:を付与)?\((?P<cp>\d+)%の確率で(?P<cb>攻撃力|防御力)(?P<cv>[\d.]+)%反撃\)"), "プラス効果", "カウンター"),
    (re.compile(r"(?:(?P<dur>[\d.]+)秒間の?)?(?P<buff>挑発|阻害|かばう)(?=\(|$)(?:\((?P<detail>[^)]*)\))?"), "プラス効果", None),
    (re.compile(r"一度のBSやHAで受ける.{0,6}?複数回攻撃のダメージが2撃目以降1撃ごとに1撃前より受けるダメージが(?P<val>[\d.]+)%減少"), "プラス効果", "多段攻撃の被ダメージ逓減"),
    (re.compile(r"(?P<ow>BSとHA|BS・HA|BS|HA\d?)の威力(?:を|に)(?P<val>[\d.]+)%(?P<dir>低減|上昇|加算)"), "ステータス", None),
    (re.compile(r"(?P<per>(?:[^\d×をへに、]|を持つ){1,16}?人数)×(?P<val>[\d.]+)%(?:回復量|総回復量)固定ダメージを(?P<dir>強化|低減)"), "攻撃性能", None),
    (re.compile(PER + r"(?:回復量|総回復量)固定ダメージを(?P<val>[\d.]+)%(?P<dir>強化|低減)"), "攻撃性能", None),
    (re.compile(r"HA(?:の)?(?P<hk>コスト|消費ゲージ)を(?P<val>\d+)(?P<dir>減少|増加)"), "HA", None),
    (re.compile(r"(?P<ct>BSCT|HACT)を(?P<val>[\d.]+)秒(?P<dir>減少|短縮|増加)"), "CT", None),
    (re.compile(r"倒された味方人数分敵の奥義pt上昇量を(?P<val>\d+)低減"), "戦闘外", "敵の奥義pt獲得減少"),
    (re.compile(r"ボス襲撃を受けた際の獲得Ptを(?:さらに)?(?P<val>[\d.]+)%減少"), "戦闘外", "被ボス襲撃時の獲得Pt減少"),
    (re.compile(r"獲得Pt(?:が|を)(?P<val>[\d.]+)%(?P<dir>上昇|減少)"), "戦闘外", None),
    (re.compile(r"資金獲得量(?:が|を)(?P<val>[\d.]+)%上昇"), "戦闘外", "資金獲得量上昇"),
    (re.compile(r"与ダメージの?(?P<val>[\d.]+)%分(?:HP)?回復"), "回復", "与ダメージHP回復"),
    (re.compile(r"極みBS(?:\(※ドンパチ専用\))?を解放"), "行動", "極みBS解放"),
    (re.compile(r"(?:自身に対する)?(?:(?P<src>BS・HA|BS|HA)の)?マイナス効果を(?P<prob>\d+)%の確率で無効化し、本来の効果の(?P<val>[\d.]+)%分をプラス効果に転換"), "耐性", "マイナス効果転換"),
    (re.compile(r"直前で使用したヒートコストを回復"), "HA", "直前HAコスト回復"),
    (re.compile(r"攻撃を回避(?!不可)"), "プラス効果", "攻撃回避"),
    (re.compile(r"攻撃を(?:(?P<dur>[\d.]+)秒間)?(?P<mk>回避不可|カウンター無視|反射無視|かばう無視|防御力?無視|貫通)(?:にする|$)"), "攻撃性能", None),
    (re.compile(r"(?:(?P<dur>[\d.]+)秒間の)?防御力(?P<val>[\d.]+)%無視付与"), "攻撃性能", "防御力無視付与"),
    (re.compile(r"(?P<st>" + STATUS + r")(?:の)?(?:成功|付与)(?:確率|率)(?:を|が)(?P<val>[\d.]+)%上昇"), "状態異常", None),
    (re.compile(r"(?:(?P<dur>[\d.]+)秒間の)?(?:反射(?:付与)?\()?被ダメージの(?P<val>[\d.]+)%を攻撃者へ反射\)?"), "プラス効果", "反射"),
    (re.compile(r"に狂乱が発生"), "状態異常", "狂乱発生"),
    (re.compile(r"(?<!人数分)奥義pt(?P<optv>\d+)獲得"), "戦闘外", "奥義pt獲得"),
    (re.compile(r"奥義pt上限を(?P<val>\d+)pt増加"), "戦闘外", "奥義pt上限増加"),
    (re.compile(r"(?:(?P<efrom>(?!味方|全味方|自身)[^のが]{1,10}?)の?敵から)?(?:受ける)?通常攻撃の連撃数増加数を(?P<val>\d+)減少"), "連撃", "被連撃数増加の軽減"),
    (re.compile(r"(?:(?P<dur0>[\d.]+)秒間)?(?P<na>通常攻撃の)?連撃数を(?:(?P<dur>[\d.]+)秒間)?(?P<val>\d+)(?:加算|増加)"), "連撃", "連撃数加算"),
    (re.compile(r"(?P<src>BS・HA|BS|HA)で発動した(?P<x>再起で復帰するHP量|かばうの効果時間)を(?P<val>[\d.]+)(?P<pct>%|秒)低減"), "低減", None),
    (re.compile(r"(?:(?P<gsrc>BS|HA|BS・HA|通常攻撃時)の)?ヒートゲージ上昇量(?:を)?(?:(?P<dur>[\d.]+)秒間)?" + PER + r"(?P<val>[\d.]+)%(?P<gdir>上昇|減少)"), "ゲージ量", "ヒートゲージ獲得量"),
    (re.compile(r"かばう効果による被ダメージの軽減率を(?P<val>[\d.]+)%強化"), "プラス効果", "かばう軽減率強化"),
    (re.compile(r"(?P<per>[^\d×]{1,16}?人数)×(?P<val>[\d.]+)%(?P<stat>" + STAT + r")を?(?P<dir>上昇|減少)"), "ステータス", None),
    (re.compile(r"(?P<per>[^\d×]{1,16}?人数)×(?P<val>[\d.]+)%(?P<ct>BSCT)を?(?P<dir>後退|進行|加速|減速)"), "CT", None),
    (re.compile(r"(?P<nul2>防御力?無視|貫通|回避不可|カウンター無視)の無効付与"), "耐性", None),
    (re.compile(r"攻撃(?:の)?選択(?:の)?対象にならない"), "プラス効果", "攻撃対象外"),
    (re.compile(r"一度のBS・HAで与える.{0,6}?複数回攻撃のダメージが2撃目以降1撃ごとに1撃前より与えるダメージを(?P<val>[\d.]+)%上昇"), "攻撃性能", "多段攻撃の与ダメージ逓増"),
    (re.compile(r"強壮を(?P<val>\d+)増加(?:\(強壮状態でない味方には(?P<v2>\d+)ダメージまでHP減少無効の強壮を付与\))?"), "プラス効果", "強壮増加"),
    (re.compile(r"被貫通攻撃の防御力無視効果を" + PER + r"(?P<val>[\d.]+)%低減"), "耐性", "被貫通攻撃の防御力無視の軽減"),
    (re.compile(r"被ダメージを(?:" + PER + r"(?P<val>[\d.]+)%の確率で)(?:(?P<tgt>[^\d]{1,16}?)(?:の|に))?無効化"), "プラス効果", "被ダメージ無効"),
    (re.compile(r"被ダメージを無効化"), "プラス効果", "被ダメージ無効"),
    (re.compile(r"自パーティの(?P<who>.{1,8}?)キャラクター1体につき自分の(?P<stat>" + STAT + r")が(?P<val>[\d.]+)%(?P<dir>上昇|減少)"), "ステータス", "パーティ人数比例"),
    (re.compile(r"アイテムドロップ率が(?P<val>[\d.]+)%上昇"), "戦闘外", "アイテムドロップ率上昇"),
    (re.compile(r"(?P<grant>貫通|回避不可|防御無視|カウンター無視|反射無視|かばう無視|不死無視)(?:を)?付与"), "攻撃性能", None),
    (re.compile(r"(?P<per>[^\d×を]{1,12}?人数)×(?P<val>[\d.]+)%(?P<ct>BSCT)を(?P<dir>後退|進行|加速|減速)"), "CT", None),
    (re.compile(r"(?P<src2>BS・HA|BS|HA)の(?P<x2>[^をの、]+?)を(?P<val>[\d.]+)%強化"), "強化", None),
    (re.compile(r"(?:(?P<dur>[\d.]+)秒間の)?不死\(" + PER + r"(?P<val>[\d.]+)%で?致死ダメージを(?:HP\d+で)?(?:耐える|耐久)\)"), "プラス効果", "不死"),
    (re.compile(r"再起(?:付与)?\(致死ダメージ時に?(?:HP)?(?P<val>\d+)%で?復帰\)"), "プラス効果", "再起"),
    (re.compile(r"強壮\((?P<val>\d+)ダメージまでHP減少無効\)"), "プラス効果", "強壮"),
    (re.compile(r"(?:(?P<dur>[\d.]+)秒間の)?(?P<prev>状態異常|特殊効果|マイナス効果)予防\([^)]*?(?P<val>\d+)回(?:まで)?(?:無効化?|予防)\)"), "プラス効果", None),
    (re.compile(PER + r"(?P<val>[\d.]+)%(?:分状態異常を?除く全て?の?|の)ダメージ(?:を)?カット"), "プラス効果", "ダメージカット"),
    (re.compile(r"(?P<cure>状態異常|特殊効果)(?:を)?回復"), "回復", None),
    (re.compile(r"(?P<keep>[^はの]+?)はプラス効果解除(?:の(?:影響|効果)を受けない|不可)"), "プラス効果", None),
    (re.compile(r"HAの消費ゲージ増加効果を解除"), "解除", "HAコスト増加解除"),
    # 「状態異常予防・再起解除」「プラス効果解除・再起解除」は並んだもの全部を残す。「〜解除時に」「〜解除後に」は条件なので効果にしない
    (re.compile(r"(?P<rm>" + RM + r"(?:解除)?(?:[・と]" + RM + r"(?:解除(?=[・と]))?)*)(?:を)?(?:(?P<prob>[\d.]+)%で)?解除(?!時|後|直後|された)"), "解除", None),
    (re.compile(r"ボス襲撃時の獲得Ptが(?P<val>[\d.]+)%上昇"), "戦闘外", "ボス襲撃獲得Pt上昇"),
    (re.compile(r"(?P<nullify>(?:" + STATUS + r"|状態異常|特殊効果)(?:[・と](?:" + STATUS + r"|状態異常|特殊効果))*)(?:を)?無効"), "耐性", None),
    (re.compile(r"HPを(?:(?P<dur>[\d.]+)秒間)?(?P<interval>[\d.]+)秒毎に(?:(?P<tgt>[^\d]{1,16}?)[にへ])?(?P<val>[\d.]+)%継続回復"), "回復", "継続回復"),
    (re.compile(r"HP(?:を|が)?(?P<val>[\d.]+)(?P<pct>%)?回復"), "回復", "HP回復"),
    (re.compile(r"最大HP(?P<val>\d+)上昇"), "ステータス", "最大HP上昇（固定値）"),
    (re.compile(r"(?:(?P<dur0>[\d.]+)秒間の?)?(?:(?P<sc>BS・HA|BS|HA|会心時|カウンターの反撃時|有利属性へ|不利属性へ)の)?(?P<stat>(?:" + STAT + r")(?:[と・](?:" + STAT + r"))*)(?:を|が)?(?:(?P<dur>[\d.]+)秒間、?)?" + PER + r"(?P<val>[\d.]+)%分?(?P<each>ずつ)?(?P<dir>上昇|減少|低下)"), "ステータス", None),
    (re.compile(r"(?P<ct>BSCT[・と]HACT|HACT[・と]BSCT|BSCT|HAのCT|HACT)(?:を|が)?(?:(?P<dur>[\d.]+)秒間)?" + PER + r"(?P<val>[\d.]+)%(?P<dir>後退|進行|加速|減速|特殊進行)"), "CT", None),
    (re.compile(r"(?:(?P<dur>[\d.]+)秒間の?)?無敵\((?:受ける(?:攻撃|ダメージ)を|攻撃を?)?(?P<val>\d+)回(?:まで)?(?:無効)?\)"), "プラス効果", "無敵"),
    (re.compile(r"(?:(?P<prob>\d+)%(?:の確率)?で)?(?:(?P<dur>[\d.]+)秒間?(?:行動毎(?P<pact>\d+)ダメージ)?の?(?P<status>" + STATUS + r")|(?P<status2>" + STATUS + r")(?=\(|$|を?付与))(?:を?付与)?"
                r"(?:\((?P<detail>[^)]*)\))?"), "状態異常", None),
    (re.compile(r"(?:(?P<who>自身)の)?HA(?P<no>\d)を発動"), "行動", None),
    (re.compile(r"倒した敵人数分奥義pt(?P<val>\d+)獲得"), "戦闘外", "奥義pt獲得"),
    # 敵の BS・HA の効果値を下げる（例: 敵のBS・HAのBSCT進行を10%低減）
    # 敵の BS・HA・アビリティの効果値を下げる。
    #   こちらへの不利な効果（〜減少・後退・減速・消費ゲージ増加）→ 味方全体：被X（敵src）の軽減
    #   敵自身への有利な効果（〜上昇・進行・加速・発動確率）→ 敵全体：X（src）の低減
    (re.compile(r"敵の(?P<x>BSCT(?:の)?(?:加速|進行|減速|後退)|ヒートゲージ減少)を(?P<val>[\d.]+)(?P<pct>%)?(?:低減|軽減)"), "低減", None),
    (re.compile(r"(?P<src>BS・HA|BS|HA|アビリティ)(?:の|による)(?P<x>[^をの、]+?)を(?P<val>[\d.]+)(?P<pct>%)?(?:低減|軽減)"), "低減", None),
    (re.compile(r"ヒートゲージ(?:を)?" + PER + r"(?P<val>\d+)(?P<dir>減少|上昇|増加)"), "ゲージ", None),
]
SPECIAL_EFFECTS = {"状態異常": {"睡眠", "暗闇", "伝染", "恐怖", "泥酔", "裂傷"}}


def num(s: str) -> str:
    return s.rstrip("0").rstrip(".") if s and "." in s else s  # 7.0 → 7、2.00 → 2、4.5 → 4.5


def parse_effect(text: str) -> dict | None:
    for rx, cat, name in EFFECTS:
        m = rx.search(text)
        if not m:
            continue
        g = {k: v for k, v in m.groupdict().items() if v}
        if "per" in g:  # 「自身の男性の敵人数」→「男性の敵人数」
            g["per"] = re.sub(r"^.*(?:味方|敵)へ|^(?:自身|全味方|味方全体|味方)?の", "", g["per"])
        dur = num(g.get("dur", "") or g.get("dur0", ""))
        if cat == "攻撃" and name in ("前置き修飾の攻撃", "人数比例の攻撃"):
            g["base"] = "攻撃力"
        if cat == "攻撃" and "base" in g:
            mods = g.get("mods", "")
            mdet = "".join(f"（{x}）" for x in re.findall(r"\(([^)]*)\)", mods))  # 不死無視(残HP40%以下の敵の不死を無効)
            mods = re.sub(r"[＆&・での]|連打|\([^)]*\)", "", mods)
            mdet += f"（{g['adet']}）" if "adet" in g else ""
            pmods = re.sub(r"^防御(?=[\d無])", "防御力", g.get("pmods", ""))  # 「防御力50%無視で攻撃力500%攻撃」の前置き
            mods = mods.replace("防御無視", "防御力無視")
            mlist = re.findall(r"強壮貫通|貫通|回避不可|防御力無視|再起無視|カウンター無視|反射無視|かばう無視|不死無視|会心", mods)
            mlist = [x for x in [pmods] if x and x not in mlist] + mlist
            base = "" if g["base"] == "攻撃力" else g["base"]
            name = "・".join(mlist + ([base + g.get("kind", "攻撃")] if base else [])) + ("" if base else g.get("kind", "攻撃"))  # 回避不可・防御力攻撃
            hits = g.get("hits") or g.get("rhits") or g.get("hits2") or g.get("hits3") or g.get("hits4")
            pre = ""
            hm = re.search(r"（残HP([\d.]+)%(以下|未満)の敵の不死を無効）", mdet)
            if hm:  # 敵2体：（敵残HP40%以下）不死無視攻撃 700%
                pre = "" if num(hm.group(1)) == "100" else f"（敵残HP{num(hm.group(1))}%{hm.group(2)}）"  # 100%以下は常時
                mdet = mdet.replace(hm.group(), "")
            name = pre + name
            amount = f"{num(g['val'])}%" + (f"×{g['per']}" if "per" in g else "") + (f"×{hits}回" if hits else "") + mdet
            return {"category": cat, "effect": name, "amount": amount, "duration_s": "", "prob": g.get("prob", ""),
                    "span": m.span(), **({"tgt": g["tgt"]} if "tgt" in g else {})}
        if cat == "BS・HA強化":
            what, attr, unit = g["what"], g.get("attr", ""), g.get("unit", "")
            base = {"無敵": "無敵枚数", "強壮": "強壮値", "不死": "不死確率", "暗闇": "暗闇効果",
                    "骨折": "骨折ダメージ", "反射": "反射ダメージ", "消費ゲージ増加": "HAコスト増加量"}.get(what, what + "時間")
            if attr == "効果時間":
                base = what + "時間"  # 魅了時間・睡眠時間・かばう時間
            if what == "不死" and attr != "発動確率":
                base = "不死効果"
            up = g["dir"] in ("増加", "強化", "上昇")
            d = ("上昇" if up else "低減") if base.endswith("確率") else ("増加" if up else "低減")
            amount = num(g["val"]) + {"%": "%", "回": "回", "秒": "s"}.get(unit, "")
            src = f"（{g['bsrc']}）" if "bsrc" in g else ""
            return {"category": cat, "effect": f"{base}{d}{src}", "amount": amount, "duration_s": "", "prob": "", "span": m.span()}
        if name == "継続回復":
            amount = f"{num(g['val'])}%/{num(g['interval'])}s"
        elif name == "無敵":
            amount = f"{g['val']}回"
        elif "status" in g or "status2" in g:
            name = g.get("status") or g["status2"]
            cat = "特殊効果" if name in SPECIAL_EFFECTS["状態異常"] else "状態異常"
            detail = g.get("detail", "")
            amount = re.sub(r"^行動毎(\d+)ダメージ$", r"\1/行動", detail)
            dm = re.match(r"^([\d.]+)秒間?で(HP)?([\d.]+%?)(?:ダメージ|減少)*(?:と(.*))?$", detail)
            if dm:  # 打撲(10.0秒間で15000ダメージ) / 出血(4.0秒間でHP15%減少)
                dur = num(dm.group(1))
                amount = (dm.group(2) or "") + dm.group(3) + (f"（{dm.group(4)}）" if dm.group(4) else "")
            elif "pact" in g:  # 5.0秒間行動毎30000ダメージの裂傷(…)
                amount = f"{g['pact']}/行動" + (f" （{detail}）" if detail else "")
            elif amount == detail and detail:
                amount = f"（{detail}）"  # 量ではない補足は（）で囲む
        elif name == "パーティ人数比例":
            name, amount = g["stat"] + g["dir"], f"{num(g['val'])}%×{g['who']}の味方人数"
            return {"category": cat, "effect": name, "amount": amount, "duration_s": "", "prob": "", "span": m.span(), "self": True}
        elif "stat" in g:
            name = (g["sc"] + "の" if "sc" in g else "") + g["stat"].replace("と", "・") + g["dir"].replace("低下", "減少")
            amount = f"{num(g['val'])}%" + ("ずつ" if "each" in g else "") + (f"×{g['per']}" if "per" in g else "")
        elif "ct" in g:
            unit = "s" if cat == "CT" and re.search(r"秒(減少|短縮|増加)", m.group()) else "%"
            d = {"減少": "短縮", "増加": "延長"}.get(g["dir"], g["dir"]) if unit == "s" else g["dir"]  # 秒で減らすのは短縮
            name = ("BSCT・HACT" if re.search("[・と]", g["ct"]) else "BSCT" if g["ct"] == "BSCT" else "HACT") + d
            amount = f"{num(g['val'])}{unit}" + (f"×{g['per']}" if "per" in g else "")
        elif name == "カウンター":  # 表示: カウンター 50%（7s）反撃200%（発動確率・持続・反撃の威力）
            amount = f"{g['cp']}%"
            name = "挑発・カウンター" if "taunt" in g else name
            body = (f"{name} {g['cp']}%" + (f"（{dur}s）" if dur else "")
                    + f" {'' if g['cb'] == '攻撃力' else g['cb']}反撃{num(g['cv'])}%")
            return {"category": cat, "effect": name, "amount": amount, "duration_s": dur, "prob": "",
                    "span": m.span(), "body": body, "counter_power": f"{g['cb']}{num(g['cv'])}%"}
        elif "buff" in g:
            name, amount = g["buff"], (f"（{g['detail']}）" if g.get("detail") else "")
        elif "mk" in g:
            name, amount = f"{g['mk'].replace('防御無視', '防御力無視')}付与", ""  # 攻撃を回避不可にする → 回避不可付与
        elif "st" in g:
            name, amount = f"{g['st']}付与確率上昇", f"{num(g['val'])}%"
        elif "nul2" in g:
            name, amount = f"{g['nul2'].replace('防御無視', '防御力無視')}無効", ""
        elif name in ("奥義pt上限増加", "強壮増加"):
            amount = f"+{g['val']}" + (f"（強壮なしなら強壮{g['v2']}）" if "v2" in g else "")
        elif name == "被連撃数増加の軽減":
            ef = g.get("efrom", "")
            ef = "" if ef.endswith("方") or ef in ("自身",) else ef  # 「全味方が敵から」の「味方」は絞り込みではない
            name, amount = name + (f"（敵[{ef}]）" if ef else ""), g["val"]
        elif name == "ヒートゲージ獲得量":
            name += g["gdir"] + (f"（{g['gsrc']}）" if "gsrc" in g else "")
            amount = f"{num(g['val'])}%" + (f"×{g['per']}" if "per" in g else "")
        elif name == "最大HP上昇（固定値）":
            name, amount = "最大HP上昇", f"+{g['val']}"
        elif name == "HP回復":
            amount = num(g["val"]) + ("%" if "pct" in g else "")
        elif name == "蓄積":
            amount = f"{num(g['val'])}%"
        elif name == "獲得Pt":
            amount = f"総連撃数×{num(g['val'])}%"
        elif name in ("被貫通攻撃の防御力無視の軽減", "反射", "かばう軽減率強化", "多段攻撃の与ダメージ逓増", "アイテムドロップ率上昇"):
            amount = f"{num(g['val'])}%" + (f"×{g['per']}" if "per" in g else "")
        elif name == "被ダメージ無効":
            amount, g["prob"] = "", (num(g["val"]) + (f"%×{g['per']}" if "per" in g else "")) if "val" in g else ""
        elif "grant" in g:
            name, amount = f"{g['grant'].replace('防御無視', '防御力無視')}付与", ""
        elif "x2" in g:
            name, amount = f"{g['x2']}強化（{g['src2']}）", f"{num(g['val'])}%"
        elif name == "マイナス効果転換":
            name, amount = name + (f"（{g['src']}）" if "src" in g else ""), f"{num(g['val'])}%"
        elif "inflict" in g:
            name, amount = f"{g['inflict']}付与確率上昇", f"{num(g['val'])}%"
        elif "ow" in g:
            name, amount = f"{g['ow'].replace('と', '・')}威力{g['dir']}", f"{num(g['val'])}%"
        elif cat == "攻撃性能" and "dir" in g:
            name, amount = f"総回復量固定ダメージ{g['dir']}", f"{num(g['val'])}%" + (f"×{g['per']}" if "per" in g else "")
        elif cat == "HA" and "dir" in g:
            # 公式の表記ゆれ: HAコスト＝HAの消費ゲージ（1,2…単位）。ヒートゲージは 100,200…単位
            name, amount = f"HAコスト{g['dir']}", g["val"]
        elif name == "敵の奥義pt獲得減少":
            amount = f"{g['val']}/被撃破"
        elif cat == "戦闘外" and "dir" in g:
            name, amount = f"獲得Pt{g['dir']}", f"{num(g['val'])}%"
        elif "x" in g:
            x, src = g["x"].replace("と", "・").replace("BSCTの", "BSCT"), g.get("src", "")
            x = {"再起で復帰するHP量": "再起の復帰HP", "かばうの効果時間": "かばう効果時間", "強壮による強壮値": "強壮値"}.get(x, x)
            x = re.sub(r"^ヒート(?!ゲージ)", "ヒートゲージ", x)
            x = re.sub(r"^ヒートゲージ増加$", "ヒートゲージ上昇", x)  # 敵自身のゲージ上昇＝敵の有利な効果
            if g.get("pct") == "秒":
                g["pct"] = "s"
            if x.startswith("消費ゲージ"):  # 消費ゲージ＝HAコスト
                x = x.replace("消費ゲージ", "HAコスト")
            if re.search(r"(減少|後退|減速|増加)$", x):
                return {"category": "ゲージ" if "ゲージ" in x else cat, "effect": f"被{x}（敵{{filter}}{src}）の軽減",
                        "amount": num(g["val"]) + g.get("pct", ""), "duration_s": "", "prob": "", "span": m.span(), "side": "味方"}
            return {"category": "ゲージ" if "ゲージ" in x else cat, "effect": f"{x}" + (f"（{src}）" if src else "") + "の低減",
                    "amount": num(g["val"]) + g.get("pct", ""), "duration_s": "", "prob": "", "span": m.span(), "side": "敵"}
        elif name and name.startswith("固定ダメージ"):
            amount = g["val"] + (f"×{g['per']}" if "per" in g else "") + ("（無属性）" if "mu" in g or "mu0" in g else "")
            name = ("回避不可・" if "unavoid" in g else "") + ("貫通" if g.get("pen") else "") + name
        elif "kind2" in g:
            name, amount = f"被{g['kind2'].replace('と', '・')}確率減少", f"{num(g['val'])}%" + (f"×{g['per']}" if "per" in g else "")
        elif name == "不死":
            amount = f"{num(g['val'])}%" + (f"×{g['per']}" if "per" in g else "")
        elif name in ("ダメージ増幅", "多段攻撃の被ダメージ逓減", "被ボス襲撃時の獲得Pt減少", "資金獲得量上昇", "与ダメージHP回復"):
            amount = f"{g['val']}%"
        elif name == "再起":
            amount = f"HP{g['val']}%"
        elif name == "強壮":
            amount = g["val"]
        elif "prev" in g:
            name, amount = f"{g['prev']}予防", f"{g['val']}回"
        elif name == "ダメージカット":
            amount = f"{num(g['val'])}%" + (f"×{g['per']}" if "per" in g else "")
        elif "cure" in g:
            name, amount = f"{g['cure']}回復", ""
        elif "keep" in g:
            # プラス効果解除でのみ消えない。無敵解除などの個別の解除では消える
            keep = re.sub(r"^.*[にへの]", "", g["keep"])  # 「補助タイプの味方へカウンター」→「カウンター」
            name, amount = "プラス効果解除無効（" + "・".join(re.split(r"と|・", keep)) + "）", ""
        elif "rm" in g:
            name, amount = "・".join(dict.fromkeys(re.split(r"[・と]", g["rm"].replace("解除", "")))) + "解除", ""
        elif name == "連撃数加算":
            name = "通常攻撃の連撃数加算" if "na" in g else name
            amount = f"+{g['val']}"
        elif name == "ボス襲撃獲得Pt上昇":
            amount = f"{num(g['val'])}%"
        elif "nullify" in g:
            name, amount = g["nullify"].replace("と", "・") + "無効", ""
        elif name == "無敵→無敵(治癒)":
            amount = f"被攻撃時HP{num(g.get('val') or g.get('v3', ''))}%回復"
        elif "no" in g:
            name, amount = f"HA{g['no']}を発動", ""
        elif name == "奥義pt獲得":
            amount = f"+{g['optv']}" if "optv" in g else f"+{g['val']}/撃破"
        elif cat == "ゲージ" and "dir" in g:
            name = "ヒートゲージ" + ("上昇" if g["dir"] in ("上昇", "増加") else "減少")
            amount = g["val"] + (f"×{g['per']}" if "per" in g else "")
        else:
            amount = f"{num(g['val'])}%" if "val" in g else ""
        return {"category": cat, "effect": name, "amount": amount, "duration_s": dur,
                "prob": g.get("prob", ""), "span": m.span(), **({"tgt": g["tgt"]} if "tgt" in g else {})}
    return None


# ---------------------------------------------------------------- 条件の表記ゆれ
COND_SUBS = [
    (r"(?:の時|のとき|とき)$", "時"),                 # ヒートゲージ500以上のとき → ヒートゲージ500以上時
    (r"(?:度|たび)(?:に)?$", "たび"),                 # 味方が再起する度 → 味方が再起するたび
    (r"^(?:自身の)?(?<!残)HP(?=[\d.]+%)", "残HP"),    # HP50%以上 / 自身の残HP → 残HP
    (r"^自身の残HP", "残HP"),
    (r"^自身が", "自身"),                              # 自身がHA発動時 → 自身HA発動時
    (r"^自パーティの(.+?)キャラクター(\d+)体につき$", r"\1の味方\2体につき"),
]


def ct_name(s: str) -> str:
    return re.sub(r"HACT|HAのCT", "HAのCT", re.sub(r"BSCT", "BSのCT", s))


def normalize_cond(c: str) -> str:
    for a, b in COND_SUBS:
        c = re.sub(a, b, c)
    return c


# 対象と効果の間・効果の後ろに残っても意味を持たない文字（助詞など）
MID_IGNORE_RE = re.compile(r"^(?:の|に|へ|を|が|は|で|、|・|さらに|更に|遅効性の?|自身|効果|対して|敵から|無属性で)+|(?:の|に|へ|を|が|は|で|、)+$")
TAIL_IGNORE_RE = re.compile(r"^(?:を|の|に|で|と|、|。|\)|付与|する|される|発動|可能|状態)+$|^[、。]+|[、。]+$")


# ---------------------------------------------------------------- 1項目
def normalize_or(item: dict) -> dict:
    """二択: 70%で｢A｣または30%で｢B｣ → (70%)敵2体：攻撃 400%＋出血（10s）HP10% or (30%)…"""
    head = normalize_item({**item, "or_branches": None, "item_text_filled": item["item_text_filled"].split("｢")[0] + "攻撃"}, record=False)
    parts, subs = [], []
    for br in item["or_branches"]:
        ns = [normalize_item(x) for x in br["items"]]
        subs.append({"prob": br["prob"], "items": ns})
        chunks, last = [], None
        for n in ns:
            tl = n["target_label"]
            chunks.append(n["body"] if tl == last else f"{tl}：{n['body']}")
            last = tl
        parts.append(f"({num(br['prob'])}%)" + "＋".join(chunks))
    label_cond = "".join(f"〔{c}〕" for c in (head["mode"],) if c)
    return {"mode": head["mode"], "cond": "", "target": {}, "unresolved": any(n["unresolved"] for b in subs for n in b["items"]),
            "note": "", "rule_note": "", "category": "二択", "or_branches": subs, "label": label_cond + " or ".join(parts)}


def normalize_item(item: dict, record: bool = True) -> dict:
    if item.get("or_branches"):
        return normalize_or(item)
    text = item["item_text_filled"]
    for a, b in SYNONYMS:
        text = re.sub(a, b, text)
    mode, mode_raw = "", ""
    mt = MODE_TAIL_RE.search(text)
    if mt:
        mode_raw = mt.group()
        mode = (mt.group(1) or "") + (mt.group(2) or "").replace("部隊", "") + "時"
        text = text[:mt.start()]
    for rx, md in MODE_TAIL_SUBS:
        mt = rx.search(text)
        if mt:
            mode_raw, mode, text = mt.group(), md, text[:mt.start()]
    m = MODE_RE.match(text)
    if m:
        mode_raw = m.group()
        if m["only"]:
            mode = m["only"] + "時"
        elif m["hen"] or m["bare"]:
            mode = f"{m['hen'] or m['bare']}時"
        else:
            mode = m["mode"] + (m["unit"] or "").replace("部隊", "") + "時"  # ドンパチ襲撃時
        text = text[m.end():]
    note = ""
    nm = re.search(r"\((※[^()]*|[^()]*(?:最高値のみ|重複不可|重複可能|最大[\d.]+%)[^()]*)\)$", text)
    if nm:  # (最高値のみ適用) / (本効果による1連合毎の減少値の合計は最大30%)
        note = nm.group(1).lstrip("※").replace("本効果による", "")
        text = text[:nm.start()]
    # 「(和服の特性を持つ味方はさらに+5%上昇)」「(敵陣営より連合Ptの割合が少ないとさらに9%上昇)」は追加の効果（extra）
    extra_raw = ""
    xm = re.search(r"\(([^()]*(?:さらに|更に|は[+＋][\d.]+%)[^()]*|タイマン時は[^()]*継続回復)\)", text)
    if xm:
        extra_raw = xm.group(1)
        text = text[:xm.start()] + text[xm.end():]
    nm = re.search(r"\(戦闘不能者?除く\)$", text)
    if nm:
        note = "／".join(x for x in (note, nm.group()[1:-1]) if x)
        text = text[:nm.start()]
    rule_note = ""
    if re.search(r"最大[\d.]+%", note):  # 1連合毎の減少値の合計は最大30% → ルール
        rule_note, note = note, ""
    target = item["target"]
    for a, b in SYNONYMS:
        target = re.sub(a, b, target)
    target = re.sub(r"^(?:バトル開始時に?|連撃数\d+ごとに|[\d.]+秒間)", "", MODE_RE.sub("", target))
    eff = parse_effect(text)
    # 効果の直前にある対象を使う（「味方が再起するたび味方の…」の前の「味方」は条件側）
    i = -1
    if target and target != "自身":
        i = text.rfind(target, 0, eff["span"][0]) if eff else text.find(target)
    if eff and i >= eff["span"][0]:  # 対象が効果の途中にある（HPを6秒間1秒毎に味方全体に…）
        i = -1
    cond = text[:i] if i > 0 else ""
    if i < 0 and eff:  # 対象が本文に無い（自身・引継ぎ）ときは効果の前までを条件とみなす
        head = text[:eff["span"][0]]
        cond = re.sub(r"(自身|全味方|味方全体|敵.{0,4})(?:に|へ|の|は|が)*$", "", head)
    cond_raw = cond
    # 対象と効果の間に残った文字。確率と持続は効果に入れ、残りは leftover で見えるようにする
    mid = text[i + len(target):eff["span"][0]] if eff and i >= 0 else ""
    dm = re.search(r"([\d.]+)秒間$", cond)
    if eff and dm and not eff["duration_s"]:  # 「60%の確率で4秒間自身の防御力を〜」
        eff["duration_s"], cond = num(dm.group(1)), re.sub(r"(?:自身)?[のにへ]$", "", cond[:dm.start()])
    if mid and not eff["prob"]:
        m2 = re.search(r"(?:([^\d×へに]{1,16}?人数)×)?([\d.]+)%(?:の確率)?で", mid)
        if m2:
            eff["prob"] = num(m2.group(2)) + (f"%×{m2.group(1)}" if m2.group(1) else "")
            mid = mid[:m2.start()] + mid[m2.end():]
    m2 = re.search(r"([^\d×へに]{1,20}?(?:人数|者数))×$", mid)  # 不死状態の味方人数×強壮 / 味方技属性人数×16%で封印
    if m2:
        if eff["prob"]:
            eff["prob"] += ("" if "%" in eff["prob"] else "%") + "×" + m2.group(1)
        else:
            eff["amount"] += "×" + m2.group(1).lstrip("の")
        mid = mid[:m2.start()]
    m2 = re.search(r"(?:ランダムに)?(\d+)回", mid)  # 敵ランダムに4回防御力無視の攻撃力350%攻撃
    if m2 and eff["category"] == "攻撃" and "回" not in eff["amount"]:
        eff["amount"] += f"×{m2.group(1)}回"
        mid = mid[:m2.start()] + mid[m2.end():]
    m2 = re.search(r"^[のにへがを]?(BS・HAで.+?際|迎撃部隊編成時|バトル開始時)に?$", mid)  # 対象の後ろに書かれた条件
    if m2 and not cond:
        cond, mid = m2.group(1), ""
    if mid and not eff["duration_s"]:
        m2 = re.search(r"([\d.]+)秒間?の?、?$", mid)
        if m2:
            eff["duration_s"], mid = num(m2.group(1)), mid[:m2.start()]
    pm = re.search(r"(?:([^\d×]{1,16}?人数)×)?([\d.]+)%の確率で?", cond)
    cond_prob = ""
    if pm and eff and not eff["prob"]:
        cond_prob = num(pm.group(2)) + (f"%×{pm.group(1)}" if pm.group(1) else "")  # 発動の確率（条件側）
        cond = cond[:pm.start()] + cond[pm.end():]
    cond = re.sub(r"^の|[にでは、の]+$", "", cond).strip()
    cond = re.sub(r"(?:自身|味方|全味方)が$|^自PT$|^さらに", "", cond)
    cond = re.sub(r"(?:自身が?)?発動した味方へ適用する$", "", cond)  # 自身が発動した味方へ適用するBS・HAの無敵
    cond = re.sub(r"(?:BS・HAで)?自身が(?:BS・HAで)?(状態異常|特殊効果|マイナス効果)(?:か(状態異常|特殊効果))?の対象になっ?(?:た時|たとき|るたび)",
                  lambda m: "自身被" + m.group(1) + (f"・{m.group(2)}" if m.group(2) else "") + "時", cond)
    cond = normalize_cond(cond)
    pc = re.match(r"^自パーティの(.+?)キャラクター1体につき$|^(.+?)の味方1体につき$", cond)
    if pc and eff and eff["amount"].endswith("%"):  # 自パーティの体属性キャラクター1体につき → 5%×体属性の味方人数
        eff["amount"] += f"×{pc.group(1) or pc.group(2)}の味方人数"
        cond = ""
    if cond_prob and not cond:
        eff["prob"], cond_prob = cond_prob, ""
    tp = target_parts(target)
    if eff and target and re.search(r"敵$", target) and text.startswith(target + "に対して"):
        # 出血状態の敵に対して攻撃力が34%上昇 → 〔出血状態の敵に対して〕自身
        cond = target + "に対して"
        tp = {"side": "自身", "filter": "", "count": "", "select": "", "text": ""}
    pm2 = re.match(r"^(?P<c>.+?部隊)に対して(?P<sel>(?:BSCT|CT|攻撃力|防御力|速度|HP|残HP)の(?:高い|低い))?(?P<cnt>\d+体|全体)", text)
    if eff and pm2:
        # 開幕BSが3人以上の襲撃・迎撃部隊に対してBSCTの高い3体の… → 〔開幕BSが3人以上の襲撃・迎撃部隊〕敵3体(BSCT高)
        c = pm2["c"]  # 前に付いたモードや挟まった対象（〜の味方の）は落とす
        c = c[c.find("敵部隊の開幕") if "敵部隊の開幕" in c else max(c.find("開幕"), 0):]
        cond = ""
        tp = target_parts((pm2["sel"] or "") + "敵" + pm2["cnt"])
        both = re.match(r"^敵部隊の開幕BSが(\d+)人以上・味方部隊の開幕BSが(\d+)人以上の部隊$", c)
        one = re.match(r"^開幕BSが(\d+)人以上の", c)
        if both:  # 条件を満たす部隊だけが対象（敵味方の両方）
            tp = {**tp, "side": "敵味方", "filter": f"開幕BS 敵{both.group(1)}人以上・味方{both.group(2)}人以上"}
        elif one:  # 開幕BSが3人以上の（敵）部隊だけが対象
            tp = {**tp, "filter": f"開幕BS{one.group(1)}人以上"}
        else:
            cond = c
    if eff and target and re.search(re.escape(target) + r"が(?:存在|いる|生存)", text[:eff["span"][0]]):
        tp = {"side": "自身", "filter": "", "count": "", "select": "", "text": ""}  # 「挑発状態の味方が存在する場合に」は条件
    if eff and not tp["side"] and eff["category"] not in ("戦闘外",) and not item.get("target"):
        tp = {"side": "自身", "filter": "", "count": "", "select": "", "text": ""}
    if eff and eff.get("tgt"):  # 効果の中に書かれた対象（被ダメージを30%の確率で補助タイプの味方の無効化）
        tp = target_parts(eff["tgt"])
    if eff and eff["category"] == "BS・HA強化" and tp["side"] == "敵" and not tp["count"]:
        tp = {**tp, "count": "全体"}  # 敵の BS・HA の効果を弱める → 敵全体
    if eff and eff.get("self"):
        tp = {"side": "自身", "filter": "", "count": "", "select": "", "text": ""}
    if eff and tp["side"] == "自身":
        hm = re.search(r"(味方(?:攻撃|防御|回復|補助)タイプ|味方全体|全味方|敵全体|敵単体|敵\d体)(?:に|へ)$", text[:eff["span"][0]])
        if hm:  # 「〜の対象になった時味方補助タイプへ6秒間の無敵」: c_cleansing_01 が拾えなかった対象
            tp = target_parts(hm.group(1))
            cond = cond.replace(hm.group(), "") if cond else cond
        elif eff["category"] in ("状態異常", "特殊効果") and re.search(r"攻撃時", cond or text[:eff["span"][0]]):
            tp = {"side": "敵", "filter": "", "count": "1体", "select": "", "text": ""}  # 通常攻撃時に封印付与 → 殴った相手
    if eff and cond and eff["prob"] and not cond_prob and re.search(re.escape(eff["prob"]) + r"(?:\.0)?%の確率で", text):
        cond_prob, eff["prob"] = eff["prob"], ""  # 通常攻撃時22%の確率で封印付与 → 〔通常攻撃時(22%)〕
    if eff and eff["effect"] == "通常攻撃の連撃数加算" and not tp["side"]:
        tp = {**tp, "side": "自身"}
    if eff and "×" in eff["amount"] and tp.get("text") and tp["text"] in eff["amount"] and text.find(tp["text"]) >= eff["span"][0]:  # 攻撃タイプの敵の人数×10% → 本人に掛かる
        tp = {"side": "自身", "filter": "", "count": "", "select": "", "text": ""}
    if eff and eff["category"] == "戦闘外":
        tp = {"side": "", "filter": "", "count": "", "select": "", "text": ""}
    if eff and eff["effect"] == "連撃数加算":  # 戦闘中に部隊で溜まる（戦闘上の効果）。「通常攻撃の連撃数加算」はキャラ本人の性能なので対象のまま
        tp = {"side": "編成", "filter": "", "count": "", "select": "", "text": ""}
    if cond and cond == tp.get("filter"):
        cond = ""  # 絞り込みの語が条件にも残ったもの
    if eff and eff["category"] != "戦闘外" and not tp["side"]:  # 対象が読めないもの。（戦闘外）とは表示しない
        tp = {**tp, "side": "味方" if target.endswith("味方") else "自身"}
    if eff and eff.get("side"):  # 敵の BS・HA の効果を下げる系: 絞り込みは効果名へ、対象は陣営全体
        src_filter = f"[{tp['filter']}]" if tp["side"] == "敵" and tp["filter"] else ""
        eff["effect"] = eff["effect"].replace("{filter}", src_filter)
        tp = {**tp, "side": eff["side"], "count": "全体", "filter": "" if eff["side"] == "味方" else tp["filter"], "select": ""}
    if eff and eff["category"] == "ゲージ":
        # ヒートゲージは陣営共通。「敵の BS・HA による減少を軽減」は味方のゲージを守る効果
        side = eff.get("side") or ("味方" if tp["side"] != "敵" else "敵")
        tp = {"side": "編成" if side == "味方" else "敵編成", "filter": "", "count": "", "select": "", "text": ""}
    # 表示の CT 名: HACT はヒートアクションそのものと紛れるので「HAのCT」、そろえて「BSのCT」（内部の照合は BSCT のまま）
    cond, tp = ct_name(cond), {**tp, "select": ct_name(tp.get("select", ""))}
    if eff:
        eff["effect"] = ct_name(eff["effect"])
    if eff and eff["effect"] == "獲得Pt上昇":
        # 獲得Ptは2種類: ボス襲撃（ボス強襲・ボス闇討を含む）で得る分と、戦闘（襲撃部隊の攻撃時）で得る分
        if "ボス襲撃時" in cond:
            eff["effect"], cond = "ボス襲撃の獲得Pt上昇", cond.replace("ボス襲撃時", "")
        elif cond == "攻撃時":
            eff["effect"], cond = "戦闘の獲得Pt上昇", ""
    leftover = []
    if eff:  # どこにも使わなかった原文。捨てずに leftover と表示の末尾（＋原文「…」）に残す
        used_mid = pm2 or eff.get("tgt") or eff.get("side") or tp["side"] == "自身" and not item["target"]
        rest_mid = "" if used_mid else MID_IGNORE_RE.sub("", mid)
        rest_tail = TAIL_IGNORE_RE.sub("", text[eff["span"][1]:])
        leftover = [x for x in (rest_mid, rest_tail) if x]
    extras = []
    if eff and extra_raw:
        xa = re.match(r"^(?P<f>.+?)(?:の特性を持つ|の)?(?P<side>味方|敵)は(?:さらに|更に)?[+＋]?(?P<val>[\d.]+)%(?:上昇|増幅|減速|加速|減少|短縮|増加)$", extra_raw)
        xb = re.match(r"^(?P<md>ドンパチで)?(?:敵陣営|相手)よりも?連合Ptの割合が(?:少ない|低い)(?:と|場合は)(?:さらに|更に)?(?P<val>[\d.]+)%上昇$", extra_raw)
        # (ドンパチ・救援イベント時は更に9%上昇) (究極闘技時は更に35%上昇) (タイマン時は更に25000の追加固定ダメージ)
        xd = re.match(r"^(?P<mode>ドンパチ・救援イベント|ドンパチ・タイマン|ドンパチ|タイマン|究極闘技)時は(?:さらに|更に)(?P<val>[\d.]+)(?:(?P<pct>%)(?:上昇|加速)|の追加固定ダメージ)$", extra_raw)
        # (タイマン時は4.0秒間0.5秒毎に60%継続回復) は元の量の代わり
        xe = re.match(r"^タイマン時は(?P<dur>[\d.]+)秒間(?P<iv>[\d.]+)秒毎に(?P<val>[\d.]+)%継続回復$", extra_raw)
        # (ドンパチ・タイマン時に東城会の特性を持つ味方3人以上で回数を+2増加、4人以上でさらに回数を+2増加)
        #   → 4回が 3人以上で6回、4人以上で8回（段階ごとに1つ）
        xc = re.match(r"^(?:(?P<mode>ドンパチ・タイマン|ドンパチ|タイマン)時に)?(?P<f>.+?)の特性を持つ味方(?P<n1>\d+)人以上で回数を\+(?P<a1>\d+)増加、"
                      r"(?P<n2>\d+)人以上でさらに回数を\+(?P<a2>\d+)増加$", extra_raw)
        hm = re.search(r"×(\d+)回$", eff["amount"])
        if xa:
            extras = [{"filter": xa["f"], "mode": "", "cond": "", "amount": f"{num(xa['val'])}%", "label": f"{xa['f']}：さらに +{num(xa['val'])}%"}]
        elif xb:
            md = "ドンパチ時" if xb["md"] else ""
            extras = [{"filter": "", "mode": md, "cond": "劣勢時(割合)", "amount": f"{num(xb['val'])}%",
                       "label": f"{'〔' + md + '〕' if md else ''}〔劣勢時(割合)〕さらに +{num(xb['val'])}%"}]
        elif xd:
            amt = num(xd["val"]) + (xd["pct"] or "")
            extras = [{"filter": "", "mode": f"{xd['mode']}時", "cond": "", "amount": amt, "label": f"〔{xd['mode']}時〕さらに +{amt}"}]
        elif xe:
            amt = f"{num(xe['val'])}%/{num(xe['iv'])}s"
            extras = [{"filter": "", "mode": "タイマン時", "cond": "", "amount": amt, "replace": True, "label": f"〔タイマン時〕（{num(xe['dur'])}s）{amt}"}]
        elif xc and hm:
            md = f"{xc['mode']}時" if xc["mode"] else ""
            hits = int(hm.group(1))
            for n, add in ((xc["n1"], int(xc["a1"])), (xc["n2"], int(xc["a1"]) + int(xc["a2"]))):
                c = f"{xc['f']}の味方{n}人以上"
                amt = eff["amount"][:hm.start()] + f"×{hits + add}回"
                extras.append({"filter": "", "mode": md, "cond": c, "amount": amt, "replace": True,
                               "label": f"{'〔' + md + '〕' if md else ''}〔{c}〕×{hits + add}回"})
        else:
            leftover.append(extra_raw)  # 形が読めないものは表示に残す
    out = {"mode": mode, "cond": cond, "target": tp, "unresolved": eff is None, "note": note, "rule_note": rule_note}
    if leftover:
        out["leftover"] = "／".join(leftover)
    if extras:
        out["extras"] = extras
    if eff and tp["side"] == "敵" and not tp["count"] and re.search(r"ランダムに\d+回", text):
        tp = {**tp, "select": "ランダム"}  # 敵をランダムに4回攻撃 → 敵(ランダム)
        out["target"] = tp
    if eff:
        out.update({k: eff[k] for k in ("category", "effect", "amount", "duration_s", "prob")})
    if eff and eff["effect"].startswith("被連撃数増加の軽減"):  # 受ける側の効果なので条件にする
        eff["effect"] = out["effect"] = eff["effect"][1:]
        extra_cond = "自身被攻撃時" if tp["side"] == "自身" else "被攻撃時"
    else:
        extra_cond = ""
    out["cond_prob"] = cond_prob
    label_cond = "".join(f"〔{c}〕" for c in (mode, cond + ((f"({cond_prob})" if "%" in cond_prob else f"({cond_prob}%)") if cond_prob else ""), extra_cond) if c)
    out["cond2"] = extra_cond
    if eff:
        sep = "" if eff["duration_s"] else " "
        body = eff.get("body") or eff["effect"] + (f"（{eff['duration_s']}s）" if eff["duration_s"] else "") + (sep + eff["amount"] if eff["amount"] else "")
        body += (f" ({eff['prob']})" if "%" in eff["prob"] else f" ({eff['prob']}%)") if eff["prob"] else ""
        # ※の注記（最高値のみ適用・重複不可・狂乱の発生条件など）はルール。表示しない（note に残す）
    else:
        body = "（未対応）" + text
    out["body"], out["target_label"] = body, target_label(tp)
    out["label"] = f"{label_cond}{target_label(tp)}：{body}"
    for x in extras:  # ／ 和服：さらに +5% 　／〔劣勢時(割合)〕さらに +9% 　／〔ドンパチ・タイマン時〕〔東城会の味方3人以上〕×6回
        out["label"] += f" ／{x['label']}"
    if leftover:
        out["label"] += f" ＋原文「{out['leftover']}」"
    if eff and eff["effect"] == "効果無し":
        out["label"] = "効果無し"
    if record and eff:
        ex = (item["item_text_filled"], out["label"])
        record_term("効果", text[eff["span"][0]:eff["span"][1]], eff["effect"], *ex)
        record_term("対象", item.get("target", ""), out["target_label"], *ex)
        if cond_raw.strip() or cond:
            record_term("条件", cond_raw, cond, *ex)
        if mode_raw:
            record_term("モード", mode_raw, mode, *ex)
    return out


# ---------------------------------------------------------------- 表記ゆれ対応表（原文の言い回し → 正規化後）
# normalize_item を通るたびに記録し、c_cleansing_01 が normalize_terms.csv に書き出す
TERMS: dict[tuple[str, str, str], list] = {}
TERM_FIELDS = ["kind", "normalized", "raw", "count", "example_raw", "example_label"]
TERM_KINDS = ["言い換え", "モード", "条件", "対象", "効果"]


def record_term(kind: str, raw: str, norm: str, ex_raw: str, ex_label: str) -> None:
    k = (kind, re.sub(r"\d+(?:\.\d+)?", "n", raw.strip()), norm)
    if k in TERMS:
        TERMS[k][0] += 1
    else:
        TERMS[k] = [1, ex_raw, ex_label]


def term_rows() -> list[dict]:
    rows = [{"kind": "言い換え", "normalized": b, "raw": a, "count": "", "example_raw": "", "example_label": ""}
            for a, b in SYNONYMS]
    rows += [{"kind": "条件の言い換え", "normalized": b, "raw": a, "count": "", "example_raw": "", "example_label": ""}
             for a, b in COND_SUBS]
    for (kind, raw, norm), (cnt, ex_raw, ex_label) in sorted(
            TERMS.items(), key=lambda kv: (TERM_KINDS.index(kv[0][0]), kv[0][2], -kv[1][0], kv[0][1])):
        rows.append({"kind": kind, "normalized": norm, "raw": raw, "count": cnt, "example_raw": ex_raw, "example_label": ex_label})
    return rows


# ---------------------------------------------------------------- JSON に書く形
# 正規化しないスキル枠（奥義は master_ougi、ゲージ上昇の枠は数値だけ）
SKIP_GROUPS = {"奥義", "ゲージ上昇条件", "ゲージ上昇量"}
TARGET_KEYS = ("side", "filter", "count", "select", "exclude_self")
EFFECT_KEYS = ("category", "effect", "amount", "duration_s", "prob")


def to_json(item: dict) -> dict:
    """c_cleansing_01 の 1 項目 → JSON の "normalized"。未対応は unresolved=true で label に原文を残す"""
    n = normalize_item(item)
    out = {"label": n["label"], "unresolved": n["unresolved"], "mode": n["mode"]}
    if n.get("or_branches"):
        out["category"] = "二択"
        out["or_branches"] = [{"prob": b["prob"], "items": [to_json(x) for x in br["items"]]}
                              for b, br in zip(n["or_branches"], item["or_branches"])]
        return out
    out["cond"] = [c for c in (n["cond"], n.get("cond2", "")) if c]
    out["cond_prob"] = n.get("cond_prob", "")
    out["target"] = {k: n["target"].get(k, "" if k != "exclude_self" else False) for k in TARGET_KEYS}
    if n["target"].get("also_self"):
        out["target"]["also_self"] = True  # 「自身と残HPの低い味方1体」
    out.update({k: n.get(k, "") for k in EFFECT_KEYS})
    out["note"], out["rule_note"] = n["note"], n["rule_note"]
    if n.get("leftover"):
        out["leftover"] = n["leftover"]  # 読み切れなかった原文の一部（label の末尾にも出す）
    if n.get("extras"):
        # replace=True は元の量の代わり（回数が増えた版）、無いものは元の量に足す分
        out["extras"] = [{k: x.get(k, "") for k in ("filter", "mode", "cond", "amount")} | {"replace": bool(x.get("replace"))} for x in n["extras"]]
    return out


if __name__ == "__main__":
    import json
    import sys

    sample = json.load(open(sys.argv[1], encoding="utf-8"))
    for group, variant, chara, slot, it in sample:
        if group in ("奥義", "ゲージ上昇条件", "ゲージ上昇量"):
            print(f"[{group}] {chara}\n  原文: {it['item_text']}\n  → 正規化しない（{'奥義マスタで扱う' if group == '奥義' else '極みゲージの設定値'}）\n")
            continue
        n = normalize_item(it)
        print(f"[{group}{'・' + variant if variant != '通常' else ''}] {chara}\n  原文: {it['item_text']}\n  → {n['label']}")
        print(f"     category={n.get('category', '')} effect={n.get('effect', '')} amount={n.get('amount', '')} "
              f"dur={n.get('duration_s', '')} prob={n.get('prob', '')} mode={n['mode']} cond={n['cond']} "
              f"target={ {k: v for k, v in n['target'].items() if v and k != 'text'} }\n")
