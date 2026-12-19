use crate::profile::load_segments;
use std::collections::{HashMap, HashSet};
use std::fs;
use std::path::Path;

#[derive(Clone, Debug)]
pub struct Unit {
    pub text: String,
    pub chars: Vec<u8>,
}

pub fn load_units(path: &Path) -> Result<(Vec<Unit>, HashMap<String, usize>), String> {
    let txt = fs::read_to_string(path).map_err(|e| format!("Failed to read {:?}: {}", path, e))?;
    let mut units = Vec::new();
    let mut by_name = HashMap::new();
    for line in txt.lines() {
        let line = line.trim();
        if line.is_empty() || line.starts_with('#') {
            continue;
        }
        let parts: Vec<&str> = line.split('\t').collect();
        if parts.len() < 2 {
            continue;
        }
        let name = parts[1].trim().to_lowercase();
        if name.is_empty() || !name.bytes().all(|b| b.is_ascii_lowercase()) {
            continue;
        }
        if by_name.contains_key(&name) {
            continue;
        }
        let chars: Vec<u8> = name.bytes().map(|b| b - b'a').collect();
        let idx = units.len();
        by_name.insert(name.clone(), idx);
        units.push(Unit { text: name, chars });
    }
    Ok((units, by_name))
}

pub fn mode_allows(mode: &str, tok: &str, ulen: usize) -> bool {
    let cl = tok.len();
    match mode {
        "homo" => ulen == 1,
        "strat" => {
            (cl == 2 && ulen == 1)
                || (cl == 3 && (ulen == 2 || ulen == 3))
                || (cl == 4 && (2..=4).contains(&ulen))
        }
        "strat_loose" => {
            (cl == 2 && (ulen == 1 || ulen == 2))
                || (cl == 3 && (1..=3).contains(&ulen))
                || (cl == 4 && (2..=4).contains(&ulen))
        }
        "strat21" => {
            (cl == 2 && ulen == 1)
                || (cl == 3 && (1..=3).contains(&ulen))
                || (cl == 4 && (2..=4).contains(&ulen))
        }
        "nomenclator" => {
            (cl == 2 && ulen == 1) || (cl == 3 && (1..=3).contains(&ulen)) || (cl == 4 && ulen >= 2)
        }
        "mixed" => {
            let is_num = tok.bytes().all(|b| b.is_ascii_digit());
            if !is_num {
                ulen == 1
            } else if cl >= 2 {
                (1..=4).contains(&ulen)
            } else {
                ulen == 1 || ulen == 2
            }
        }
        _ => true,
    }
}

fn decompose_word(
    word: &str,
    by_len: &[Vec<usize>],
    units: &[Unit],
    cur: &mut Vec<usize>,
    out: &mut Vec<Vec<usize>>,
    max_decomps: usize,
) {
    if out.len() >= max_decomps {
        return;
    }
    if word.is_empty() {
        out.push(cur.clone());
        return;
    }
    let max_k = word.len().min(by_len.len().saturating_sub(1));
    // Prefer multi-char units first to keep decompositions compact
    for k in (1..=max_k).rev() {
        let prefix = &word[..k];
        for &uid in &by_len[k] {
            if units[uid].text == prefix {
                cur.push(uid);
                decompose_word(&word[k..], by_len, units, cur, out, max_decomps);
                cur.pop();
                if out.len() >= max_decomps {
                    return;
                }
            }
        }
    }
}

#[derive(Clone)]
struct MatchHit {
    score: f64,
    word: String,
    seg_id: usize,
    pos: usize,
    exact_repeats: usize,
    locked_hits: usize,
    toks: Vec<String>,
    unit_strs: Vec<String>,
}

pub fn run_pattern(
    seg_path: &Path,
    units_path: &Path,
    words: &[String],
    mode: &str,
    locks: &HashMap<String, usize>,
    min_tokens: usize,
    top_n: usize,
) -> Result<(), String> {
    let segs = load_segments(seg_path)?;
    let (units, _by_name) = load_units(units_path)?;
    let max_ulen = units.iter().map(|u| u.text.len()).max().unwrap_or(1);
    let mut by_len = vec![Vec::new(); max_ulen + 1];
    for (idx, u) in units.iter().enumerate() {
        by_len[u.text.len()].push(idx);
    }

    let mut hits: Vec<MatchHit> = Vec::new();
    let mut seen_sig: HashSet<(String, usize, usize)> = HashSet::new();

    for raw_w in words {
        let w: String = raw_w
            .trim()
            .to_lowercase()
            .bytes()
            .filter(|b| b.is_ascii_lowercase())
            .map(|b| b as char)
            .collect();
        if w.len() < 4 {
            continue;
        }
        let mut decomps = Vec::new();
        let mut cur = Vec::new();
        decompose_word(&w, &by_len, &units, &mut cur, &mut decomps, 64);

        for seq in decomps {
            let k = seq.len();
            if k < min_tokens {
                continue;
            }
            // Count internal unit repeats in the decomposition
            let mut u_pos: HashMap<usize, Vec<usize>> = HashMap::new();
            for (j, &uid) in seq.iter().enumerate() {
                u_pos.entry(uid).or_default().push(j);
            }

            for (si, seg) in segs.iter().enumerate() {
                if seg.len() < k {
                    continue;
                }
                for i in 0..=seg.len() - k {
                    let mut ok = true;
                    let mut locked_hits = 0usize;
                    let mut tok_to_u: HashMap<&str, usize> = HashMap::new();
                    for j in 0..k {
                        let tok = seg[i + j].as_str();
                        let uid = seq[j];
                        if !mode_allows(mode, tok, units[uid].text.len()) {
                            ok = false;
                            break;
                        }
                        if let Some(&lk) = locks.get(tok) {
                            if lk != uid {
                                ok = false;
                                break;
                            }
                            locked_hits += 1;
                        }
                        if let Some(&prev_u) = tok_to_u.get(tok) {
                            if prev_u != uid {
                                ok = false;
                                break;
                            }
                        } else {
                            tok_to_u.insert(tok, uid);
                        }
                    }
                    if !ok {
                        continue;
                    }

                    // Check exact token repeats where unit repeats inside the word
                    let mut exact_repeats = 0usize;
                    let mut unit_splits = 0usize;
                    for positions in u_pos.values() {
                        if positions.len() >= 2 {
                            let first_tok = seg[i + positions[0]].as_str();
                            let all_same = positions[1..]
                                .iter()
                                .all(|&p| seg[i + p].as_str() == first_tok);
                            if all_same {
                                exact_repeats += positions.len() - 1;
                            } else {
                                unit_splits += positions.len() - 1;
                            }
                        }
                    }

                    // Require at least some structural constraint (repeat or lock or long match)
                    if exact_repeats == 0 && locked_hits == 0 && k < 6 {
                        continue;
                    }

                    let score = k as f64 + 3.0 * exact_repeats as f64 + 3.5 * locked_hits as f64
                        - 0.75 * unit_splits as f64;
                    if seen_sig.insert((w.clone(), si, i)) {
                        hits.push(MatchHit {
                            score,
                            word: w.clone(),
                            seg_id: si,
                            pos: i,
                            exact_repeats,
                            locked_hits,
                            toks: seg[i..i + k].to_vec(),
                            unit_strs: seq.iter().map(|&u| units[u].text.clone()).collect(),
                        });
                    }
                }
            }
        }
    }

    hits.sort_by(|a, b| b.score.partial_cmp(&a.score).unwrap());
    println!(
        "=== PATTERN MATCHER: {} words, mode={}, locks={} -> {} hits ===",
        words.len(),
        mode,
        locks.len(),
        hits.len()
    );
    for h in hits.iter().take(top_n) {
        let pairs: Vec<String> = h
            .toks
            .iter()
            .zip(h.unit_strs.iter())
            .map(|(t, u)| format!("{}={}", t, u))
            .collect();
        println!(
            "  score={:5.2} | word={:16} | seg{}@{} | rep={} lock={} | {}",
            h.score,
            h.word,
            h.seg_id,
            h.pos,
            h.exact_repeats,
            h.locked_hits,
            pairs.join(",")
        );
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_decompose_gesandtschafts() {
        let units = vec![
            Unit { text: "s".into(), chars: vec![18] },
            Unit { text: "t".into(), chars: vec![19] },
            Unit { text: "n".into(), chars: vec![13] },
            Unit { text: "d".into(), chars: vec![3] },
            Unit { text: "ge".into(), chars: vec![6, 4] },
            Unit { text: "sa".into(), chars: vec![18, 0] },
            Unit { text: "ch".into(), chars: vec![2, 7] },
            Unit { text: "af".into(), chars: vec![0, 5] },
        ];
        let mut by_len = vec![Vec::new(); 3];
        for (i, u) in units.iter().enumerate() {
            by_len[u.text.len()].push(i);
        }
        let mut cur = Vec::new();
        let mut out = Vec::new();
        decompose_word("gesandtschafts", &by_len, &units, &mut cur, &mut out, 16);
        assert!(!out.is_empty());
        let first: Vec<&str> = out[0].iter().map(|&i| units[i].text.as_str()).collect();
        assert_eq!(first, vec!["ge", "sa", "n", "d", "t", "s", "ch", "af", "t", "s"]);
    }
}
