use std::fs::File;
use std::io::{BufReader, Read};
use std::path::Path;

pub const EXPECTED_LEN: usize = 26 * 26 * 26 * 26 * 26; // 11_881_376
pub const N2: usize = 26 * 26;
pub const N3: usize = 26 * 26 * 26;
pub const N4: usize = 26 * 26 * 26 * 26;

pub struct NgramModel {
    pub unk_lp: f32,
    pub fr: [f64; 26],
    pub fr_1l: [f64; 26],
    pub lp: Vec<f32>,
    pub lp1: Vec<f32>,
    pub lp2: Vec<f32>,
    pub lp3: Vec<f32>,
    pub lp4: Vec<f32>,
}

fn read_u16_be<R: Read>(r: &mut R) -> std::io::Result<u16> {
    let mut b = [0u8; 2];
    r.read_exact(&mut b)?;
    Ok(u16::from_be_bytes(b))
}

fn read_u32_be<R: Read>(r: &mut R) -> std::io::Result<u32> {
    let mut b = [0u8; 4];
    r.read_exact(&mut b)?;
    Ok(u32::from_be_bytes(b))
}

fn read_i64_be<R: Read>(r: &mut R) -> std::io::Result<i64> {
    let mut b = [0u8; 8];
    r.read_exact(&mut b)?;
    Ok(i64::from_be_bytes(b))
}

fn read_f32_be<R: Read>(r: &mut R) -> std::io::Result<f32> {
    let mut b = [0u8; 4];
    r.read_exact(&mut b)?;
    Ok(f32::from_be_bytes(b))
}

impl NgramModel {
    pub fn load_backoff(path: &Path, fold_uv_ij: bool) -> Result<Self, String> {
        let fh = File::open(path).map_err(|e| format!("Failed to open {:?}: {}", path, e))?;
        let mut r = BufReader::new(fh);

        let magic = read_u32_be(&mut r).map_err(|e| e.to_string())?;
        if magic != 0x5A4D_4D43 {
            return Err(format!("Bad magic 0x{:08x}", magic));
        }
        let version = read_u32_be(&mut r).map_err(|e| e.to_string())?;
        let order = read_u32_be(&mut r).map_err(|e| e.to_string())?;
        let _max_ngrams = read_u32_be(&mut r).map_err(|e| e.to_string())?;
        if version != 1 || order != 5 {
            return Err(format!("Unsupported version/order {}/{}", version, order));
        }
        let unk_p = read_f32_be(&mut r).map_err(|e| e.to_string())?;
        let unk_lp = if unk_p > 0.0 { unk_p.ln() } else { -25.0 };
        let _total_nodes = read_u32_be(&mut r).map_err(|e| e.to_string())?;
        let first_order_count = read_u32_be(&mut r).map_err(|e| e.to_string())?;

        let mut fr = [1.0 / 26.0; 26];
        let mut tot_cnt = 0.0f64;
        for _ in 0..first_order_count {
            let ch = read_u16_be(&mut r).map_err(|e| e.to_string())?;
            let cnt = read_i64_be(&mut r).map_err(|e| e.to_string())?;
            let _skip = read_i64_be(&mut r).map_err(|e| e.to_string())?;
            let idx = if (b'a' as u16..=b'z' as u16).contains(&ch) {
                Some((ch - b'a' as u16) as usize)
            } else if (b'A' as u16..=b'Z' as u16).contains(&ch) {
                Some((ch - b'A' as u16) as usize)
            } else {
                None
            };
            if let Some(i) = idx {
                fr[i] = cnt as f64;
                tot_cnt += cnt as f64;
            }
        }
        if tot_cnt > 0.0 {
            for v in &mut fr {
                *v /= tot_cnt;
            }
        }
        if fold_uv_ij {
            fr[8] += fr[9];
            fr[9] = 0.0;
            fr[20] += fr[21];
            fr[21] = 0.0;
        }
        let mut fr_1l = [0.0f64; 26];
        let mut sum_1l = 0.0f64;
        let active_n = if fold_uv_ij { 24.0 } else { 26.0 };
        for i in 0..26 {
            if fold_uv_ij && (i == 9 || i == 21) {
                fr_1l[i] = 0.0;
            } else {
                fr_1l[i] = 0.70 * fr[i] + 0.30 / active_n;
                sum_1l += fr_1l[i];
            }
        }
        for v in &mut fr_1l {
            *v /= sum_1l;
        }

        let arr_len = read_u32_be(&mut r).map_err(|e| e.to_string())? as usize;
        if arr_len != EXPECTED_LEN {
            return Err(format!("Unexpected 5gram array len {}", arr_len));
        }
        let mut raw = vec![0u8; arr_len * 4];
        r.read_exact(&mut raw).map_err(|e| e.to_string())?;
        let mut lp = Vec::with_capacity(arr_len);
        for chunk in raw.chunks_exact(4) {
            let v = f32::from_be_bytes([chunk[0], chunk[1], chunk[2], chunk[3]]);
            lp.push(if v == 0.0 { unk_lp } else { v });
        }

        let mut m = Self {
            unk_lp,
            fr,
            fr_1l,
            lp,
            lp1: Vec::new(),
            lp2: Vec::new(),
            lp3: Vec::new(),
            lp4: Vec::new(),
        };
        m.convert_to_backoff_cond(153_800_000.0, 5.0, 10.0, 15.0, 20.0, fold_uv_ij);
        Ok(m)
    }

    fn convert_to_backoff_cond(&mut self, n_corpus: f64, a2: f64, a3: f64, a4: f64, a5: f64, fold_uv_ij: bool) {
        let mut c1 = [0.0f64; 26];
        let mut c2 = vec![0.0f64; N2];
        let mut c3 = vec![0.0f64; N3];
        let mut c4 = vec![0.0f64; N4];
        let mut n4_ctx = vec![0.0f64; N4];

        let thresh = self.unk_lp + 0.01;
        #[inline(always)]
        fn fold_ch(c: usize) -> usize {
            match c {
                9 => 8,
                21 => 20,
                _ => c,
            }
        }
        #[inline(always)]
        fn is_folded_out(c: usize) -> bool {
            c == 9 || c == 21
        }
        #[inline(always)]
        fn safe_ln(v: f64) -> f32 {
            if v > 0.0 { v.ln() as f32 } else { -30.0 }
        }
        if fold_uv_ij {
            let mut fidx_src = 0usize;
            for a in 0..26 {
                let fa = fold_ch(a);
                for b in 0..26 {
                    let fb = fold_ch(b);
                    for c in 0..26 {
                        let fc = fold_ch(c);
                        for d in 0..26 {
                            let fd = fold_ch(d);
                            for e in 0..26 {
                                let fe = fold_ch(e);
                                let val = self.lp[fidx_src];
                                let cnt = if val > thresh {
                                    ((val as f64).exp() * n_corpus) as f32
                                } else {
                                    0.0f32
                                };
                                let fidx = (((fa * 26 + fb) * 26 + fc) * 26 + fd) * 26 + fe;
                                if fidx == fidx_src {
                                    self.lp[fidx_src] = cnt;
                                } else {
                                    self.lp[fidx] += cnt;
                                    self.lp[fidx_src] = 0.0;
                                }
                                fidx_src += 1;
                            }
                        }
                    }
                }
            }
        }
        let mut idx = 0usize;
        for a in 0..26 {
            for b in 0..26 {
                for c in 0..26 {
                    let ctx4 = ((a * 26 + b) * 26 + c) * 26;
                    for d in 0..26 {
                        let bcd_base = ((b * 26 + c) * 26 + d) * 26;
                        let cd_base = (c * 26 + d) * 26;
                        let d_base = d * 26;
                        let mut row_sum = 0.0f64;
                        for e in 0..26 {
                            let val = self.lp[idx];
                            let cnt = if fold_uv_ij {
                                if val > 0.0 { val as f64 } else { 0.0 }
                            } else if val > thresh {
                                (val as f64).exp() * n_corpus
                            } else {
                                0.0
                            };
                            if cnt > 0.0 {
                                c4[bcd_base + e] += cnt;
                                c3[cd_base + e] += cnt;
                                c2[d_base + e] += cnt;
                                c1[e] += cnt;
                                row_sum += cnt;
                            }
                            idx += 1;
                        }
                        n4_ctx[ctx4 + d] = row_sum;
                    }
                }
            }
        }

        let sum1: f64 = c1.iter().sum();
        let denom1 = sum1 + if fold_uv_ij { 24.0 } else { 26.0 };
        let mut p1 = [0.0f64; 26];
        self.lp1 = vec![0.0f32; 26];
        for e in 0..26 {
            if fold_uv_ij && is_folded_out(e) {
                p1[e] = 0.0;
                self.lp1[e] = -30.0;
            } else {
                p1[e] = (c1[e] + 1.0) / denom1;
                self.lp1[e] = p1[e].ln() as f32;
            }
        }

        let mut p2 = vec![0.0f64; N2];
        self.lp2 = vec![0.0f32; N2];
        for d in 0..26 {
            let base = d * 26;
            let sd: f64 = c2[base..base + 26].iter().sum();
            for e in 0..26 {
                let v = (c2[base + e] + a2 * p1[e]) / (sd + a2);
                p2[base + e] = v;
                self.lp2[base + e] = safe_ln(v);
            }
        }

        let mut p3 = vec![0.0f64; N3];
        self.lp3 = vec![0.0f32; N3];
        for c in 0..26 {
            for d in 0..26 {
                let base = (c * 26 + d) * 26;
                let d_base = d * 26;
                let scd: f64 = c3[base..base + 26].iter().sum();
                for e in 0..26 {
                    let v = (c3[base + e] + a3 * p2[d_base + e]) / (scd + a3);
                    p3[base + e] = v;
                    self.lp3[base + e] = safe_ln(v);
                }
            }
        }

        let mut p4 = vec![0.0f64; N4];
        self.lp4 = vec![0.0f32; N4];
        for b in 0..26 {
            for c in 0..26 {
                for d in 0..26 {
                    let base = ((b * 26 + c) * 26 + d) * 26;
                    let cd_base = (c * 26 + d) * 26;
                    let sbcd: f64 = c4[base..base + 26].iter().sum();
                    for e in 0..26 {
                        let v = (c4[base + e] + a4 * p3[cd_base + e]) / (sbcd + a4);
                        p4[base + e] = v;
                        self.lp4[base + e] = safe_ln(v);
                    }
                }
            }
        }

        idx = 0;
        for a in 0..26 {
            for b in 0..26 {
                for c in 0..26 {
                    let ctx4 = ((a * 26 + b) * 26 + c) * 26;
                    for d in 0..26 {
                        let bcd_base = ((b * 26 + c) * 26 + d) * 26;
                        let n4v = n4_ctx[ctx4 + d] + a5;
                        for e in 0..26 {
                            let val = self.lp[idx];
                            let cnt = if fold_uv_ij {
                                if val > 0.0 { val as f64 } else { 0.0 }
                            } else if val > thresh {
                                (val as f64).exp() * n_corpus
                            } else {
                                0.0
                            };
                            let p5v = (cnt + a5 * p4[bcd_base + e]) / n4v;
                            self.lp[idx] = safe_ln(p5v);
                            idx += 1;
                        }
                    }
                }
            }
        }
    }

    #[inline(always)]
    pub fn score5(&self, p: &[u8]) -> f32 {
        let idx = (((p[0] as usize * 26 + p[1] as usize) * 26 + p[2] as usize) * 26
            + p[3] as usize)
            * 26
            + p[4] as usize;
        self.lp[idx]
    }

    pub fn score_seq_bo(&self, buf: &[u8], include_prefix: bool) -> f64 {
        let mut s = 0.0f64;
        if buf.is_empty() {
            return 0.0;
        }
        if include_prefix {
            s += self.lp1[buf[0] as usize] as f64;
            if buf.len() >= 2 {
                s += self.lp2[buf[0] as usize * 26 + buf[1] as usize] as f64;
            }
            if buf.len() >= 3 {
                s += self.lp3[(buf[0] as usize * 26 + buf[1] as usize) * 26 + buf[2] as usize]
                    as f64;
            }
            if buf.len() >= 4 {
                s += self.lp4[((buf[0] as usize * 26 + buf[1] as usize) * 26 + buf[2] as usize)
                    * 26
                    + buf[3] as usize] as f64;
            }
        }
        for i in 4..buf.len() {
            s += self.score5(&buf[i - 4..=i]) as f64;
        }
        s
    }

    pub fn score_seq_bo3(&self, buf: &[u8], include_prefix: bool) -> f64 {
        let mut s = 0.0f64;
        if buf.is_empty() {
            return 0.0;
        }
        if include_prefix {
            s += self.lp1[buf[0] as usize] as f64;
            if buf.len() >= 2 {
                s += self.lp2[buf[0] as usize * 26 + buf[1] as usize] as f64;
            }
        }
        for i in 2..buf.len() {
            s += self.lp3[(buf[i - 2] as usize * 26 + buf[i - 1] as usize) * 26 + buf[i] as usize]
                as f64;
        }
        s
    }

    pub fn self_logp(&self, buf: &[u8]) -> f64 {
        self.score_seq_bo(buf, true)
    }

    pub fn self_logp3(&self, buf: &[u8]) -> f64 {
        self.score_seq_bo3(buf, true)
    }
}
