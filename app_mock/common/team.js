// 編成シミュレーションの共通ロジック（A: vanilla と B: Preact で共有。C は同じことを SQL でやる）
// 決まっていること:
//   - 「AとBの特性を持つ」の と/・/または はすべて OR（どちらかを持っていればよい）
//   - 同じカード（character_cd）は1つの編成に1枚まで
//   - ストーリー：リーダー含め4体＋助っ人1体。助っ人だけは自分の編成と同じカードでもよい
//   - ドンパチ：襲撃編成と迎撃編成をまたいでも同じカードは使えない
//   - タイマン：編成の中では重複不可、襲撃編成と迎撃編成の間では重複してよい
//   - ヒートゲージは陣営で1本（編成共通）。ヒートゲージを増減・軽減する効果はキャラ個人ではなく「編成全体」に出す
//   - ドンパチは襲撃編成と迎撃編成をセットで組む。奥義のレベルと、ボス襲撃の獲得Ptなど戦闘外の効果は2編成の合算
// 仮置き（要確認）:
//   - リーダースキルはリーダー（1枠目）の分だけ効く。助っ人のLSは効かず、アビリティは効く
//   - 常時効果の対象はリーダースキルとアビリティ。BS/HA は「発動したら」の一覧として別に出す
//   - タイマンもドンパチと同じ5体
//   - 奥義のレベル＝セット（10体）の中でその奥義を持つキャラの数（最大Lv5）
//   - エクストラアビリティは EX1 Lv1 → … → EX1 最大Lv → EX2 Lv1 → … の順に解放する（解放段階で指定）
//     サイトには最大Lv時の値しかないので、途中のLvは「値は最大Lv時」として条件付き扱い

export const TEAM_SIZE = 5;
export const TYPE_NAME = { 攻撃: "攻", 防御: "防", 回復: "回", 補助: "補" };
// group が同じ編成どうしは、同じカードを使えない
export const MODES = [
  { id: "story", label: "ストーリー", helper: 4, group: "story" },
  { id: "dp_atk", label: "ドンパチ襲撃", group: "dp" },
  { id: "dp_def", label: "ドンパチ迎撃", group: "dp" },
  { id: "tm_atk", label: "タイマン襲撃", group: "tm_atk" },
  { id: "tm_def", label: "タイマン迎撃", group: "tm_def" },
];
export const FORMATIONS = MODES;
export const modeById = (id) => MODES.find((m) => m.id === id);
export const slotLabel = (fid, i) => (i === 0 ? "★リーダー" : modeById(fid).helper === i ? "助っ人" : `枠${i + 1}`);
export const emptyForms = () => Object.fromEntries(MODES.map((m) => [m.id, Array(TEAM_SIZE).fill(null)]));

// forms: { 編成id: [cd|null × 5] }。置けないときは理由の文を返す（置けるなら ""）
export function checkPlace(forms, fid, idx, cd, nameOf = (x) => x) {
  const f = modeById(fid);
  if (f.helper === idx) return "";
  const team = forms[fid] || [];
  if (team.some((x, i) => x === cd && i !== idx && i !== f.helper)) return `${nameOf(cd)} はこの編成にもう入っています（同じカードは1枚まで）`;
  for (const other of MODES) {
    if (other.id === fid || other.group !== f.group) continue;
    if ((forms[other.id] || []).some((x, i) => x === cd && i !== other.helper))
      return `${nameOf(cd)} は${other.label}編成に入っています（襲撃と迎撃で同じカードは使えません）`;
  }
  return "";
}

// 効果の mode（例: ドンパチ・タイマン時 / ドンパチ襲撃時 / 襲撃時）が選んだモードで効くか
export function modeApplies(effMode, modeId) {
  if (!effMode) return true;
  if (modeId === "story") return false;
  const isDp = modeId.startsWith("dp");
  const isAtk = modeId.endsWith("atk");
  const hasDp = effMode.includes("ドンパチ"), hasTm = effMode.includes("タイマン");
  if ((hasDp || hasTm) && !((isDp && hasDp) || (!isDp && hasTm))) return false;
  if (effMode.includes("襲撃") && !isAtk) return false;
  if (effMode.includes("迎撃") && isAtk) return false;
  return true;
}

// 対象の絞り込み（filter）がキャラに当てはまるか → true / false / null（静的に判定できない）
export function filterMatch(filter, ch) {
  if (!filter) return true;
  let m;
  if ((m = filter.match(/^(攻撃|防御|回復|補助)タイプ(以外)?$/))) {
    const hit = ch.type === TYPE_NAME[m[1]];
    return m[2] ? !hit : hit;
  }
  if ((m = filter.match(/^(心|技|体|陽|陰)属性(以外)?$/))) {
    const hit = ch.zokusei === m[1];
    return m[2] ? !hit : hit;
  }
  if (filter === "女性") return ch.sex === "F";
  if (filter === "男性") return ch.sex === "M";
  if (/状態$|中$|開幕|BS|HA|HP/.test(filter)) return null;
  const parts = filter.split(/と|・|または|、/).filter(Boolean);
  const has = (p) => ch.traits.includes(p);
  if (!parts.every((p) => KNOWN_TRAITS.has(p) || /タイプ|属性|性$/.test(p))) return null;
  const test = (p) => (/タイプ|属性|性$/.test(p) ? filterMatch(p, ch) : has(p));
  return parts.some(test);
}
export const KNOWN_TRAITS = new Set();
export function registerTraits(charas) {
  for (const c of charas) for (const t of c.traits) KNOWN_TRAITS.add(t);
}

// 通常/絶技の選択：絶技開眼は枠ごとの上書き（アビリティ1は開眼・奥義は未開眼 のように枠ごとに選べる）
// zetsugi: 既定（true＝絶技がある枠は全部開眼）、zMap: { 枠: true/false } で枠ごとに上書き
export const baseSlot = (s) => s.slot.replace("絶技", "");
export function pickSkills(ch, zetsugi, zMap = null) {
  const bySlot = new Map();
  for (const s of ch.skills) {
    const base = baseSlot(s);
    const cur = bySlot.get(base);
    const want = (zMap && base in zMap ? zMap[base] : zetsugi) ? "絶技" : "通常";
    if (!cur || (s.variant === want && cur.variant !== want)) bySlot.set(base, s);
  }
  return [...bySlot.values()];
}
// 絶技開眼できる枠（絶技版がある枠）
export const zetsugiBases = (ch) => [...new Set(ch.skills.filter((s) => s.variant === "絶技").map(baseSlot))];
// 奥義：2つ持つキャラは どちらか一方（ougi＝使う枠。未指定なら1つ目）
export function ougiChoices(ch, zetsugi, zMap = null) {
  return pickSkills(ch, zetsugi, zMap).filter((s) => s.group === "奥義").sort((a, b) => baseSlot(a).localeCompare(baseSlot(b)));
}
export function chosenOugi(ch, zetsugi, mo = {}) {
  const xs = ougiChoices(ch, zetsugi, mo?.z);
  return xs.find((s) => baseSlot(s) === mo?.ougi) || xs[0] || null;
}

export function parseAmount(a) {
  const m = (a || "").match(/^\+?(?:HP)?(-?\d+(?:\.\d+)?)(.*)$/);
  return m ? { n: parseFloat(m[1]), unit: m[2].trim() } : null;
}

// team: [chara|null] × TEAM_SIZE（0番がリーダー）
// エクストラアビリティ：EX(1)→EX(2)→EX(3) の順に、各Lvを1つずつ解放する
export function exSkills(ch) {
  return ch.skills.filter((s) => s.group === "エクストラアビリティ")
    .sort((a, b) => a.slot.localeCompare(b.slot)).map((s) => ({ s, max: Number(s.level) || 1 }));
}
export const exMaxStage = (ch) => exSkills(ch).reduce((n, x) => n + x.max, 0);
// 解放段階 → 各EXの解放Lv（stage が null/undefined なら全部解放）
export function exLevels(ch, stage) {
  let rest = stage == null ? Infinity : stage;
  return new Map(exSkills(ch).map(({ s, max }) => { const lv = Math.min(rest, max); rest -= lv; return [s, { lv, max }]; }));
}
export function exStageLabel(ch, stage) {
  const xs = [...exLevels(ch, stage).entries()];
  if (!xs.length) return "";
  return xs.map(([s, { lv, max }]) => `${s.slot.replace("エクストラアビリティ", "EX")}${lv ? `Lv${lv}/${max}` : "未"}`).join(" ");
}

// ヒートゲージは陣営共通（味方・自身のヒートゲージ増減は編成全体の効果として扱う）
// 対象が「編成」のもの（ヒートゲージの増減・連撃数加算）も同じ
export const isSharedGauge = (e) => e.side === "編成" || /ヒートゲージ/.test(e.effect) && (e.side === "自身" || e.side.startsWith("味方"));
const howOf = (e) => (e.cond || e.cond_prob ? "条件付き" : e.duration_s ? "時限" : "");

// 返り値: members[i] = { ch, passive: [{e, from, how}], active: [...] }
//         shared = 編成全体（ヒートゲージ）, offField = 戦闘外（ボス襲撃の獲得Ptなど）, enemy = 敵への効果
// memberOpts[i] = { ex: EX解放段階|null, z: { 枠: 開眼する? }|null, ougi: 使う奥義の枠|null }
export function simulate(team, { modeId = "dp_atk", zetsugi = true, memberOpts = [], exStages = [] } = {}) {
  const members = team.map((ch) => (ch ? { ch, passive: [], active: [] } : null));
  const enemy = [], shared = [], offField = [];
  team.forEach((src, i) => {
    if (!src) return;
    const mo = memberOpts[i] || {};
    const ex = exLevels(src, mo.ex !== undefined ? mo.ex : exStages[i]);
    for (const s of pickSkills(src, zetsugi, mo.z)) {
      const exLv = ex.get(s);
      if (exLv && exLv.lv === 0) continue;  // 未解放のエクストラアビリティ
      const exNote = exLv && exLv.lv < exLv.max ? `EX Lv${exLv.lv}（値はLv${exLv.max}時）` : "";
      const passive = s.group === "アビリティ" || !!exLv || (s.group === "リーダースキル" && i === 0);
      const active = s.group === "バトルスキル" || s.group === "ヒートアクション";
      if (!passive && !active) continue;
      for (const e of s.effects) {
        if (!modeApplies(e.mode, modeId)) continue;
        const from = { pos: i, name: src.name, skill: s.name, group: s.group, exNote };
        const bucket = passive ? "passive" : "active";
        if (e.scope === "戦闘外") { if (passive) offField.push({ e, from, how: [howOf(e), exNote].filter(Boolean).join("・") }); continue; }
        if (isSharedGauge(e)) {
          if (e.side !== "自身" && e.filter && !team.some((d) => d && filterMatch(e.filter, d) !== false)) continue;  // 対象が1人もいなければ出さない
          shared.push({ e, from, bucket, how: [howOf(e) || (e.filter ? `${e.filter}が対象` : ""), exNote].filter(Boolean).join("・") });
          continue;
        }
        if (e.side.startsWith("敵")) {
          enemy.push({ e, from, bucket });
          if (!e.side.startsWith("敵味方")) continue;
        }
        team.forEach((dst, j) => {
          if (!dst) return;
          let how = "";
          if (e.side === "自身") { if (i !== j) return; }
          else if (e.side.startsWith("味方") || e.side.startsWith("敵味方")) {
            if (e.exclude_self && i === j) return;
            const ok = filterMatch(e.filter, dst);
            if (ok === false) return;
            if (ok === null) how = "対象要確認";
            if (e.count && e.count !== "全体") how = how || `${e.count}${e.select ? "(" + e.select + ")" : ""}のみ`;
          } else return;
          if (e.cond || e.cond_prob) how = how ? how + "・条件付き" : "条件付き";
          else if (e.duration_s) how = how ? how + "・時限" : "時限";
          if (exNote) how = how ? how + "・" + exNote : exNote;
          members[j][bucket].push({ e, from, how });
        });
      }
    }
  });
  return { members, enemy, shared, offField };
}

// 同じ効果名・単位・「常時/条件付き」をまとめて合計（重ね方のルールは未確定なので単純合計）
export function summarize(list) {
  const map = new Map();
  for (const { e, from, how } of list) {
    if (e.unresolved) continue;
    const a = parseAmount(e.amount);
    const always = !how;
    const key = `${e.effect}|${a ? a.unit : e.amount}|${always ? 1 : 0}`;
    const row = map.get(key) || { effect: e.effect, category: e.category, unit: a ? a.unit : "", total: 0,
      numeric: !!a, always, sources: [] };
    if (a && e.extra !== "replace") row.total += a.n;  // 「3人以上で6回」などは元の量の言い換えなので足さない
    row.sources.push(`${from.name}「${from.skill}」${e.amount}${e.duration_s ? `（${e.duration_s}s）` : ""}${how ? " [" + how + "]" : ""}${e.cond ? " " + e.cond : ""}`);
    map.set(key, row);
  }
  return [...map.values()].sort((x, y) => (y.always - x.always) || x.category.localeCompare(y.category) || x.effect.localeCompare(y.effect));
}

export function fmtTotal(r) {
  if (!r.numeric) return "—";
  return `${+r.total.toFixed(2)}${r.unit}`;
}

// 階層検索：スキルの種類 → カテゴリ → 効果名 → 対象（自身/味方/敵）。件数はキャラ数
export const SKILL_GROUPS = ["リーダースキル", "アビリティ", "エクストラアビリティ", "バトルスキル", "ヒートアクション"];
const effectHit = (s, e, q) => (!q.group || s.group === q.group) && (!q.cat || e.category === q.cat) &&
  (!q.eff || e.effect === q.eff) && (!q.side || (e.side || "").startsWith(q.side)) && (!q.tfilter || e.filter === q.tfilter);
// 選択肢と件数。level＝"cat" | "eff" | "side" | "tfilter"（その段より上の選択だけで数える）
export function treeOptions(charas, q, level) {
  const upper = { group: q.group, cat: level === "cat" ? "" : q.cat, eff: ["cat", "eff"].includes(level) ? "" : q.eff,
    side: ["cat", "eff", "side"].includes(level) ? "" : q.side, tfilter: "" };
  const key = { cat: (e) => e.category, eff: (e) => e.effect, side: (e) => (e.side || "（戦闘外）").replace(/全体|\d体/, ""), tfilter: (e) => e.filter }[level];
  const cnt = new Map();
  for (const c of charas) {
    const seen = new Set();
    for (const s of c.skills) for (const e of s.effects) if (!e.unresolved && effectHit(s, e, upper)) seen.add(key(e) || "");
    for (const k of seen) if (k) cnt.set(k, (cnt.get(k) || 0) + 1);
  }
  return [...cnt.entries()].sort((a, b) => b[1] - a[1]);
}
// 奥義の一覧（種類ごと）と持っているキャラ数
export function ougiOptions(charas, ougiMaster = {}) {
  const cnt = new Map();
  for (const c of charas) for (const n of new Set(c.skills.filter((s) => s.group === "奥義").map((s) => s.name))) cnt.set(n, (cnt.get(n) || 0) + 1);
  const byType = new Map();
  for (const [n, k] of cnt) { const t = ougiMaster[n]?.type || "その他"; byType.set(t, [...(byType.get(t) || []), [n, k]]); }
  return [...byType.entries()].map(([t, xs]) => [t, xs.sort((a, b) => b[1] - a[1])]);
}
// 階層検索に当たった効果のラベル（結果の表示用）
export function matchedLabels(c, q) {
  if (!(q.cat || q.eff || q.side)) return [];
  return [...new Set(c.skills.flatMap((s) => s.effects.filter((e) => effectHit(s, e, q)).map((e) => `${shortSlot(baseSlot(s))} ${e.label}`)))];
}

// 検索（A/B 共通）
export function searchCharas(charas, q) {
  const kw = (q.text || "").trim();
  const eff = (q.effect || "").trim();
  return charas.filter((c) => {
    if (q.rarity?.length && !q.rarity.includes(c.rarity)) return false;
    if (q.zokusei?.length && !q.zokusei.includes(c.zokusei)) return false;
    if (q.type?.length && !q.type.includes(c.type)) return false;
    if (q.sex && c.sex !== q.sex) return false;
    if (q.trait && !c.traits.includes(q.trait)) return false;
    if (kw && !(c.name + c.yomi + c.epithet).includes(kw)) return false;
    if ((q.cat || q.eff || q.side || q.tfilter) && !c.skills.some((s) => s.effects.some((e) => !e.unresolved && effectHit(s, e, q)))) return false;
    if (q.ougi && !c.skills.some((s) => s.group === "奥義" && s.name === q.ougi)) return false;
    if (q.ougiType && !c.skills.some((s) => s.group === "奥義" && q.ougiMaster?.[s.name]?.type === q.ougiType)) return false;
    if (eff) {
      const hit = c.skills.some((s) => (!q.group || s.group === q.group) &&
        s.effects.some((e) => e.label.includes(eff) && (!q.side || e.side.startsWith(q.side))));
      if (!hit) return false;
    }
    return true;
  });
}

export const RARITY_ORDER = ["LR", "UR", "KSR", "SSR", "SR", "R", "N"];
export const iconUrl = (c, base = "../../chara_info/icon_imgs/") => (c.icon ? base + encodeURIComponent(c.icon) : "");

// 奥義：セットの中で同じ奥義を「使う」キャラの数＝レベル（仮）。2つ持つキャラは選んだ方、絶技奥義は開眼していれば上書き
export function ougiLevels(charas, ougiMaster = {}, { zetsugi = true, memberOpts = [] } = {}) {
  const map = new Map();
  charas.forEach((c, i) => {
    if (!c) return;
    const o = chosenOugi(c, zetsugi, memberOpts[i])?.name;
    if (!o) return;
    const r = map.get(o) || { ougi: o, holders: [] };
    r.holders.push(c.name); map.set(o, r);
  });
  return [...map.values()].map((r) => {
    const m = ougiMaster[r.ougi];
    const maxLv = m ? Math.max(...Object.keys(m.levels).map(Number)) : 5;
    const level = Math.min(r.holders.length, maxLv);
    return { ...r, level, maxLv, type: m?.type || "", ...(m?.levels?.[level] || {}) };
  }).sort((a, b) => b.level - a.level || a.ougi.localeCompare(b.ougi));
}

const pad = (a) => [...(a || []), ...Array(TEAM_SIZE).fill(null)].slice(0, TEAM_SIZE);
// ドンパチのセット（襲撃＋迎撃）。戦闘は編成ごと、戦闘外と奥義は合算。optForms[編成][i] はキャラごとの設定
export function simulateDonpachi(forms, byCd, { zetsugi = true, ougiMaster = {}, optForms = {} } = {}) {
  const get = (fid) => forms[fid].map((cd) => (cd ? byCd.get(cd) : null));
  const atk = simulate(get("dp_atk"), { modeId: "dp_atk", zetsugi, memberOpts: optForms.dp_atk || [] });
  const def = simulate(get("dp_def"), { modeId: "dp_def", zetsugi, memberOpts: optForms.dp_def || [] });
  const tag = (list, label) => list.map((x) => ({ ...x, from: { ...x.from, name: `${x.from.name}（${label}）` } }));
  return {
    atk, def,
    offField: [...tag(atk.offField, "襲撃"), ...tag(def.offField, "迎撃")],
    ougi: ougiLevels([...get("dp_atk"), ...get("dp_def")], ougiMaster,
      { zetsugi, memberOpts: [...pad(optForms.dp_atk), ...pad(optForms.dp_def)] }),
    count: forms.dp_atk.filter(Boolean).length + forms.dp_def.filter(Boolean).length,
  };
}

// 枠名の短い表示
export const shortSlot = (b) => b.replace("リーダースキル", "LS").replace("バトルスキル", "BS").replace(/ヒートアクション/, "HA")
  .replace("エクストラアビリティ", "EX").replace("アビリティ", "AB");
