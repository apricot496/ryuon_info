// 編成シミュレーションの共通ロジック（A: vanilla と B: Preact で共有。C は同じことを SQL でやる）
// 決まっていること:
//   - 「AとBの特性を持つ」の と/・/または はすべて OR（どちらかを持っていればよい）
//   - 同じカード（character_cd）は1つの編成に1枚まで
//   - ストーリー：リーダー含め4体＋助っ人1体。助っ人だけは自分の編成と同じカードでもよい
//   - ドンパチ：襲撃編成と迎撃編成をまたいでも同じカードは使えない
//   - タイマン：編成の中では重複不可、襲撃編成と迎撃編成の間では重複してよい
// 仮置き（要確認）:
//   - リーダースキルはリーダー（1枠目）の分だけ効く。助っ人のLSは効かず、アビリティは効く
//   - 常時効果の対象はリーダースキルとアビリティ。BS/HA は「発動したら」の一覧として別に出す
//   - タイマンもドンパチと同じ5体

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

// 通常/絶技の選択：絶技を選んだら、絶技がある枠は絶技、無い枠は通常
export function pickSkills(ch, zetsugi) {
  const bySlot = new Map();
  for (const s of ch.skills) {
    const base = s.slot.replace("絶技", "");
    const cur = bySlot.get(base);
    const want = zetsugi ? "絶技" : "通常";
    if (!cur || (s.variant === want && cur.variant !== want)) bySlot.set(base, s);
  }
  return [...bySlot.values()];
}

export function parseAmount(a) {
  const m = (a || "").match(/^(?:HP)?(-?\d+(?:\.\d+)?)(.*)$/);
  return m ? { n: parseFloat(m[1]), unit: m[2].trim() } : null;
}

// team: [chara|null] × TEAM_SIZE（0番がリーダー）
// 返り値: members[i] = { ch, passive: [{e, from, how}], enemy: [...], active: [...] }
export function simulate(team, { modeId = "dp_atk", zetsugi = true } = {}) {
  const members = team.map((ch) => (ch ? { ch, passive: [], active: [] } : null));
  const enemy = [];
  team.forEach((src, i) => {
    if (!src) return;
    for (const s of pickSkills(src, zetsugi)) {
      const passive = s.group === "アビリティ" || (s.group === "リーダースキル" && i === 0);
      const active = s.group === "バトルスキル" || s.group === "ヒートアクション";
      if (!passive && !active) continue;
      for (const e of s.effects) {
        if (!modeApplies(e.mode, modeId)) continue;
        const from = { pos: i, name: src.name, skill: s.name, group: s.group };
        const bucket = passive ? "passive" : "active";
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
          members[j][bucket].push({ e, from, how });
        });
      }
    }
  });
  return { members, enemy };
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
    if (a) row.total += a.n;
    row.sources.push(`${from.name}「${from.skill}」${e.amount}${e.duration_s ? `（${e.duration_s}s）` : ""}${how ? " [" + how + "]" : ""}${e.cond ? " " + e.cond : ""}`);
    map.set(key, row);
  }
  return [...map.values()].sort((x, y) => (y.always - x.always) || x.category.localeCompare(y.category) || x.effect.localeCompare(y.effect));
}

export function fmtTotal(r) {
  if (!r.numeric) return "—";
  return `${+r.total.toFixed(2)}${r.unit}`;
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
