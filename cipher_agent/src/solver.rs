use crate::model::NgramModel;
use crate::pattern::{load_units, mode_allows, Unit};
use crate::profile::{analyze_priors, load_segments, Rng};
use std::collections::{HashMap, HashSet};
use std::fs;
use std::path::Path;
use std::thread;

#[derive(Clone)]
pub struct Problem {
    pub segs: Vec<Vec<usize>>,
    pub types: Vec<String>,
    pub type_cnt: Vec<usize>,
    pub type_occs: Vec<Vec<(usize, usize)>>,
    pub units: Vec<Unit>,
    pub allowed_units: Vec<Vec<usize>>,
    pub locked_unit: Vec<Option<usize>>,
    pub soft_locked_unit: Vec<Option<usize>>,
    pub soft_bonus: f64,
    pub is_vowel_prior: Vec<bool>,
    pub homo_peers: Vec<Vec<(usize, f64)>>,
    pub w_prior: f64,
    pub numeric_order: Vec<usize>,
    pub w_mono: f64,
    pub lex_dict: HashSet<String>,
    pub lex_max_len: usize,
    pub w_lex: f64,
    pub unit_self_lp5: Vec<f64>,
    pub unit_self_lp3: Vec<f64>,
    pub n_tokens: usize,
    pub w_kl: f64,
    pub max_let_hom: usize,
    pub mdl_pen: f64,
}

#[derive(Clone)]
pub struct State {
    pub key: Vec<usize>,
    pub unit_used: Vec<usize>,
    pub char_cnt_all: [usize; 26],
    pub total_chars: usize,
    pub char_cnt_1l: [usize; 26],
    pub total_chars_1l: usize,
    pub sum_5g: f64,
    pub cnt_5g: usize,
    pub sum_self: f64,
    pub extra_chars: usize,
    pub soft_hits: usize,
    pub energy: f64,
}

#[derive(Clone)]
pub struct SolveConfig {
    pub mode: String,
    pub restarts: usize,
    pub sweeps: usize,
    pub polish_sweeps: usize,
    pub reheat_sweeps: usize,
    pub reheat_top: usize,
    pub bo3_frac: f64,
    pub alpha_start: f64,
    pub alpha_end: f64,
    pub w_kl: f64,
    pub w_kl_1l: f64,
    pub w_kl_1l_end: f64,
    pub mdl_pen: f64,
    pub soft_bonus: f64,
    pub w_prior: f64,
    pub w_mono: f64,
    pub w_lex: f64,
    pub use_pt: bool,
    pub fold_uv_ij: bool,
    pub pair_polish: bool,
    pub max_let_hom: usize,
    pub t0: f64,
    pub t1: f64,
    pub threads: usize,
    pub seed: u64,
}

impl Default for SolveConfig {
    fn default() -> Self {
        Self {
            mode: "strat".into(),
            restarts: 16,
            sweeps: 200,
            polish_sweeps: 30,
            reheat_sweeps: 60,
            reheat_top: 4,
            bo3_frac: 0.45,
            alpha_start: 0.50,
            alpha_end: 1.00,
            w_kl: 3.5,
            w_kl_1l: 5.0,
            w_kl_1l_end: 0.5,
            mdl_pen: 0.0,
            soft_bonus: 8.0,
            w_prior: 0.0,
            w_mono: 0.0,
            w_lex: 1.5,
            use_pt: false,
            fold_uv_ij: false,
            pair_polish: false,
            max_let_hom: 4,
            t0: 25.0,
            t1: 0.20,
            threads: 4,
            seed: 42,
        }
    }
}

fn is_vowel_char(c: u8) -> bool {
    matches!(c, 0 | 4 | 8 | 14 | 20 | 24) // a, e, i, o, u, y
}

fn total_prior_score(p: &Problem, key: &[usize]) -> f64 {
    if p.w_prior <= 0.0 {
        return 0.0;
    }
    let mut s = 0.0;
    for t in 0..p.types.len() {
        let u = key[t];
        let c0 = p.units[u].chars[0];
        if p.is_vowel_prior[t] && is_vowel_char(c0) {
            s += 1.0;
        }
        for &(peer, sim) in &p.homo_peers[t] {
            if t < peer && c0 == p.units[key[peer]].chars[0] {
                s += 2.0 * sim;
            }
        }
    }
    p.w_prior * s
}

pub fn load_lex_dict(path: &Path) -> Result<(HashSet<String>, usize), String> {
    let txt = fs::read_to_string(path).map_err(|e| format!("Failed to read {:?}: {}", path, e))?;
    let mut dict = HashSet::new();
    let mut max_len = 0usize;
    for line in txt.lines() {
        let s = line.trim();
        if s.is_empty() || s.starts_with('#') {
            continue;
        }
        let w = if let Some((_, rhs)) = s.split_once('\t') {
            rhs.split('\t').next().unwrap_or("").trim().to_lowercase()
        } else {
            s.to_lowercase()
        };
        if w.len() >= 4 && w.bytes().all(|b| b.is_ascii_lowercase()) {
            max_len = max_len.max(w.len());
            dict.insert(w);
        }
    }
    Ok((dict, max_len.min(18)))
}

pub fn lexical_coverage(text: &str, dict: &HashSet<String>, max_len: usize) -> usize {
    if dict.is_empty() || text.is_empty() {
        return 0;
    }
    let bytes = text.as_bytes();
    let n = bytes.len();
    let mut dp = vec![0usize; n + 1];
    for i in 0..n {
        if dp[i] > dp[i + 1] {
            dp[i + 1] = dp[i];
        }
        let max_j = (i + max_len).min(n);
        for j in (i + 4)..=max_j {
            if let Ok(sub) = std::str::from_utf8(&bytes[i..j]) {
                if dict.contains(sub) {
                    let cand = dp[i] + (j - i);
                    if cand > dp[j] {
                        dp[j] = cand;
                    }
                }
            }
        }
    }
    dp[n]
}

fn mono_inversions(numeric_order: &[usize], key: &[usize]) -> usize {
    if numeric_order.len() < 2 {
        return 0;
    }
    let mut inv = 0usize;
    for i in 0..numeric_order.len() {
        let u1 = key[numeric_order[i]];
        if u1 >= 26 {
            continue;
        }
        for j in (i + 1)..numeric_order.len() {
            let u2 = key[numeric_order[j]];
            if u2 < 26 && u1 > u2 {
                inv += 1;
            }
        }
    }
    inv
}

fn kl_div(cnt: &[usize; 26], total: usize, prior: &[f64; 26]) -> f64 {
    if total == 0 {
        return 0.0;
    }
    let inv = 1.0 / total as f64;
    let eps = 1e-6;
    let mut kl = 0.0;
    for i in 0..26 {
        let p = (cnt[i] as f64 * inv + eps) / (1.0 + 26.0 * eps);
        let q = prior[i].max(eps);
        kl += p * (p / q).ln();
    }
    kl
}

fn eval_energy(
    p: &Problem,
    model: &NgramModel,
    sum_5g: f64,
    sum_self: f64,
    char_cnt_all: &[usize; 26],
    total_chars: usize,
    char_cnt_1l: &[usize; 26],
    total_chars_1l: usize,
    extra_chars: usize,
    soft_hits: usize,
    mono_inv: usize,
    prior_bonus: f64,
    alpha: f64,
    w_kl_1l: f64,
) -> f64 {
    let kl = kl_div(char_cnt_all, total_chars, &model.fr);
    let kl1 = kl_div(char_cnt_1l, total_chars_1l, &model.fr_1l);
    sum_5g
        - alpha * sum_self
        - (p.n_tokens as f64) * p.w_kl * kl
        - w_kl_1l * (total_chars_1l as f64) * kl1
        - p.mdl_pen * (extra_chars as f64)
        + p.soft_bonus * (soft_hits as f64)
        - p.w_mono * (mono_inv as f64)
        + prior_bonus
}

fn recompute_state(
    p: &Problem,
    model: &NgramModel,
    st: &mut State,
    use_bo3: bool,
    alpha: f64,
    w_kl_1l: f64,
) {
    st.unit_used.fill(0);
    st.char_cnt_all = [0; 26];
    st.char_cnt_1l = [0; 26];
    st.total_chars = 0;
    st.total_chars_1l = 0;
    st.sum_self = 0.0;
    st.extra_chars = 0;
    st.soft_hits = 0;

    for (t, &u) in st.key.iter().enumerate() {
        st.unit_used[u] += 1;
        if p.soft_locked_unit[t] == Some(u) {
            st.soft_hits += 1;
        }
        let c_t = p.type_cnt[t];
        let chs = &p.units[u].chars;
        st.total_chars += c_t * chs.len();
        if chs.len() > 1 {
            st.extra_chars += (2 + c_t / 2) * (chs.len() - 1);
        }
        for &ch in chs {
            st.char_cnt_all[ch as usize] += c_t;
        }
        if chs.len() == 1 {
            st.char_cnt_1l[chs[0] as usize] += c_t;
            st.total_chars_1l += c_t;
        }
        let slp = if use_bo3 {
            p.unit_self_lp3[u]
        } else {
            p.unit_self_lp5[u]
        };
        st.sum_self += (c_t as f64) * slp;
    }

    let mut sbuf = Vec::with_capacity(512);
    st.sum_5g = 0.0;
    st.cnt_5g = 0;
    for seg in &p.segs {
        sbuf.clear();
        for &t in seg {
            sbuf.extend_from_slice(&p.units[st.key[t]].chars);
        }
        if !sbuf.is_empty() {
            st.sum_5g += if use_bo3 {
                model.score_seq_bo3(&sbuf, true)
            } else {
                model.score_seq_bo(&sbuf, true)
            };
            st.cnt_5g += sbuf.len();
        }
    }

    let inv = if p.w_mono > 0.0 {
        mono_inversions(&p.numeric_order, &st.key)
    } else {
        0
    };
    let prior_b = total_prior_score(p, &st.key);

    st.energy = eval_energy(
        p,
        model,
        st.sum_5g,
        st.sum_self,
        &st.char_cnt_all,
        st.total_chars,
        &st.char_cnt_1l,
        st.total_chars_1l,
        st.extra_chars,
        st.soft_hits,
        inv,
        prior_b,
        alpha,
        w_kl_1l,
    );
}

fn seg_window_delta(
    p: &Problem,
    model: &NgramModel,
    seg: &[usize],
    pos: usize,
    key: &[usize],
    new_u: usize,
    use_bo3: bool,
) -> f64 {
    let left_start = pos.saturating_sub(4);
    let right_end = (pos + 5).min(seg.len());
    let mut old_buf = Vec::with_capacity(48);
    let mut new_buf = Vec::with_capacity(48);
    for idx in left_start..right_end {
        let t = seg[idx];
        old_buf.extend_from_slice(&p.units[key[t]].chars);
        if idx == pos {
            new_buf.extend_from_slice(&p.units[new_u].chars);
        } else {
            new_buf.extend_from_slice(&p.units[key[t]].chars);
        }
    }
    let inc_pref = left_start == 0;
    if use_bo3 {
        model.score_seq_bo3(&new_buf, inc_pref) - model.score_seq_bo3(&old_buf, inc_pref)
    } else {
        model.score_seq_bo(&new_buf, inc_pref) - model.score_seq_bo(&old_buf, inc_pref)
    }
}

fn init_state(p: &Problem, model: &NgramModel, rng: &mut Rng) -> State {
    let t_count = p.types.len();
    let mut key = vec![0usize; t_count];
    let mut used = vec![0usize; p.units.len()];
    for t in 0..t_count {
        if let Some(lk) = p.locked_unit[t] {
            key[t] = lk;
            used[lk] += 1;
        }
    }
    for t in 0..t_count {
        if p.locked_unit[t].is_some() {
            continue;
        }
        let al = &p.allowed_units[t];
        let mut cands = Vec::new();
        for &u in al {
            if u < 26 && used[u] >= p.max_let_hom {
                continue;
            }
            cands.push(u);
        }
        let chosen = if !cands.is_empty() {
            cands[rng.gen_range(cands.len())]
        } else {
            al[rng.gen_range(al.len())]
        };
        key[t] = chosen;
        used[chosen] += 1;
    }

    let mut st = State {
        key,
        unit_used: used,
        char_cnt_all: [0; 26],
        total_chars: 0,
        char_cnt_1l: [0; 26],
        total_chars_1l: 0,
        sum_5g: 0.0,
        cnt_5g: 0,
        sum_self: 0.0,
        extra_chars: 0,
        soft_hits: 0,
        energy: 0.0,
    };
    recompute_state(p, model, &mut st, true, 0.5, 5.0);
    st
}

fn gibbs_sweep(
    p: &Problem,
    model: &NgramModel,
    st: &mut State,
    rng: &mut Rng,
    temp: f64,
    use_bo3: bool,
    alpha: f64,
    w_kl_1l: f64,
) {
    let mut order: Vec<usize> = (0..p.types.len()).collect();
    for i in (1..order.len()).rev() {
        let j = rng.gen_range(i + 1);
        order.swap(i, j);
    }
    let inv_t = 1.0 / temp.max(0.02);

    for t in order {
        if p.locked_unit[t].is_some() || p.allowed_units[t].len() <= 1 {
            continue;
        }
        let old_u = st.key[t];
        let cnt = p.type_cnt[t];
        let occs = &p.type_occs[t];
        let old_chs = &p.units[old_u].chars;

        let mut base_cc_all = st.char_cnt_all;
        for &c in old_chs {
            base_cc_all[c as usize] -= cnt;
        }
        let base_tc = st.total_chars - cnt * old_chs.len();

        let mut base_cc_1l = st.char_cnt_1l;
        let mut base_tc1 = st.total_chars_1l;
        if old_chs.len() == 1 {
            base_cc_1l[old_chs[0] as usize] -= cnt;
            base_tc1 -= cnt;
        }
        let old_extra = if old_chs.len() > 1 {
            (2 + cnt / 2) * (old_chs.len() - 1)
        } else {
            0
        };
        let base_extra = st.extra_chars - old_extra;
        let old_soft = if p.soft_locked_unit[t] == Some(old_u) {
            1
        } else {
            0
        };
        let base_soft = st.soft_hits - old_soft;
        let old_self = (cnt as f64)
            * if use_bo3 {
                p.unit_self_lp3[old_u]
            } else {
                p.unit_self_lp5[old_u]
            };
        let base_sum_self = st.sum_self - old_self;

        let mut cands = Vec::new();
        let mut cand_energies = Vec::new();
        let mut cand_d5g = Vec::new();

        for &u in &p.allowed_units[t] {
            if u != old_u && u < 26 && st.unit_used[u] >= p.max_let_hom {
                continue;
            }
            let d5g = if u == old_u {
                0.0
            } else {
                let mut acc = 0.0;
                for &(si, pos) in occs {
                    acc += seg_window_delta(p, model, &p.segs[si], pos, &st.key, u, use_bo3);
                }
                acc
            };
            let chs = &p.units[u].chars;
            let mut cc_all = base_cc_all;
            for &c in chs {
                cc_all[c as usize] += cnt;
            }
            let tc = base_tc + cnt * chs.len();
            let mut cc1 = base_cc_1l;
            let mut tc1 = base_tc1;
            if chs.len() == 1 {
                cc1[chs[0] as usize] += cnt;
                tc1 += cnt;
            }
            let extra = base_extra
                + if chs.len() > 1 {
                    (2 + cnt / 2) * (chs.len() - 1)
                } else {
                    0
                };
            let soft_hits = base_soft
                + if p.soft_locked_unit[t] == Some(u) {
                    1
                } else {
                    0
                };
            let new_self = (cnt as f64)
                * if use_bo3 {
                    p.unit_self_lp3[u]
                } else {
                    p.unit_self_lp5[u]
                };
            let mono_inv = if p.w_mono > 0.0 {
                let mut tmp = st.key.clone();
                tmp[t] = u;
                mono_inversions(&p.numeric_order, &tmp)
            } else {
                0
            };
            let prior_b = if p.w_prior > 0.0 {
                let mut tmp = st.key.clone();
                tmp[t] = u;
                total_prior_score(p, &tmp)
            } else {
                0.0
            };
            let e = eval_energy(
                p,
                model,
                st.sum_5g + d5g,
                base_sum_self + new_self,
                &cc_all,
                tc,
                &cc1,
                tc1,
                extra,
                soft_hits,
                mono_inv,
                prior_b,
                alpha,
                w_kl_1l,
            );
            cands.push(u);
            cand_energies.push(e);
            cand_d5g.push(d5g);
        }

        let max_e = cand_energies.iter().cloned().fold(f64::NEG_INFINITY, f64::max);
        let mut weights = Vec::with_capacity(cands.len());
        let mut sum_w = 0.0;
        for &e in &cand_energies {
            let w = ((e - max_e) * inv_t).clamp(-60.0, 0.0).exp();
            weights.push(w);
            sum_w += w;
        }
        let mut pick_val = rng.next_f64() * sum_w;
        let mut chosen_idx = cands.len() - 1;
        for (i, &w) in weights.iter().enumerate() {
            pick_val -= w;
            if pick_val <= 0.0 {
                chosen_idx = i;
                break;
            }
        }
        let new_u = cands[chosen_idx];
        if new_u != old_u {
            st.unit_used[old_u] -= 1;
            st.unit_used[new_u] += 1;
            st.key[t] = new_u;
            st.sum_5g += cand_d5g[chosen_idx];
            st.char_cnt_all = base_cc_all;
            for &c in &p.units[new_u].chars {
                st.char_cnt_all[c as usize] += cnt;
            }
            st.total_chars = base_tc + cnt * p.units[new_u].chars.len();
            st.char_cnt_1l = base_cc_1l;
            st.total_chars_1l = base_tc1;
            if p.units[new_u].chars.len() == 1 {
                st.char_cnt_1l[p.units[new_u].chars[0] as usize] += cnt;
                st.total_chars_1l += cnt;
            }
            st.extra_chars = base_extra
                + if p.units[new_u].chars.len() > 1 {
                    (2 + cnt / 2) * (p.units[new_u].chars.len() - 1)
                } else {
                    0
                };
            st.soft_hits = base_soft
                + if p.soft_locked_unit[t] == Some(new_u) {
                    1
                } else {
                    0
                };
            let new_self = (cnt as f64)
                * if use_bo3 {
                    p.unit_self_lp3[new_u]
                } else {
                    p.unit_self_lp5[new_u]
                };
            st.sum_self = base_sum_self + new_self;
            st.energy = cand_energies[chosen_idx];
        }
    }
}

fn swap_1l_owners(
    p: &Problem,
    model: &NgramModel,
    st: &mut State,
    rng: &mut Rng,
    temp: f64,
    use_bo3: bool,
    alpha: f64,
    w_kl_1l: f64,
) {
    let mut owners: Vec<usize> = Vec::new();
    for t in 0..p.types.len() {
        if p.locked_unit[t].is_none() && p.units[st.key[t]].chars.len() == 1 {
            owners.push(t);
        }
    }
    if owners.len() < 2 {
        return;
    }
    let inv_t = 1.0 / temp.max(0.02);
    let tries = (owners.len() * 2).min(40);

    for _ in 0..tries {
        let i1 = rng.gen_range(owners.len());
        let i2 = rng.gen_range(owners.len());
        if i1 == i2 {
            continue;
        }
        let t1 = owners[i1];
        let t2 = owners[i2];
        let u1 = st.key[t1];
        let u2 = st.key[t2];
        if u1 == u2 {
            continue;
        }
        if !p.allowed_units[t1].contains(&u2) || !p.allowed_units[t2].contains(&u1) {
            continue;
        }

        // Compute exact 5g delta for simultaneous swap of t1->u2 and t2->u1
        let mut d5g = 0.0;
        let mut touched: Vec<(usize, usize)> = Vec::new();
        for &(si, pos) in &p.type_occs[t1] {
            touched.push((si, pos));
        }
        for &(si, pos) in &p.type_occs[t2] {
            touched.push((si, pos));
        }
        // Score affected windows cleanly per segment
        let mut by_seg: HashMap<usize, Vec<usize>> = HashMap::new();
        for (si, pos) in touched {
            by_seg.entry(si).or_default().push(pos);
        }
        for (si, mut poss) in by_seg {
            poss.sort_unstable();
            poss.dedup();
            // Merge overlapping windows [pos.saturating_sub(4), (pos+5).min(len)]
            let seg = &p.segs[si];
            let mut intervals: Vec<(usize, usize)> = Vec::new();
            for pos in poss {
                let a = pos.saturating_sub(4);
                let b = (pos + 5).min(seg.len());
                if let Some(last) = intervals.last_mut() {
                    if a <= last.1 {
                        last.1 = last.1.max(b);
                        continue;
                    }
                }
                intervals.push((a, b));
            }
            for (a, b) in intervals {
                let mut old_buf = Vec::with_capacity(64);
                let mut new_buf = Vec::with_capacity(64);
                for idx in a..b {
                    let tk = seg[idx];
                    old_buf.extend_from_slice(&p.units[st.key[tk]].chars);
                    let nu = if tk == t1 {
                        u2
                    } else if tk == t2 {
                        u1
                    } else {
                        st.key[tk]
                    };
                    new_buf.extend_from_slice(&p.units[nu].chars);
                }
                let inc_pref = a == 0;
                d5g += if use_bo3 {
                    model.score_seq_bo3(&new_buf, inc_pref) - model.score_seq_bo3(&old_buf, inc_pref)
                } else {
                    model.score_seq_bo(&new_buf, inc_pref) - model.score_seq_bo(&old_buf, inc_pref)
                };
            }
        }

        let c1 = p.type_cnt[t1];
        let c2 = p.type_cnt[t2];
        let ch1 = p.units[u1].chars[0] as usize;
        let ch2 = p.units[u2].chars[0] as usize;
        let mut cc_all = st.char_cnt_all;
        let mut cc_1l = st.char_cnt_1l;
        cc_all[ch1] = cc_all[ch1] + c2 - c1;
        cc_all[ch2] = cc_all[ch2] + c1 - c2;
        cc_1l[ch1] = cc_1l[ch1] + c2 - c1;
        cc_1l[ch2] = cc_1l[ch2] + c1 - c2;

        let old_soft1 = if p.soft_locked_unit[t1] == Some(u1) { 1 } else { 0 };
        let old_soft2 = if p.soft_locked_unit[t2] == Some(u2) { 1 } else { 0 };
        let new_soft1 = if p.soft_locked_unit[t1] == Some(u2) { 1 } else { 0 };
        let new_soft2 = if p.soft_locked_unit[t2] == Some(u1) { 1 } else { 0 };
        let new_soft_hits = st.soft_hits + new_soft1 + new_soft2 - old_soft1 - old_soft2;

        let mono_inv = if p.w_mono > 0.0 {
            let mut tmp = st.key.clone();
            tmp[t1] = u2;
            tmp[t2] = u1;
            mono_inversions(&p.numeric_order, &tmp)
        } else {
            0
        };
        let prior_b = if p.w_prior > 0.0 {
            let mut tmp = st.key.clone();
            tmp[t1] = u2;
            tmp[t2] = u1;
            total_prior_score(p, &tmp)
        } else {
            0.0
        };

        let new_e = eval_energy(
            p,
            model,
            st.sum_5g + d5g,
            st.sum_self,
            &cc_all,
            st.total_chars,
            &cc_1l,
            st.total_chars_1l,
            st.extra_chars,
            new_soft_hits,
            mono_inv,
            prior_b,
            alpha,
            w_kl_1l,
        );
        let de = new_e - st.energy;
        if de >= 0.0 || rng.next_f64() < (de * inv_t).exp() {
            st.key[t1] = u2;
            st.key[t2] = u1;
            st.sum_5g += d5g;
            st.char_cnt_all = cc_all;
            st.char_cnt_1l = cc_1l;
            st.soft_hits = new_soft_hits;
            st.energy = new_e;
        }
    }
}

fn window_verdict(
    posteriors: &[Vec<(usize, f64)>],
    type_cnt: &[usize],
    mean_5g: f64,
    d5g: Option<f64>,
    tied_top: usize,
) -> (&'static str, f64) {
    let mut tot = 0usize;
    let mut hc = 0usize;
    for (t, ps) in posteriors.iter().enumerate() {
        let c = type_cnt[t];
        tot += c;
        if ps.first().map_or(false, |&(_, p1)| p1 >= 0.999) {
            hc += c;
        }
    }
    let fp1 = hc as f64 / tot.max(1) as f64;
    let v = if fp1 >= 0.80
        && tied_top >= 2
        && mean_5g >= -2.25
        && d5g.map_or(true, |d| d >= 0.50)
    {
        "ACEITE"
    } else if fp1 < 0.50 || mean_5g < -2.35 || d5g.map_or(false, |d| d <= 0.20) {
        "REJEITADA"
    } else {
        "INCONCLUSIVO"
    };
    (v, fp1)
}

pub struct RunOutcome {
    pub best_energy: f64,
    pub best_mean_5g: f64,
    pub best_cpt: f64,
    pub best_lex_cov: f64,
    pub best_key: Vec<usize>,
    pub top4_consensus: usize,
    pub consensus_pairs: Vec<usize>,
    pub posteriors: Vec<Vec<(usize, f64)>>,
    pub k_post: usize,
    pub ess: f64,
    pub e_gap_01: f64,
    pub tied_top: usize,
    pub unw_75: f64,
    pub decoded_segments: Vec<String>,
}

fn state_lex_cov(p: &Problem, key: &[usize]) -> f64 {
    if p.lex_dict.is_empty() {
        return 0.0;
    }
    let mut cov = 0usize;
    let mut tot = 0usize;
    for seg in &p.segs {
        let mut s = String::new();
        for &t in seg {
            s.push_str(&p.units[key[t]].text);
        }
        cov += lexical_coverage(&s, &p.lex_dict, p.lex_max_len);
        tot += s.len();
    }
    if tot > 0 { cov as f64 / tot as f64 } else { 0.0 }
}

fn pair_cooc_polish(
    p: &Problem,
    model: &NgramModel,
    st: &mut State,
    cfg: &SolveConfig,
    seed: u64,
) {
    if p.types.len() < 2 {
        return;
    }
    let mut cooc_map: HashMap<(usize, usize), usize> = HashMap::new();
    for seg in &p.segs {
        let slen = seg.len();
        for i in 0..slen {
            let t1 = seg[i];
            if p.locked_unit[t1].is_some() {
                continue;
            }
            let end = (i + 5).min(slen);
            for j in (i + 1)..end {
                let t2 = seg[j];
                if t2 == t1 || p.locked_unit[t2].is_some() {
                    continue;
                }
                let pair = if t1 < t2 { (t1, t2) } else { (t2, t1) };
                *cooc_map.entry(pair).or_insert(0) += 1;
            }
        }
    }
    if cooc_map.is_empty() {
        return;
    }
    let mut pairs: Vec<((usize, usize), usize)> = cooc_map.into_iter().collect();
    pairs.sort_by(|a, b| b.1.cmp(&a.1).then_with(|| a.0.cmp(&b.0)));
    pairs.truncate(120);

    const TOP_K: usize = 6;
    const MAX_ROUNDS: usize = 5;
    let max_hom = p.max_let_hom;
    let mut rng = Rng(seed);
    let mut trial = init_state(p, model, &mut rng);

    let eval_key = |tr: &mut State, key: &[usize]| -> f64 {
        tr.key.copy_from_slice(key);
        recompute_state(p, model, tr, false, cfg.alpha_end, cfg.w_kl_1l_end);
        tr.energy
    };

    let mut work_key = st.key.clone();
    let mut cur_e = eval_key(&mut trial, &work_key);

    for _round in 0..MAX_ROUNDS {
        let cur_used = trial.unit_used.clone();
        let mut top_alts: Vec<Vec<usize>> = vec![Vec::new(); p.types.len()];
        let mut best_move: Option<(f64, usize, usize, Option<(usize, usize)>)> = None;

        for t in 0..p.types.len() {
            if p.locked_unit[t].is_some() {
                continue;
            }
            let old_u = work_key[t];
            let mut cands: Vec<(f64, usize)> = Vec::new();
            for &au in &p.allowed_units[t] {
                if au == old_u {
                    continue;
                }
                if max_hom > 0 && cur_used[au] > max_hom {
                    continue;
                }
                work_key[t] = au;
                let e = eval_key(&mut trial, &work_key);
                if (max_hom == 0 || cur_used[au] < max_hom)
                    && e > cur_e + 1e-6
                    && best_move.map_or(true, |(be, _, _, _)| e > be)
                {
                    best_move = Some((e, t, au, None));
                }
                cands.push((e, au));
            }
            work_key[t] = old_u;
            cands.sort_by(|a, b| b.0.partial_cmp(&a.0).unwrap_or(std::cmp::Ordering::Equal));
            top_alts[t] = cands.into_iter().take(TOP_K).map(|(_, u)| u).collect();
        }

        for &((t1, t2), _) in &pairs {
            let old1 = work_key[t1];
            let old2 = work_key[t2];
            for &u1 in &top_alts[t1] {
                work_key[t1] = u1;
                for &u2 in &top_alts[t2] {
                    if max_hom > 0 {
                        let mut c1 = cur_used[u1] as isize;
                        if old2 == u1 {
                            c1 -= 1;
                        }
                        c1 += 1;
                        if u2 == u1 {
                            c1 += 1;
                        }
                        let ok = if u2 == u1 {
                            c1 <= max_hom as isize
                        } else {
                            let mut c2 = cur_used[u2] as isize;
                            if old1 == u2 {
                                c2 -= 1;
                            }
                            c2 += 1;
                            c1 <= max_hom as isize && c2 <= max_hom as isize
                        };
                        if !ok {
                            continue;
                        }
                    }
                    work_key[t2] = u2;
                    let e = eval_key(&mut trial, &work_key);
                    if e > cur_e + 1e-6 && best_move.map_or(true, |(be, _, _, _)| e > be) {
                        best_move = Some((e, t1, u1, Some((t2, u2))));
                    }
                }
            }
            work_key[t1] = old1;
            work_key[t2] = old2;
        }

        if let Some((_ne, t1, u1, opt2)) = best_move {
            work_key[t1] = u1;
            if let Some((t2, u2)) = opt2 {
                work_key[t2] = u2;
            }
            st.key.copy_from_slice(&work_key);
            recompute_state(p, model, st, false, cfg.alpha_end, cfg.w_kl_1l_end);
            let mut cold = st.clone();
            for _ in 0..3 {
                gibbs_sweep(
                    p,
                    model,
                    &mut cold,
                    &mut rng,
                    0.05,
                    false,
                    cfg.alpha_end,
                    cfg.w_kl_1l_end,
                );
                swap_1l_owners(
                    p,
                    model,
                    &mut cold,
                    &mut rng,
                    0.05,
                    false,
                    cfg.alpha_end,
                    cfg.w_kl_1l_end,
                );
                if cold.energy > st.energy + 1e-6 {
                    *st = cold.clone();
                }
            }
            work_key.copy_from_slice(&st.key);
            cur_e = eval_key(&mut trial, &work_key);
        } else {
            break;
        }
    }
    st.key.copy_from_slice(&work_key);
    recompute_state(p, model, st, false, cfg.alpha_end, cfg.w_kl_1l_end);
}

fn solve_problem(p: &Problem, model: &NgramModel, cfg: &SolveConfig) -> RunOutcome {
    let n_threads = cfg.threads.max(1).min(cfg.restarts.max(1));
    let mut results: Vec<State> = Vec::with_capacity(cfg.restarts);

    if cfg.use_pt && cfg.restarts >= 2 {
        let m = cfg.restarts;
        let mut states: Vec<State> = Vec::with_capacity(m);
        let mut bests: Vec<State> = Vec::with_capacity(m);
        let mut rngs: Vec<Rng> = Vec::with_capacity(m);
        let mut temps: Vec<f64> = Vec::with_capacity(m);
        for r in 0..m {
            let mut rng = Rng(cfg.seed ^ ((r as u64 + 1).wrapping_mul(0x9E37_79B9_7F4A_7C15)));
            let st = init_state(p, model, &mut rng);
            bests.push(st.clone());
            states.push(st);
            rngs.push(rng);
            let frac = r as f64 / (m - 1) as f64;
            temps.push(cfg.t1 * (cfg.t0 / cfg.t1).powf(frac));
        }

        let total_sw = cfg.sweeps + cfg.polish_sweeps;
        let bo3_end = ((cfg.sweeps as f64) * cfg.bo3_frac).round() as usize;
        let epoch_len = 10usize;
        let mut sw = 0usize;
        let mut was_bo3 = true;
        let mut swap_rng = Rng(cfg.seed ^ 0xDEAD_BEEF_1234_5678);

        while sw < total_sw {
            let sw_end = (sw + epoch_len).min(total_sw);
            let mid_frac = (sw as f64 / cfg.sweeps.max(1) as f64).min(1.0);
            let in_polish = sw >= cfg.sweeps;
            let use_bo3 = !in_polish && sw < bo3_end;
            let alpha = cfg.alpha_start + (cfg.alpha_end - cfg.alpha_start) * mid_frac;
            let w_kl_1l = cfg.w_kl_1l + (cfg.w_kl_1l_end - cfg.w_kl_1l) * mid_frac;

            if use_bo3 != was_bo3 || sw == cfg.sweeps {
                for r in 0..m {
                    recompute_state(p, model, &mut states[r], use_bo3, alpha, w_kl_1l);
                    if sw == cfg.sweeps {
                        bests[r] = states[r].clone();
                    }
                }
                was_bo3 = use_bo3;
            }

            thread::scope(|s| {
                let mut state_slices: Vec<&mut State> = states.iter_mut().collect();
                let mut best_slices: Vec<&mut State> = bests.iter_mut().collect();
                let mut rng_slices: Vec<&mut Rng> = rngs.iter_mut().collect();
                let chunk = (m + n_threads - 1) / n_threads;
                while !state_slices.is_empty() {
                    let take = chunk.min(state_slices.len());
                    let s_rest = state_slices.split_off(take);
                    let b_rest = best_slices.split_off(take);
                    let r_rest = rng_slices.split_off(take);
                    let mut cur_s = state_slices;
                    let mut cur_b = best_slices;
                    let mut cur_r = rng_slices;
                    state_slices = s_rest;
                    best_slices = b_rest;
                    rng_slices = r_rest;
                    let offset = m - take - state_slices.len();
                    let temps_ref = &temps;
                    s.spawn(move || {
                        for idx in 0..cur_s.len() {
                            let r = offset + idx;
                            let temp = if in_polish { cfg.t1 } else { temps_ref[r] };
                            for _ in sw..sw_end {
                                gibbs_sweep(p, model, cur_s[idx], cur_r[idx], temp, use_bo3, alpha, w_kl_1l);
                                swap_1l_owners(p, model, cur_s[idx], cur_r[idx], temp, use_bo3, alpha, w_kl_1l);
                                if !use_bo3 && cur_s[idx].energy > cur_b[idx].energy {
                                    *cur_b[idx] = cur_s[idx].clone();
                                }
                            }
                        }
                    });
                }
            });

            // Replica exchange swaps between adjacent temperature chains
            if !in_polish {
                for r in 0..(m - 1) {
                    let de = states[r + 1].energy - states[r].energy;
                    let d_beta = (1.0 / temps[r]) - (1.0 / temps[r + 1]);
                    let log_p = de * d_beta;
                    if log_p >= 0.0 || swap_rng.next_f64() < log_p.exp() {
                        states.swap(r, r + 1);
                    }
                }
            }
            sw = sw_end;
        }
        for r in 0..m {
            recompute_state(p, model, &mut bests[r], false, cfg.alpha_end, cfg.w_kl_1l_end);
        }
        results = bests;
    } else {
        thread::scope(|s| {
            let mut handles = Vec::new();
            for tid in 0..n_threads {
                handles.push(s.spawn(move || {
                    let mut local = Vec::new();
                    for r in (tid..cfg.restarts).step_by(n_threads) {
                        let mut rng = Rng(cfg.seed ^ ((r as u64 + 1).wrapping_mul(0x9E37_79B9_7F4A_7C15)));
                        let mut st = init_state(p, model, &mut rng);
                        let mut best = st.clone();
                        let bo3_end = ((cfg.sweeps as f64) * cfg.bo3_frac).round() as usize;
                        let mut was_bo3 = true;

                        for sw in 0..(cfg.sweeps + cfg.polish_sweeps) {
                            let in_polish = sw >= cfg.sweeps;
                            let use_bo3 = !in_polish && sw < bo3_end;
                            let frac = if in_polish {
                                1.0
                            } else {
                                sw as f64 / cfg.sweeps.max(1) as f64
                            };
                            let temp = if in_polish {
                                cfg.t1
                            } else {
                                cfg.t0 * (cfg.t1 / cfg.t0).powf(frac)
                            };
                            let alpha = cfg.alpha_start + (cfg.alpha_end - cfg.alpha_start) * frac;
                            let w_kl_1l =
                                cfg.w_kl_1l + (cfg.w_kl_1l_end - cfg.w_kl_1l) * frac;

                            if use_bo3 != was_bo3 || sw == cfg.sweeps {
                                recompute_state(p, model, &mut st, use_bo3, alpha, w_kl_1l);
                                if sw == cfg.sweeps {
                                    best = st.clone();
                                }
                                was_bo3 = use_bo3;
                            }
                            gibbs_sweep(p, model, &mut st, &mut rng, temp, use_bo3, alpha, w_kl_1l);
                            swap_1l_owners(p, model, &mut st, &mut rng, temp, use_bo3, alpha, w_kl_1l);
                            if !use_bo3 && st.energy > best.energy {
                                best = st.clone();
                            }
                        }
                        recompute_state(p, model, &mut best, false, cfg.alpha_end, cfg.w_kl_1l_end);
                        local.push(best);
                    }
                    local
                }));
            }
            for h in handles {
                results.extend(h.join().unwrap());
            }
        });
    }

    results.sort_by(|a, b| b.energy.partial_cmp(&a.energy).unwrap());
    // Reheat top-K restarts
    let top_k = cfg.reheat_top.min(results.len());
    if cfg.reheat_sweeps > 0 && top_k > 0 {
        for r in 0..top_k {
            let mut rng = Rng(cfg.seed ^ 0xA5A5_5A5A_u64 ^ (r as u64 + 1));
            let mut st = results[r].clone();
            let mut best = st.clone();
            for sw in 0..cfg.reheat_sweeps {
                let frac = sw as f64 / cfg.reheat_sweeps.max(1) as f64;
                let temp = 4.0 * (cfg.t1 / 4.0).powf(frac);
                gibbs_sweep(
                    p,
                    model,
                    &mut st,
                    &mut rng,
                    temp,
                    false,
                    cfg.alpha_end,
                    cfg.w_kl_1l_end,
                );
                swap_1l_owners(
                    p,
                    model,
                    &mut st,
                    &mut rng,
                    temp,
                    false,
                    cfg.alpha_end,
                    cfg.w_kl_1l_end,
                );
                if st.energy > best.energy {
                    best = st.clone();
                }
            }
            recompute_state(p, model, &mut best, false, cfg.alpha_end, cfg.w_kl_1l_end);
            results[r] = best;
        }
        if !p.lex_dict.is_empty() && p.w_lex > 0.0 {
            results.sort_by(|a, b| {
                let sa = a.energy + p.w_lex * (a.total_chars as f64) * state_lex_cov(p, &a.key);
                let sb = b.energy + p.w_lex * (b.total_chars as f64) * state_lex_cov(p, &b.key);
                sb.partial_cmp(&sa).unwrap()
            });
        } else {
            results.sort_by(|a, b| b.energy.partial_cmp(&a.energy).unwrap());
        }
    } else if !p.lex_dict.is_empty() && p.w_lex > 0.0 {
        results.sort_by(|a, b| {
            let sa = a.energy + p.w_lex * (a.total_chars as f64) * state_lex_cov(p, &a.key);
            let sb = b.energy + p.w_lex * (b.total_chars as f64) * state_lex_cov(p, &b.key);
            sb.partial_cmp(&sa).unwrap()
        });
    }

    if cfg.pair_polish {
        let mut cache: HashMap<Vec<usize>, State> = HashMap::new();
        for (ri, st) in results.iter_mut().enumerate() {
            if let Some(cached) = cache.get(&st.key) {
                *st = cached.clone();
            } else {
                let k_orig = st.key.clone();
                let seed = cfg.seed ^ ((ri as u64 + 1).wrapping_mul(0x517C_C1B7_2722_0A95));
                pair_cooc_polish(p, model, st, cfg, seed);
                cache.insert(k_orig, st.clone());
            }
        }
        if !p.lex_dict.is_empty() && p.w_lex > 0.0 {
            results.sort_by(|a, b| {
                let sa = a.energy + p.w_lex * (a.total_chars as f64) * state_lex_cov(p, &a.key);
                let sb = b.energy + p.w_lex * (b.total_chars as f64) * state_lex_cov(p, &b.key);
                sb.partial_cmp(&sa).unwrap()
            });
        } else {
            results.sort_by(|a, b| b.energy.partial_cmp(&a.energy).unwrap());
        }
    }

    let best = &results[0];
    let best_lex_cov = state_lex_cov(p, &best.key);
    let mut top_types: Vec<usize> = (0..p.types.len()).collect();
    top_types.sort_by(|&a, &b| p.type_cnt[b].cmp(&p.type_cnt[a]));
    let mut consensus_cnt = 0usize;
    let mut consensus_pairs = Vec::new();
    for (rank, &t) in top_types.iter().take(40).enumerate() {
        let target_u = best.key[t];
        let agree = results
            .iter()
            .take(4)
            .filter(|st| st.key[t] == target_u)
            .count();
        if agree >= 3 {
            if rank < 25 {
                consensus_cnt += 1;
            }
            consensus_pairs.push(t);
        }
    }

    // Marginal posterior P(u | t) over top-K chains
    let k_post = results.len().min(8);
    let e0 = results[0].energy;
    let mut chain_w = Vec::with_capacity(k_post);
    let mut w_sum = 0.0f64;
    for r in 0..k_post {
        let w = ((results[r].energy - e0) * 0.25).clamp(-30.0, 0.0).exp();
        chain_w.push(w);
        w_sum += w;
    }
    let sum_w2: f64 = chain_w.iter().map(|w| w * w).sum();
    let ess = if sum_w2 > 0.0 { (w_sum * w_sum) / sum_w2 } else { 0.0 };
    let e_gap_01 = if results.len() >= 2 { e0 - results[1].energy } else { 0.0 };
    let tied_top = results
        .iter()
        .take(k_post)
        .filter(|st| (e0 - st.energy).abs() <= 0.01)
        .count();
    let min_ag = (k_post * 3 + 3) / 4;
    let mut unw_ok = 0usize;
    let mut unw_tot = 0usize;

    let mut posteriors = Vec::with_capacity(p.types.len());
    for t in 0..p.types.len() {
        let c = p.type_cnt[t];
        let target_u = best.key[t];
        let ag = results
            .iter()
            .take(k_post)
            .filter(|st| st.key[t] == target_u)
            .count();
        unw_tot += c;
        if ag >= min_ag {
            unw_ok += c;
        }
        let mut mass: HashMap<usize, f64> = HashMap::new();
        for r in 0..k_post {
            *mass.entry(results[r].key[t]).or_insert(0.0) += chain_w[r] / w_sum.max(1e-12);
        }
        let mut vec_m: Vec<(usize, f64)> = mass.into_iter().collect();
        vec_m.sort_by(|a, b| b.1.partial_cmp(&a.1).unwrap());
        vec_m.truncate(3);
        posteriors.push(vec_m);
    }
    let unw_75 = unw_ok as f64 / unw_tot.max(1) as f64;

    let decoded_segments = p
        .segs
        .iter()
        .map(|seg| {
            let mut s = String::new();
            for &t in seg {
                s.push_str(&p.units[best.key[t]].text);
            }
            s
        })
        .collect();

    RunOutcome {
        best_energy: best.energy,
        k_post,
        ess,
        e_gap_01,
        tied_top,
        unw_75,
        best_mean_5g: if best.cnt_5g > 0 {
            best.sum_5g / best.cnt_5g as f64
        } else {
            -25.0
        },
        best_cpt: best.total_chars as f64 / p.n_tokens.max(1) as f64,
        best_lex_cov,
        best_key: best.key.clone(),
        top4_consensus: consensus_cnt,
        consensus_pairs,
        posteriors,
        decoded_segments,
    }
}

pub fn build_problem(
    raw_segs: &[Vec<String>],
    units: Vec<Unit>,
    mode: &str,
    locks: &HashMap<String, usize>,
    soft_locks: &HashMap<String, usize>,
    soft_bonus: f64,
    w_prior: f64,
    w_mono: f64,
    lex_dict: HashSet<String>,
    lex_max_len: usize,
    w_lex: f64,
    w_kl: f64,
    max_let_hom: usize,
    mdl_pen: f64,
    model: &NgramModel,
) -> Result<Problem, String> {
    let mut type_map: HashMap<String, usize> = HashMap::new();
    let mut types = Vec::new();
    let mut segs = Vec::with_capacity(raw_segs.len());
    let mut n_tokens = 0usize;

    for s in raw_segs {
        let mut row = Vec::with_capacity(s.len());
        for tok in s {
            let id = if let Some(&i) = type_map.get(tok) {
                i
            } else {
                let i = types.len();
                type_map.insert(tok.clone(), i);
                types.push(tok.clone());
                i
            };
            row.push(id);
            n_tokens += 1;
        }
        segs.push(row);
    }

    let t_count = types.len();
    let mut type_cnt = vec![0usize; t_count];
    let mut type_occs = vec![Vec::new(); t_count];
    for (si, seg) in segs.iter().enumerate() {
        for (pos, &t) in seg.iter().enumerate() {
            type_cnt[t] += 1;
            type_occs[t].push((si, pos));
        }
    }

    let mut is_vowel_prior = vec![false; t_count];
    let mut homo_peers = vec![Vec::new(); t_count];
    if w_prior > 0.0 {
        let priors = analyze_priors(raw_segs);
        for v in &priors.vowels {
            if let Some(&tid) = type_map.get(v) {
                is_vowel_prior[tid] = true;
            }
        }
        for (a, b, sim) in priors.homophone_pairs.into_iter().take(12) {
            if let (Some(&ta), Some(&tb)) = (type_map.get(&a), type_map.get(&b)) {
                homo_peers[ta].push((tb, sim));
                homo_peers[tb].push((ta, sim));
            }
        }
    }

    let mut num_pairs: Vec<(i64, usize)> = types
        .iter()
        .enumerate()
        .filter_map(|(i, s)| s.parse::<i64>().ok().map(|v| (v, i)))
        .collect();
    num_pairs.sort_by_key(|&(v, _)| v);
    let numeric_order: Vec<usize> = num_pairs.into_iter().map(|(_, i)| i).collect();

    let mut locked_unit = vec![None; t_count];
    let mut soft_locked_unit = vec![None; t_count];
    let mut allowed_units = vec![Vec::new(); t_count];
    for t in 0..t_count {
        if let Some(&lk) = locks.get(&types[t]) {
            locked_unit[t] = Some(lk);
            allowed_units[t].push(lk);
            continue;
        }
        if let Some(&slk) = soft_locks.get(&types[t]) {
            soft_locked_unit[t] = Some(slk);
        }
        for (u_idx, u) in units.iter().enumerate() {
            if mode_allows(mode, &types[t], u.chars.len()) {
                allowed_units[t].push(u_idx);
            }
        }
        if allowed_units[t].is_empty() {
            for (u_idx, u) in units.iter().enumerate() {
                if u.chars.len() == 1 {
                    allowed_units[t].push(u_idx);
                }
            }
        }
        if let Some(slk) = soft_locked_unit[t] {
            if !allowed_units[t].contains(&slk) {
                allowed_units[t].push(slk);
            }
        }
    }

    let unit_self_lp5: Vec<f64> = units.iter().map(|u| model.self_logp(&u.chars)).collect();
    let unit_self_lp3: Vec<f64> = units.iter().map(|u| model.self_logp3(&u.chars)).collect();

    Ok(Problem {
        segs,
        types,
        type_cnt,
        type_occs,
        units,
        allowed_units,
        locked_unit,
        soft_locked_unit,
        soft_bonus,
        is_vowel_prior,
        homo_peers,
        w_prior,
        numeric_order,
        w_mono,
        lex_dict,
        lex_max_len,
        w_lex,
        unit_self_lp5,
        unit_self_lp3,
        n_tokens,
        w_kl,
        max_let_hom,
        mdl_pen,
    })
}

fn parse_lock_map(
    raw: &str,
    by_name: &HashMap<String, usize>,
    units_path: &Path,
) -> Result<HashMap<String, usize>, String> {
    let mut map = HashMap::new();
    if !raw.trim().is_empty() {
        for item in raw.split(',') {
            let item = item.trim();
            if item.is_empty() {
                continue;
            }
            let (k, v) = item
                .split_once('=')
                .ok_or_else(|| format!("Invalid lock '{}'", item))?;
            let uid = *by_name
                .get(&v.trim().to_lowercase())
                .ok_or_else(|| format!("Unit '{}' not found in {:?}", v, units_path))?;
            map.insert(k.trim().to_string(), uid);
        }
    }
    Ok(map)
}

pub fn run_solve(
    seg_path: &Path,
    units_path: &Path,
    model_path: &Path,
    locks_raw: &str,
    soft_locks_raw: &str,
    dict_polish: Option<&Path>,
    dump_posteriors: Option<&Path>,
    cfg: &SolveConfig,
    check_shuf: bool,
) -> Result<(), String> {
    let model = NgramModel::load_backoff(model_path, cfg.fold_uv_ij)?;
    let (units, by_name) = load_units(units_path)?;
    let (units, by_name) = if cfg.fold_uv_ij {
        let mut new_units = Vec::with_capacity(units.len());
        let mut old_to_new = vec![None; units.len()];
        for (old_i, u) in units.into_iter().enumerate() {
            if u.chars.iter().any(|&c| c == 9 || c == 21) {
                continue;
            }
            old_to_new[old_i] = Some(new_units.len());
            new_units.push(u);
        }
        let mut new_by_name = HashMap::new();
        for (k, old_i) in by_name {
            if let Some(ni) = old_to_new[old_i] {
                new_by_name.insert(k, ni);
            }
        }
        if let Some(&i_idx) = new_by_name.get("i") {
            new_by_name.entry("j".to_string()).or_insert(i_idx);
        }
        if let Some(&u_idx) = new_by_name.get("u") {
            new_by_name.entry("v".to_string()).or_insert(u_idx);
        }
        (new_units, new_by_name)
    } else {
        (units, by_name)
    };
    let raw_segs = load_segments(seg_path)?;

    let locks = parse_lock_map(locks_raw, &by_name, units_path)?;
    let soft_locks = parse_lock_map(soft_locks_raw, &by_name, units_path)?;
    let (lex_dict, lex_max_len) = if let Some(dp) = dict_polish {
        load_lex_dict(dp)?
    } else {
        (HashSet::new(), 0)
    };

    let mut shuf_d5g: Option<f64> = None;
    let prob = build_problem(
        &raw_segs,
        units.clone(),
        &cfg.mode,
        &locks,
        &soft_locks,
        cfg.soft_bonus,
        cfg.w_prior,
        cfg.w_mono,
        lex_dict.clone(),
        lex_max_len,
        cfg.w_lex,
        cfg.w_kl,
        cfg.max_let_hom,
        cfg.mdl_pen,
        &model,
    )?;
    let real = solve_problem(&prob, &model, cfg);

    if check_shuf {
        let shuf_seeds = [1234567, 2345679, 3456791, 4567903, 5679017];
        let mut rng = Rng(1234567);
        let mut flat: Vec<String> = raw_segs.iter().flat_map(|s| s.iter().cloned()).collect();
        let mut shuf_runs: Vec<RunOutcome> = Vec::with_capacity(shuf_seeds.len());
        for &s_seed in &shuf_seeds {
            for i in (1..flat.len()).rev() {
                let j = rng.gen_range(i + 1);
                flat.swap(i, j);
            }
            let mut shuf_segs = Vec::with_capacity(raw_segs.len());
            let mut pos = 0;
            for s in &raw_segs {
                shuf_segs.push(flat[pos..pos + s.len()].to_vec());
                pos += s.len();
            }
            let shuf_prob = build_problem(
                &shuf_segs,
                units.clone(),
                &cfg.mode,
                &locks,
                &soft_locks,
                cfg.soft_bonus,
                cfg.w_prior,
                cfg.w_mono,
                lex_dict.clone(),
                lex_max_len,
                cfg.w_lex,
                cfg.w_kl,
                cfg.max_let_hom,
                cfg.mdl_pen,
                &model,
            )?;
            let mut shuf_cfg = cfg.clone();
            shuf_cfg.seed = s_seed;
            shuf_runs.push(solve_problem(&shuf_prob, &model, &shuf_cfg));
        }
        let mut g_vals: Vec<f64> = shuf_runs.iter().map(|r| r.best_mean_5g).collect();
        g_vals.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
        let mut e_vals: Vec<f64> = shuf_runs.iter().map(|r| r.best_energy).collect();
        e_vals.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
        let mid = shuf_runs.len() / 2;
        let med_5g = g_vals[mid];
        let med_e = e_vals[mid];
        shuf_runs.sort_by(|a, b| {
            a.best_mean_5g
                .partial_cmp(&b.best_mean_5g)
                .unwrap_or(std::cmp::Ordering::Equal)
        });
        let shuf_rep = &shuf_runs[mid];
        println!(
            "=== CIPHER_AGENT SOLVE mode={} N={} T={} mdl_pen={:.2} pt={} w_mono={:.2} ===",
            cfg.mode,
            prob.n_tokens,
            prob.types.len(),
            cfg.mdl_pen,
            cfg.use_pt,
            cfg.w_mono
        );
        println!(
            "REAL: E={:.1} | mean_5g={:.4} | cpt={:.3} | lex_cov={:.1}% | top25_3of4={}/25",
            real.best_energy, real.best_mean_5g, real.best_cpt, 100.0 * real.best_lex_cov, real.top4_consensus
        );
        println!(
            "SHUF: E={:.1} | mean_5g={:.4} | cpt={:.3} | lex_cov={:.1}% | top25_3of4={}/25",
            med_e, med_5g, shuf_rep.best_cpt, 100.0 * shuf_rep.best_lex_cov, shuf_rep.top4_consensus
        );
        println!("DELTA_E: {:+.1}", real.best_energy - med_e);
        println!(
            "SHUF_K{}: 5g=[{:.4}..{:.4}] E=[{:.1}..{:.1}]",
            shuf_runs.len(),
            g_vals[0],
            g_vals[g_vals.len() - 1],
            e_vals[0],
            e_vals[e_vals.len() - 1]
        );
        shuf_d5g = Some(real.best_mean_5g - med_5g);
    } else {
        println!(
            "=== CIPHER_AGENT SOLVE mode={} N={} T={} mdl_pen={:.2} pt={} w_mono={:.2} ===",
            cfg.mode,
            prob.n_tokens,
            prob.types.len(),
            cfg.mdl_pen,
            cfg.use_pt,
            cfg.w_mono
        );
        println!(
            "REAL: E={:.1} | mean_5g={:.4} | cpt={:.3} | lex_cov={:.1}% | top25_3of4={}/25",
            real.best_energy, real.best_mean_5g, real.best_cpt, 100.0 * real.best_lex_cov, real.top4_consensus
        );
    }

    let (win_verdict, fp1_999) =
        window_verdict(&real.posteriors, &prob.type_cnt, real.best_mean_5g, shuf_d5g, real.tied_top);
    let d5g_s = shuf_d5g
        .map(|d| format!("{:+.4}", d))
        .unwrap_or_else(|| "na".to_string());
    println!(
        "VERDICT_v2: {} | p1_999={:.3} | mean_5g={:.4} | d5g={} | unw75={:.3} | ess={:.2}/{} | dE01={:.2} | tied={}",
        win_verdict, fp1_999, real.best_mean_5g, d5g_s, real.unw_75, real.ess, real.k_post, real.e_gap_01, real.tied_top
    );

    let mut top_types: Vec<usize> = (0..prob.types.len()).collect();
    top_types.sort_by(|&a, &b| prob.type_cnt[b].cmp(&prob.type_cnt[a]));
    print!("Top 15 key:");
    for &t in top_types.iter().take(15) {
        print!(" {}={}", prob.types[t], prob.units[real.best_key[t]].text);
    }
    println!();
    print!("Consensus key (3of4):");
    for &t in &real.consensus_pairs {
        print!(" {}={}", prob.types[t], prob.units[real.best_key[t]].text);
    }
    println!();
    for (i, dec) in real.decoded_segments.iter().take(3).enumerate() {
        let preview: String = dec.chars().take(160).collect();
        println!("seg[{}]: {}", i, preview);
    }

    if let Some(pp) = dump_posteriors {
        use std::fmt::Write as _;
        let mut rng_m = Rng(1);
        let mut trial = init_state(&prob, &model, &mut rng_m);
        let mut work_key = real.best_key.clone();
        let eval_key = |st: &mut State, k: &[usize]| -> f64 {
            st.key.copy_from_slice(k);
            recompute_state(&prob, &model, st, false, cfg.alpha_end, cfg.w_kl_1l_end);
            let lex_b = if !prob.lex_dict.is_empty() && prob.w_lex > 0.0 {
                prob.w_lex * (st.total_chars as f64) * state_lex_cov(&prob, &st.key)
            } else {
                0.0
            };
            st.energy + lex_b
        };
        let e0 = eval_key(&mut trial, &work_key);
        let best_used = trial.unit_used.clone();

        let mut out = String::from(
            "token\tcount\ttop1\tp1\ttop2\tp2\ttop3\tp3\tbest_u\tde_flip\tflip_u2\tde_swap\tswap_tok\tstatus\n",
        );
        for &t in &top_types {
            let ps = &real.posteriors[t];
            let (u1, p1) = ps.get(0).copied().unwrap_or((0, 0.0));
            let (u2, p2) = ps.get(1).copied().unwrap_or((0, 0.0));
            let (u3, p3) = ps.get(2).copied().unwrap_or((0, 0.0));

            let bu = real.best_key[t];
            let mut best_flip: Option<(f64, usize)> = None;
            let mut best_swap: Option<(f64, usize)> = None;
            if prob.locked_unit[t].is_none() {
                for &au in &prob.allowed_units[t] {
                    if au == bu {
                        continue;
                    }
                    if prob.max_let_hom > 0 && best_used[au] >= prob.max_let_hom {
                        continue;
                    }
                    work_key[t] = au;
                    let de = e0 - eval_key(&mut trial, &work_key);
                    if best_flip.map_or(true, |(bd, _)| de < bd) {
                        best_flip = Some((de, au));
                    }
                }
                work_key[t] = bu;

                for t2 in 0..prob.types.len() {
                    if t2 == t || prob.locked_unit[t2].is_some() {
                        continue;
                    }
                    let bu2 = real.best_key[t2];
                    if bu2 == bu {
                        continue;
                    }
                    if !prob.allowed_units[t].contains(&bu2)
                        || !prob.allowed_units[t2].contains(&bu)
                    {
                        continue;
                    }
                    work_key[t] = bu2;
                    work_key[t2] = bu;
                    let de = e0 - eval_key(&mut trial, &work_key);
                    work_key[t] = bu;
                    work_key[t2] = bu2;
                    if best_swap.map_or(true, |(bd, _)| de < bd) {
                        best_swap = Some((de, t2));
                    }
                }
            }

            let flip_de_s = best_flip
                .map(|(de, _)| format!("{:.3}", de))
                .unwrap_or_else(|| "-".to_string());
            let flip_u_s = best_flip
                .map(|(_, au)| prob.units[au].text.as_str())
                .unwrap_or("-");
            let swap_de_s = best_swap
                .map(|(de, _)| format!("{:.3}", de))
                .unwrap_or_else(|| "-".to_string());
            let swap_t_s = best_swap
                .map(|(_, t2)| prob.types[t2].as_str())
                .unwrap_or("-");

            let de_min = match (best_flip, best_swap) {
                (Some((df, _)), Some((ds, _))) => Some(df.min(ds)),
                (Some((df, _)), None) => Some(df),
                (None, Some((ds, _))) => Some(ds),
                (None, None) => None,
            };
            let status = if prob.locked_unit[t].is_some() {
                "LOCKED"
            } else if win_verdict != "ACEITE" {
                "INCONCLUSIVO"
            } else if bu == u1 && p1 >= 0.999 && de_min.map_or(false, |d| d >= 5.0) {
                "FIAVEL"
            } else {
                "INCERTO"
            };

            let _ = writeln!(
                out,
                "{}\t{}\t{}\t{:.4}\t{}\t{:.4}\t{}\t{:.4}\t{}\t{}\t{}\t{}\t{}\t{}",
                prob.types[t],
                prob.type_cnt[t],
                prob.units[u1].text,
                p1,
                if p2 > 0.0 { &prob.units[u2].text } else { "-" },
                p2,
                if p3 > 0.0 { &prob.units[u3].text } else { "-" },
                p3,
                prob.units[bu].text,
                flip_de_s,
                flip_u_s,
                swap_de_s,
                swap_t_s,
                status
            );
        }
        fs::write(pp, out).map_err(|e| format!("Failed to write {:?}: {}", pp, e))?;

        if let Some(seg0) = prob.segs.first() {
            let mut hole = String::new();
            for &t in seg0.iter().take(40) {
                let ps = &real.posteriors[t];
                let (u1, p1) = ps.get(0).copied().unwrap_or((0, 0.0));
                if p1 >= 0.70 {
                    hole.push_str(&prob.units[u1].text);
                } else {
                    let u2_txt = ps.get(1).map(|&(u, _)| prob.units[u].text.as_str()).unwrap_or("?");
                    let _ = write!(hole, "[{}:{}/{}]", prob.types[t], prob.units[u1].text, u2_txt);
                }
            }
            println!("hole_seg[0]: {}", hole);
        }
    }

    Ok(())
}
