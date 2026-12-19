use std::collections::HashMap;
use std::fs;
use std::path::Path;

pub struct Rng(pub u64);

impl Rng {
    #[inline]
    pub fn next_u64(&mut self) -> u64 {
        let mut x = self.0;
        x ^= x << 13;
        x ^= x >> 7;
        x ^= x << 17;
        self.0 = x;
        x
    }
    #[inline]
    pub fn gen_range(&mut self, n: usize) -> usize {
        (self.next_u64() % n as u64) as usize
    }
    #[inline]
    pub fn next_f64(&mut self) -> f64 {
        ((self.next_u64() >> 11) as f64) * (1.0 / ((1u64 << 53) as f64))
    }
}

pub fn load_segments(path: &Path) -> Result<Vec<Vec<String>>, String> {
    let txt = fs::read_to_string(path).map_err(|e| format!("Failed to read {:?}: {}", path, e))?;
    let mut segs = Vec::new();
    for line in txt.lines() {
        let line = line.trim();
        if line.is_empty() || line.starts_with('#') {
            continue;
        }
        let toks: Vec<String> = line
            .split(|c: char| c.is_whitespace() || c == ';')
            .filter(|s| !s.is_empty())
            .map(|s| s.to_string())
            .collect();
        if !toks.is_empty() {
            segs.push(toks);
        }
    }
    Ok(segs)
}

pub fn run_profile(seg_path: &Path) -> Result<(), String> {
    let segs = load_segments(seg_path)?;
    let flat: Vec<&str> = segs.iter().flat_map(|s| s.iter().map(|x| x.as_str())).collect();
    let n = flat.len();
    if n < 5 {
        return Err("Too few tokens to profile".into());
    }

    let mut cnt: HashMap<&str, usize> = HashMap::new();
    for &t in &flat {
        *cnt.entry(t).or_insert(0) += 1;
    }
    let t_uniq = cnt.len();
    let ic1_num: usize = cnt.values().map(|&c| c * c.saturating_sub(1)).sum();
    let ic1 = ic1_num as f64 / (n * (n - 1)) as f64;

    let mut doubled = 0usize;
    let mut total_adj = 0usize;
    let mut bi: HashMap<(&str, &str), usize> = HashMap::new();
    let mut tri: HashMap<(&str, &str, &str), usize> = HashMap::new();
    let mut quad: HashMap<(&str, &str, &str, &str), usize> = HashMap::new();
    for s in &segs {
        for i in 0..s.len().saturating_sub(1) {
            total_adj += 1;
            if s[i] == s[i + 1] {
                doubled += 1;
            }
            *bi.entry((s[i].as_str(), s[i + 1].as_str())).or_insert(0) += 1;
        }
        for i in 0..s.len().saturating_sub(2) {
            *tri.entry((s[i].as_str(), s[i + 1].as_str(), s[i + 2].as_str()))
                .or_insert(0) += 1;
        }
        for i in 0..s.len().saturating_sub(3) {
            *quad
                .entry((
                    s[i].as_str(),
                    s[i + 1].as_str(),
                    s[i + 2].as_str(),
                    s[i + 3].as_str(),
                ))
                .or_insert(0) += 1;
        }
    }

    let bi_tot: usize = bi.values().sum();
    let ic2_num: usize = bi.values().map(|&c| c * c.saturating_sub(1)).sum();
    let ic2 = ic2_num as f64 / (bi_tot * bi_tot.saturating_sub(1).max(1)) as f64;
    let rep_bi: usize = bi.values().filter(|&&c| c >= 2).sum();

    let mut rng = Rng(1234567);
    let mut shuf: Vec<&str> = flat.clone();
    let mut shuf_ic2_sum = 0.0;
    let trials = 100usize;
    for _ in 0..trials {
        for i in (1..shuf.len()).rev() {
            let j = rng.gen_range(i + 1);
            shuf.swap(i, j);
        }
        let mut sbi: HashMap<(&str, &str), usize> = HashMap::new();
        let mut pos = 0usize;
        for s in &segs {
            for i in 0..s.len().saturating_sub(1) {
                *sbi.entry((shuf[pos + i], shuf[pos + i + 1])).or_insert(0) += 1;
            }
            pos += s.len();
        }
        let num: usize = sbi.values().map(|&c| c * c.saturating_sub(1)).sum();
        shuf_ic2_sum += num as f64 / (bi_tot * bi_tot.saturating_sub(1).max(1)) as f64;
    }
    let shuf_ic2 = shuf_ic2_sum / trials as f64;

    println!("=== CIPHER PROFILE: {:?} ===", seg_path);
    println!(
        "Segments: {} | Tokens (N): {} | Unique (T): {} | N/T: {:.2}",
        segs.len(),
        n,
        t_uniq,
        n as f64 / t_uniq as f64
    );
    println!(
        "IC1: {:.5} (random 1/T={:.5}) | IC2: {:.6} (shuffled={:.6}, ratio={:.2}x)",
        ic1,
        1.0 / t_uniq as f64,
        ic2,
        shuf_ic2,
        if shuf_ic2 > 0.0 { ic2 / shuf_ic2 } else { 0.0 }
    );
    println!(
        "Doubled adjacent: {}/{} ({:.2}%) | Repeated bigrams: {}/{} ({:.1}%)",
        doubled,
        total_adj,
        100.0 * doubled as f64 / total_adj.max(1) as f64,
        rep_bi,
        bi_tot,
        100.0 * rep_bi as f64 / bi_tot.max(1) as f64
    );

    let mut top_toks: Vec<(&str, usize)> = cnt.into_iter().collect();
    top_toks.sort_by(|a, b| b.1.cmp(&a.1).then_with(|| a.0.cmp(b.0)));
    print!("Top 15 tokens:");
    for (t, c) in top_toks.iter().take(15) {
        print!(" {}({})", t, c);
    }
    println!();

    let mut top_tri: Vec<_> = tri.into_iter().filter(|&(_, c)| c >= 2).collect();
    top_tri.sort_by(|a, b| b.1.cmp(&a.1));
    if !top_tri.is_empty() {
        println!("Top repeated 3-grams:");
        for ((a, b, c), cnt) in top_tri.iter().take(10) {
            println!("  x{}: {} {} {}", cnt, a, b, c);
        }
    }

    let mut top_quad: Vec<_> = quad.into_iter().filter(|&(_, c)| c >= 2).collect();
    top_quad.sort_by(|a, b| b.1.cmp(&a.1));
    if !top_quad.is_empty() {
        println!("Top repeated 4-grams:");
        for ((a, b, c, d), cnt) in top_quad.iter().take(10) {
            println!("  x{}: {} {} {} {}", cnt, a, b, c, d);
        }
    }

    let priors = analyze_priors(&segs);
    if !priors.vowels.is_empty() {
        println!("Sukhotin vowel cluster ({}): {}", priors.vowels.len(), priors.vowels.join(" "));
    }
    if !priors.homophone_pairs.is_empty() {
        print!("Homophone pair candidates (cos>=0.42):");
        for (a, b, sim) in priors.homophone_pairs.iter().take(10) {
            print!(" {}~{}({:.2})", a, b, sim);
        }
        println!();
    }
    if !priors.null_cands.is_empty() {
        print!("High-entropy (null/sep) candidates:");
        for (t, h, c) in priors.null_cands.iter().take(5) {
            print!(" {}({:.2},n={})", t, h, c);
        }
        println!();
    }

    Ok(())
}

#[derive(Clone, Default)]
pub struct StructuralPriors {
    pub vowels: Vec<String>,
    pub homophone_pairs: Vec<(String, String, f64)>,
    pub null_cands: Vec<(String, f64, usize)>,
}

pub fn analyze_priors(segs: &[Vec<String>]) -> StructuralPriors {
    let mut cnt: HashMap<&str, usize> = HashMap::new();
    for s in segs {
        for tok in s {
            *cnt.entry(tok.as_str()).or_insert(0) += 1;
        }
    }
    let mut top_toks: Vec<(&str, usize)> = cnt.into_iter().collect();
    top_toks.sort_by(|a, b| b.1.cmp(&a.1).then_with(|| a.0.cmp(b.0)));

    let max_idx = top_toks.len().min(80);
    if max_idx < 6 {
        return StructuralPriors::default();
    }

    let idx_toks: Vec<&str> = top_toks.iter().take(max_idx).map(|&(t, _)| t).collect();
    let mut t_to_id: HashMap<&str, usize> = HashMap::new();
    for (i, &t) in idx_toks.iter().enumerate() {
        t_to_id.insert(t, i);
    }
    let mut adj = vec![vec![0.0f64; max_idx]; max_idx];
    let mut left_ctx = vec![vec![0.0f64; max_idx]; max_idx];
    let mut right_ctx = vec![vec![0.0f64; max_idx]; max_idx];
    let mut tok_cnt = vec![0usize; max_idx];
    for s in segs {
        for (pos, tok) in s.iter().enumerate() {
            if let Some(&id) = t_to_id.get(tok.as_str()) {
                tok_cnt[id] += 1;
                if pos > 0 {
                    if let Some(&lid) = t_to_id.get(s[pos - 1].as_str()) {
                        left_ctx[id][lid] += 1.0;
                        if id != lid {
                            adj[id][lid] += 1.0;
                            adj[lid][id] += 1.0;
                        }
                    }
                }
                if pos + 1 < s.len() {
                    if let Some(&rid) = t_to_id.get(s[pos + 1].as_str()) {
                        right_ctx[id][rid] += 1.0;
                        if id != rid {
                            adj[id][rid] += 1.0;
                            adj[rid][id] += 1.0;
                        }
                    }
                }
            }
        }
    }

    // 1. Sukhotin Vowel Classifier
    let mut row_sum: Vec<f64> = (0..max_idx).map(|i| adj[i].iter().sum::<f64>()).collect();
    let mut is_vowel = vec![false; max_idx];
    let mut vowels = Vec::new();
    for _ in 0..(max_idx / 2).min(18) {
        let mut best_i = None;
        let mut best_v = 0.0f64;
        for i in 0..max_idx {
            if !is_vowel[i] && tok_cnt[i] >= 3 && row_sum[i] > best_v {
                best_v = row_sum[i];
                best_i = Some(i);
            }
        }
        if let Some(v) = best_i {
            is_vowel[v] = true;
            vowels.push(idx_toks[v].to_string());
            for j in 0..max_idx {
                if !is_vowel[j] {
                    row_sum[j] -= 2.0 * adj[v][j];
                }
            }
        } else {
            break;
        }
    }

    // 2. Context Cosine Similarity for Homophone Pair Detection (cnt >= 5)
    let mut vecs: Vec<Vec<f64>> = Vec::with_capacity(max_idx);
    let mut norms: Vec<f64> = Vec::with_capacity(max_idx);
    for i in 0..max_idx {
        let mut v = Vec::with_capacity(2 * max_idx);
        v.extend_from_slice(&left_ctx[i]);
        v.extend_from_slice(&right_ctx[i]);
        let norm = v.iter().map(|x| x * x).sum::<f64>().sqrt();
        vecs.push(v);
        norms.push(norm);
    }
    let mut homophone_pairs: Vec<(String, String, f64)> = Vec::new();
    for i in 0..max_idx {
        if tok_cnt[i] < 5 || norms[i] == 0.0 {
            continue;
        }
        for j in (i + 1)..max_idx {
            if tok_cnt[j] < 5 || norms[j] == 0.0 {
                continue;
            }
            let dot: f64 = vecs[i].iter().zip(vecs[j].iter()).map(|(a, b)| a * b).sum();
            let sim = dot / (norms[i] * norms[j]);
            if sim >= 0.42 {
                homophone_pairs.push((idx_toks[i].to_string(), idx_toks[j].to_string(), sim));
            }
        }
    }
    homophone_pairs.sort_by(|a, b| b.2.partial_cmp(&a.2).unwrap());

    // 3. Null / Separator Candidates (normalized context entropy among cnt >= 8)
    let mut null_cands: Vec<(String, f64, usize)> = Vec::new();
    for i in 0..max_idx {
        if tok_cnt[i] < 8 {
            continue;
        }
        let tot_r: f64 = right_ctx[i].iter().sum();
        if tot_r <= 0.0 {
            continue;
        }
        let mut h = 0.0f64;
        for &c in &right_ctx[i] {
            if c > 0.0 {
                let p = c / tot_r;
                h -= p * p.ln();
            }
        }
        let h_norm = h / (max_idx as f64).ln().max(1.0);
        null_cands.push((idx_toks[i].to_string(), h_norm, tok_cnt[i]));
    }
    null_cands.sort_by(|a, b| b.1.partial_cmp(&a.1).unwrap());

    StructuralPriors {
        vowels,
        homophone_pairs,
        null_cands,
    }
}
