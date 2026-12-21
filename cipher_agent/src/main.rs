mod model;
mod pattern;
mod profile;
mod solver;

use crate::pattern::{load_units, run_pattern};
use crate::profile::run_profile;
use crate::solver::{run_solve, SolveConfig};
use std::collections::HashMap;
use std::env;
use std::fs;
use std::path::PathBuf;

fn print_help() {
    eprintln!(
        "cipher_agent - Calibrated historical cipher profiler, pattern matcher & nomenclator solver\n\
         Usage:\n  \
           cipher_agent profile --segments <path>\n  \
           cipher_agent pattern --segments <path> --units <path> [--words w1,w2,...] [--dict <path>] [--mode <mode>] [--lock tok=unit,...] [--min-tokens 4] [--top 20]\n  \
           cipher_agent solve --segments <path> --units <path> --model <path> [--mode <homo|strat|strat_loose|strat21|nomenclator|free>] [--mdl-pen 0.0] [--lock tok=unit,...] [--restarts 16] [--sweeps 200] [--threads 4] [--check-shuf] [--fold-uv-ij] [--pair-polish]"
    );
}

fn parse_flag_val(args: &[String], i: &mut usize) -> Result<String, String> {
    *i += 1;
    args.get(*i)
        .cloned()
        .ok_or_else(|| format!("Missing value after {}", args[*i - 1]))
}

fn main() {
    let args: Vec<String> = env::args().collect();
    if args.len() < 2 {
        print_help();
        std::process::exit(1);
    }
    let cmd = args[1].as_str();
    let res = match cmd {
        "profile" => {
            let mut seg = None;
            let mut i = 2;
            while i < args.len() {
                match args[i].as_str() {
                    "--segments" => seg = Some(PathBuf::from(parse_flag_val(&args, &mut i).unwrap())),
                    other => {
                        eprintln!("Unknown flag: {}", other);
                        std::process::exit(1);
                    }
                }
                i += 1;
            }
            let p = seg.expect("--segments required");
            run_profile(&p)
        }
        "pattern" => {
            let mut seg = None;
            let mut units = None;
            let mut words_csv = String::new();
            let mut dict_path: Option<PathBuf> = None;
            let mut mode = "strat21".to_string();
            let mut lock_raw = String::new();
            let mut min_tokens = 4usize;
            let mut top_n = 20usize;

            let mut i = 2;
            while i < args.len() {
                match args[i].as_str() {
                    "--segments" => seg = Some(PathBuf::from(parse_flag_val(&args, &mut i).unwrap())),
                    "--units" => units = Some(PathBuf::from(parse_flag_val(&args, &mut i).unwrap())),
                    "--words" => words_csv = parse_flag_val(&args, &mut i).unwrap(),
                    "--dict" => dict_path = Some(PathBuf::from(parse_flag_val(&args, &mut i).unwrap())),
                    "--mode" => mode = parse_flag_val(&args, &mut i).unwrap(),
                    "--lock" => lock_raw = parse_flag_val(&args, &mut i).unwrap(),
                    "--min-tokens" => min_tokens = parse_flag_val(&args, &mut i).unwrap().parse().unwrap(),
                    "--top" => top_n = parse_flag_val(&args, &mut i).unwrap().parse().unwrap(),
                    other => {
                        eprintln!("Unknown flag: {}", other);
                        std::process::exit(1);
                    }
                }
                i += 1;
            }

            let sp = seg.expect("--segments required");
            let up = units.expect("--units required");
            let (_u, by_name) = load_units(&up).expect("load units");
            let mut locks = HashMap::new();
            for item in lock_raw.split(',').filter(|s| !s.trim().is_empty()) {
                let (k, v) = item.split_once('=').expect("invalid lock");
                let uid = *by_name.get(&v.trim().to_lowercase()).expect("unknown unit in lock");
                locks.insert(k.trim().to_string(), uid);
            }
            let mut words: Vec<String> = words_csv
                .split(',')
                .map(|s| s.trim().to_string())
                .filter(|s| !s.is_empty())
                .collect();
            if let Some(dp) = dict_path {
                let txt = fs::read_to_string(dp).expect("read dict");
                for l in txt.lines() {
                    let w = l.trim();
                    if !w.is_empty() && !w.starts_with('#') {
                        words.push(w.to_string());
                    }
                }
            }
            run_pattern(&sp, &up, &words, &mode, &locks, min_tokens, top_n)
        }
        "solve" => {
            let mut seg = None;
            let mut units = None;
            let mut model = None;
            let mut lock_raw = String::new();
            let mut soft_lock_raw = String::new();
            let mut dict_polish: Option<PathBuf> = None;
            let mut dump_posteriors: Option<PathBuf> = None;
            let mut cfg = SolveConfig::default();
            let mut check_shuf = false;

            let mut i = 2;
            while i < args.len() {
                match args[i].as_str() {
                    "--segments" => seg = Some(PathBuf::from(parse_flag_val(&args, &mut i).unwrap())),
                    "--units" => units = Some(PathBuf::from(parse_flag_val(&args, &mut i).unwrap())),
                    "--model" => model = Some(PathBuf::from(parse_flag_val(&args, &mut i).unwrap())),
                    "--mode" => cfg.mode = parse_flag_val(&args, &mut i).unwrap(),
                    "--lock" => lock_raw = parse_flag_val(&args, &mut i).unwrap(),
                    "--soft-lock" => soft_lock_raw = parse_flag_val(&args, &mut i).unwrap(),
                    "--soft-bonus" => cfg.soft_bonus = parse_flag_val(&args, &mut i).unwrap().parse().unwrap(),
                    "--restarts" => cfg.restarts = parse_flag_val(&args, &mut i).unwrap().parse().unwrap(),
                    "--sweeps" => cfg.sweeps = parse_flag_val(&args, &mut i).unwrap().parse().unwrap(),
                    "--polish-sweeps" => cfg.polish_sweeps = parse_flag_val(&args, &mut i).unwrap().parse().unwrap(),
                    "--reheat-sweeps" => cfg.reheat_sweeps = parse_flag_val(&args, &mut i).unwrap().parse().unwrap(),
                    "--max-let-hom" => cfg.max_let_hom = parse_flag_val(&args, &mut i).unwrap().parse().unwrap(),
                    "--mdl-pen" => cfg.mdl_pen = parse_flag_val(&args, &mut i).unwrap().parse().unwrap(),
                    "--w-kl" => cfg.w_kl = parse_flag_val(&args, &mut i).unwrap().parse().unwrap(),
                    "--w-mono" => cfg.w_mono = parse_flag_val(&args, &mut i).unwrap().parse().unwrap(),
                    "--w-lex" => cfg.w_lex = parse_flag_val(&args, &mut i).unwrap().parse().unwrap(),
                    "--w-prior" => cfg.w_prior = parse_flag_val(&args, &mut i).unwrap().parse().unwrap(),
                    "--dict-polish" => dict_polish = Some(PathBuf::from(parse_flag_val(&args, &mut i).unwrap())),
                    "--dump-posteriors" => dump_posteriors = Some(PathBuf::from(parse_flag_val(&args, &mut i).unwrap())),
                    "--pt" => cfg.use_pt = true,
                    "--fold-uv-ij" => cfg.fold_uv_ij = true,
                    "--pair-polish" => cfg.pair_polish = true,
                    "--threads" => cfg.threads = parse_flag_val(&args, &mut i).unwrap().parse().unwrap(),
                    "--seed" => cfg.seed = parse_flag_val(&args, &mut i).unwrap().parse().unwrap(),
                    "--check-shuf" => check_shuf = true,
                    other => {
                        eprintln!("Unknown flag: {}", other);
                        std::process::exit(1);
                    }
                }
                i += 1;
            }
            run_solve(
                &seg.expect("--segments required"),
                &units.expect("--units required"),
                &model.expect("--model required"),
                &lock_raw,
                &soft_lock_raw,
                dict_polish.as_deref(),
                dump_posteriors.as_deref(),
                &cfg,
                check_shuf,
            )
        }
        _ => {
            print_help();
            std::process::exit(1);
        }
    };

    if let Err(e) = res {
        eprintln!("Error: {}", e);
        std::process::exit(1);
    }
}
