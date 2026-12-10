//! Compiles kernels/*.cu to PTX with nvcc at build time (embedded via include_str!).
//! compute_80 PTX is JIT-compiled by the driver for sm_86 (RTX 3090) and newer.
use std::{env, path::PathBuf, process::Command};

fn main() {
    let manifest = PathBuf::from(env::var("CARGO_MANIFEST_DIR").unwrap());
    let src = manifest.join("../../kernels/tank_fill.cu");
    let out = PathBuf::from(env::var("OUT_DIR").unwrap()).join("tank_fill.ptx");
    println!("cargo:rerun-if-changed={}", src.display());
    println!("cargo:rerun-if-env-changed=NVCC");
    let nvcc = env::var("NVCC").unwrap_or_else(|_| "nvcc".into());
    let status = Command::new(&nvcc)
        .args(["-ptx", "-arch=compute_80", "-o"])
        .arg(&out)
        .arg(&src)
        .status()
        .unwrap_or_else(|e| panic!("failed to run {nvcc} (set NVCC or add CUDA bin to PATH): {e}"));
    assert!(status.success(), "nvcc failed compiling {}", src.display());
    // Code revision for run records.
    let rev = Command::new("git")
        .args(["rev-parse", "HEAD"])
        .output()
        .ok()
        .filter(|o| o.status.success())
        .map(|o| String::from_utf8_lossy(&o.stdout).trim().to_string())
        .unwrap_or_else(|| "unknown".into());
    let dirty = Command::new("git")
        .args(["status", "--porcelain", "--untracked-files=no"])
        .output()
        .map(|o| !o.stdout.is_empty())
        .unwrap_or(false);
    println!("cargo:rustc-env=PS_GIT_REV={}{}", rev, if dirty { "-dirty" } else { "" });
    println!("cargo:rerun-if-changed=../../.git/HEAD");
    println!("cargo:rerun-if-changed=../../.git/index");
}
