//! Compiles kernels/{tank_fill,neighbours,cell_order,wcsph,wall_map,collector,pool,probes}.cu to PTX with nvcc (embedded via include_str!) and
//! kernels/cub_sort.cu to a static library (CUB grid sort and slot selection, C ABI).
//! compute_80 PTX is JIT-compiled by the driver for sm_86 (RTX 3090) and newer.
use std::{env, path::PathBuf, process::Command};

fn main() {
    let manifest = PathBuf::from(env::var("CARGO_MANIFEST_DIR").unwrap());
    let out_dir = PathBuf::from(env::var("OUT_DIR").unwrap());
    println!("cargo:rerun-if-env-changed=NVCC");
    let nvcc = env::var("NVCC").unwrap_or_else(|_| "nvcc".into());
    let run = |args: &[&str], src: &PathBuf| {
        println!("cargo:rerun-if-changed={}", src.display());
        let status = Command::new(&nvcc)
            .args(args)
            .arg(src)
            .status()
            .unwrap_or_else(|e| panic!("failed to run {nvcc} (set NVCC or add CUDA bin to PATH): {e}"));
        assert!(status.success(), "nvcc failed compiling {}", src.display());
    };
    let kernels = manifest.join("../../kernels");
    let ptx_as = |name: &str, to: &str, extra: &[&str]| {
        let out = out_dir.join(format!("{to}.ptx"));
        let mut a = vec!["-ptx", "-arch=compute_80"];
        a.extend_from_slice(extra);
        a.extend_from_slice(&["-o", out.to_str().unwrap()]);
        run(&a, &kernels.join(format!("{name}.cu")));
    };
    let ptx = |name: &str, extra: &[&str]| ptx_as(name, name, extra);
    ptx("tank_fill", &[]);
    // No FMA contraction: the distance test must match the host oracle bit for bit.
    ptx("neighbours", &["-fmad=false"]);
    // Particle state in cell order (M1-115): copies only.
    ptx("cell_order", &[]);
    // Cell-sorted dyadic-cell float4 listless traversal (M1-115 Tier-1 Step 2).
    ptx("listless", &[]);
    // Warp-AABB compacted & algebraically slimmed listless kernels (M1-115 CUDA floor sprint Lane 2, opt-in listless_slim_f32).
    ptx("listless_slim", &[]);
    ptx("wcsph", &[]);
    // Exact-wall map (M1-080): the wall terms without wall particles.
    ptx("wall_map", &[]);
    // The same kernels for maps stored as half floats (M1-115 step 4).
    ptx_as("wall_map", "wall_map_half", &["-DPS_MAP_HALF"]);
    // Block-sparse 4x4x4 exact-wall map variants (M1-116 Phase 1, opt-in wall_map_sparse).
    ptx_as("wall_map", "wall_map_sparse", &["-DPS_MAP_SPARSE"]);
    ptx_as("wall_map", "wall_map_sparse_half", &["-DPS_MAP_SPARSE", "-DPS_MAP_HALF"]);
    // Clean multi-body FP32 exact-wall map kernels (M1-115 CUDA floor sprint Lane 1, opt-in wall_map_fast_f32).
    ptx("wall_map_fast", &[]);
    ptx_as("wall_map_fast", "wall_map_fast_half", &["-DPS_MAP_HALF"]);
    ptx_as("wall_map_fast", "wall_map_fast_sparse", &["-DPS_MAP_SPARSE"]);
    ptx_as("wall_map_fast", "wall_map_fast_sparse_half", &["-DPS_MAP_SPARSE", "-DPS_MAP_HALF"]);
    // Collector crossing test: no FMA, so the host mirror decides bit for bit like the device.
    ptx("collector", &["-fmad=false"]);
    // Pool, emitters, drains, ledger (M1-011): the drain crossing test mirrors the collector rule, no FMA.
    ptx("pool", &["-fmad=false"]);
    // Dam-break wall pressure gauges and front tracker (M1-012).
    ptx("probes", &[]);
    // CUB grid sort: static library with a C ABI, linked against the static CUDA runtime.
    let lib = out_dir.join("libps_cub.a");
    run(
        &["-lib", "-O3", "-gencode", "arch=compute_80,code=[sm_80,compute_80]", "-gencode", "arch=compute_86,code=sm_86",
          "-o", lib.to_str().unwrap()],
        &kernels.join("cub_sort.cu"),
    );
    let cuda_lib = env::var("CUDA_LIB_DIR").map(PathBuf::from).unwrap_or_else(|_| {
        let which = Command::new("sh").args(["-c", &format!("command -v {nvcc}")]).output().expect("locate nvcc");
        let bin = PathBuf::from(String::from_utf8_lossy(&which.stdout).trim().to_string());
        let root = std::fs::canonicalize(&bin).unwrap_or(bin).parent().unwrap().parent().unwrap().to_path_buf();
        for d in ["lib64", "targets/x86_64-linux/lib"] {
            if root.join(d).join("libcudart_static.a").exists() { return root.join(d); }
        }
        panic!("libcudart_static.a not found under {}; set CUDA_LIB_DIR", root.display())
    });
    println!("cargo:rerun-if-env-changed=CUDA_LIB_DIR");
    println!("cargo:rustc-link-search=native={}", out_dir.display());
    println!("cargo:rustc-link-search=native={}", cuda_lib.display());
    println!("cargo:rustc-link-lib=static=ps_cub");
    println!("cargo:rustc-link-lib=static=cudart_static");
    for l in ["stdc++", "dl", "rt", "pthread"] {
        println!("cargo:rustc-link-lib=dylib={l}");
    }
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
