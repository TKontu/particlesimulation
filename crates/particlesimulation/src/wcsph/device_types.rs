//! Host/device data structures, GPU wall-map packs, and load-accounting helpers.
use cudarc::driver::{CudaFunction, CudaSlice, DeviceRepr, LaunchArgs, LaunchConfig, PushKernelArg};
use cudarc::nvrtc::Ptx;
use serde::Serialize;

use crate::pool::DevicePool;
use crate::wall_map::{reach::ReachMap, WallMap, WALL_MAP_FAST_HALF_PTX, WALL_MAP_PTX};
use crate::{Gpu, BLOCK_SIZE};

use super::params::{Precision, RiemannShearLimiter, ViscosityForm, WcsphParams};

/// Host snapshot of the fluid state.
pub struct Snapshot {
    pub pos: Vec<[f64; 3]>,
    pub vel: Vec<[f64; 3]>,
    pub rho: Vec<f64>,
}


/// What a step reads from the one before (M1-063; [`Solver::carried`]). The fluid buffers hold position, velocity and density.
pub struct Carried<'a> {
    pub fluid: [&'a mut CudaSlice<f64>; 7],
    pub removed: &'a mut CudaSlice<u32>,
    pub max_u2: &'a mut CudaSlice<u64>,
    pub non_finite: &'a mut CudaSlice<u32>,
    pub first_over: &'a mut CudaSlice<u32>,
    pub last_umax: &'a mut f64,
    pub pool: Option<&'a mut DevicePool>,
}

/// Per-wall-particle data beside positions: group (0 stationary, k >= 1 moved by body k - 1), unit normal
/// into the fluid at the rest pose and depth below the wall surface (both used by
/// [`WallVelocity::Extrapolated`], the normal also by [`WcsphParams::wall_dissipation_normal_only`]; zeros otherwise).
#[derive(Debug, Clone, Default)]
pub struct WallGeometry {
    pub groups: Vec<u32>,
    pub normals: Vec<[f64; 3]>,
    pub depths: Vec<f64>,
}

/// Summed fluid loads on one wall group: force [N] and moment about the global origin [N m] (f64).
#[derive(Debug, Clone, Copy, Default, PartialEq, Serialize)]
pub struct WallLoad {
    pub force_n: [f64; 3],
    pub moment_origin_nm: [f64; 3],
}

impl WallLoad {
    /// Moment about the axis through `o` along unit `a`: ((M_0 − o × F) · a).
    pub fn torque_about(&self, o: [f64; 3], a: [f64; 3]) -> f64 {
        let f = self.force_n;
        let oxf = [o[1] * f[2] - o[2] * f[1], o[2] * f[0] - o[0] * f[2], o[0] * f[1] - o[1] * f[0]];
        (0..3).map(|d| (self.moment_origin_nm[d] - oxf[d]) * a[d]).sum()
    }
}

/// Initial capacity (records) of the shared-contact list; it grows when a load step needs more.
pub(super) const SHARED_CAP0: usize = 4096;

/// `body_owner` value of a fluid particle that loads several bodies (PS_SHARED in kernels/wcsph.cu).
pub(super) const SHARED: u32 = u32::MAX;

/// Device buffers of the per-body load split (M1-018): 4 bytes per fluid particle plus 56 bytes per
/// (particle, body) contact of the particles that load several bodies at once.
pub(super) struct BodySplit {
    pub(super) owner: CudaSlice<u32>,
    pub(super) count: CudaSlice<u32>,
    /// (fluid id, group) per record.
    pub(super) key: CudaSlice<u32>,
    /// Force and moment about the global origin per record.
    pub(super) load: CudaSlice<f64>,
    pub(super) cap: usize,
    /// Records of the last load step.
    pub(super) used: usize,
}

pub(super) const WALL_LOAD_REDUCE_MAX_BLOCKS: u32 = 256;
pub(super) const GUARD_STATUS_WORDS: usize = 24;

/// Bounded GPU reduction scratch for deterministic 2-stage `wall_loads` / `wall_loads_by_body` (M1-115 Priority #3, Opt 3E).
pub(super) struct WallLoadReduceScratch {
    pub(super) partial: CudaSlice<f64>,
    pub(super) out: CudaSlice<f64>,
    pub(super) n_blocks: u32,
}

/// The numbers of one map on the device: single precision, or half floats with [`WcsphParams::wall_map_half`]. Each form has its own module of kernels.
pub(super) enum MapData { Single(CudaSlice<f32>), Half(CudaSlice<u16>) }

impl MapData {
    /// `half`: the map has been rounded ([`WallMap::round_to_half`]). The host then holds both forms of this one map until the upload is done.
    pub(super) fn upload(s: &std::sync::Arc<cudarc::driver::CudaStream>, m: &WallMap, half: bool) -> Result<Self, DynErr> {
        let src: &[f32] = match &m.sparse {
            Some(sp) => &sp.data,
            None => &m.data,
        };
        Ok(if half { MapData::Half(s.clone_htod(&m.to_halves())?) } else { MapData::Single(s.clone_htod(src)?) })
    }
    pub(super) fn bytes(&self) -> u64 { match self { MapData::Single(v) => v.num_bytes() as u64, MapData::Half(v) => v.num_bytes() as u64 } }
}

// SAFETY: passes on the argument of the slice inside, a device pointer in both forms; DeviceMaps::new loads the kernels that read this form.
unsafe impl<'a, 'b: 'a> PushKernelArg<&'b MapData> for cudarc::driver::LaunchArgs<'a> {
    fn arg(&mut self, d: &'b MapData) -> &mut Self { match d { MapData::Single(v) => self.arg(v), MapData::Half(v) => self.arg(v) } }
}

pub const LISTLESS_PTX: &str = include_str!(concat!(env!("OUT_DIR"), "/listless.ptx"));
pub const LISTLESS_SLIM_PTX: &str = include_str!(concat!(env!("OUT_DIR"), "/listless_slim.ptx"));

pub(super) const LISTLESS_WARPS_PER_BLOCK: u32 = 4;
pub(super) const LISTLESS_BLOCK_SIZE: u32 = 32 * LISTLESS_WARPS_PER_BLOCK;

pub(super) fn ll_warp_cfg(n_fluid: u32, dims: [u32; 3]) -> LaunchConfig {
    let total_cells = (dims[0] as u64 * dims[1] as u64 * dims[2] as u64).min(u32::MAX as u64) as u32;
    let max_warps = n_fluid.min(total_cells).max(1);
    let blocks = max_warps.div_ceil(LISTLESS_WARPS_PER_BLOCK).clamp(1, 4096);
    LaunchConfig { grid_dim: (blocks, 1, 1), block_dim: (LISTLESS_BLOCK_SIZE, 1, 1), shared_mem_bytes: 0 }
}

/// Warp-AABB compacted & algebraically slimmed listless kernels (`kernels/listless_slim.cu`, opt-in `wcsph.listless_slim_f32`).
/// Loaded only when `listless_slim_f32` is true (`0` extra module loads or device memory when false).
pub(super) struct ListlessSlimKernels {
    pub(super) f_dr_d0_np: CudaFunction,
    pub(super) f_dr_d0_pz: CudaFunction,
    pub(super) f_dr_d1_np: CudaFunction,
    pub(super) f_dr_d1_pz: CudaFunction,
    pub(super) f_rates_m_v0_t0_np: CudaFunction,
    pub(super) f_rates_m_v0_t0_pz: CudaFunction,
    pub(super) f_rates_m_v1_t0_np: CudaFunction,
    pub(super) f_rates_m_v1_t0_pz: CudaFunction,
    pub(super) f_rates_gen_np: CudaFunction,
    pub(super) f_rates_gen_pz: CudaFunction,
    pub(super) f_shift_np: CudaFunction,
    pub(super) f_shift_pz: CudaFunction,
    pub(super) f_bal_init_np: CudaFunction,
    pub(super) f_bal_init_pz: CudaFunction,
    pub(super) f_bal_gather: CudaFunction,
    pub(super) f_dr_d0_np_bal: CudaFunction,
    pub(super) f_dr_d0_pz_bal: CudaFunction,
    pub(super) f_dr_d1_np_bal: CudaFunction,
    pub(super) f_dr_d1_pz_bal: CudaFunction,
    pub(super) f_rates_m_v0_t0_np_bal: CudaFunction,
    pub(super) f_rates_m_v0_t0_pz_bal: CudaFunction,
    pub(super) f_rates_m_v1_t0_np_bal: CudaFunction,
    pub(super) f_rates_m_v1_t0_pz_bal: CudaFunction,
    pub(super) f_rates_gen_np_bal: CudaFunction,
    pub(super) f_rates_gen_pz_bal: CudaFunction,
    pub(super) f_rates_m_v0_t0_np_smag: CudaFunction,
    pub(super) f_rates_m_v0_t0_pz_smag: CudaFunction,
    pub(super) f_rates_m_v1_t0_np_smag: CudaFunction,
    pub(super) f_rates_m_v1_t0_pz_smag: CudaFunction,
    pub(super) f_rates_gen_np_smag: CudaFunction,
    pub(super) f_rates_gen_pz_smag: CudaFunction,
}

impl ListlessSlimKernels {
    pub(super) fn new(gpu: &Gpu) -> Result<Self, DynErr> {
        let m = gpu.ctx.load_module(Ptx::from_src(LISTLESS_SLIM_PTX))?;
        Ok(Self {
            f_dr_d0_np: m.load_function("ps_listless_density_rate_slim_f32_delta0_np")?,
            f_dr_d0_pz: m.load_function("ps_listless_density_rate_slim_f32_delta0_pz")?,
            f_dr_d1_np: m.load_function("ps_listless_density_rate_slim_f32_delta1_np")?,
            f_dr_d1_pz: m.load_function("ps_listless_density_rate_slim_f32_delta1_pz")?,
            f_rates_m_v0_t0_np: m.load_function("ps_listless_rates_nodrho_slim_f32_m_v0_t0_np")?,
            f_rates_m_v0_t0_pz: m.load_function("ps_listless_rates_nodrho_slim_f32_m_v0_t0_pz")?,
            f_rates_m_v1_t0_np: m.load_function("ps_listless_rates_nodrho_slim_f32_m_v1_t0_np")?,
            f_rates_m_v1_t0_pz: m.load_function("ps_listless_rates_nodrho_slim_f32_m_v1_t0_pz")?,
            f_rates_gen_np: m.load_function("ps_listless_rates_nodrho_slim_f32_gen_np")?,
            f_rates_gen_pz: m.load_function("ps_listless_rates_nodrho_slim_f32_gen_pz")?,
            f_shift_np: m.load_function("ps_listless_shift_map_slim_f32_np")?,
            f_shift_pz: m.load_function("ps_listless_shift_map_slim_f32_pz")?,
            f_bal_init_np: m.load_function("ps_listless_balsara_init_slim_f32_np")?,
            f_bal_init_pz: m.load_function("ps_listless_balsara_init_slim_f32_pz")?,
            f_bal_gather: m.load_function("ps_listless_gather_balsara_f32")?,
            f_dr_d0_np_bal: m.load_function("ps_listless_density_rate_slim_f32_delta0_np_balsara")?,
            f_dr_d0_pz_bal: m.load_function("ps_listless_density_rate_slim_f32_delta0_pz_balsara")?,
            f_dr_d1_np_bal: m.load_function("ps_listless_density_rate_slim_f32_delta1_np_balsara")?,
            f_dr_d1_pz_bal: m.load_function("ps_listless_density_rate_slim_f32_delta1_pz_balsara")?,
            f_rates_m_v0_t0_np_bal: m.load_function("ps_listless_rates_nodrho_slim_f32_m_v0_t0_np_balsara")?,
            f_rates_m_v0_t0_pz_bal: m.load_function("ps_listless_rates_nodrho_slim_f32_m_v0_t0_pz_balsara")?,
            f_rates_m_v1_t0_np_bal: m.load_function("ps_listless_rates_nodrho_slim_f32_m_v1_t0_np_balsara")?,
            f_rates_m_v1_t0_pz_bal: m.load_function("ps_listless_rates_nodrho_slim_f32_m_v1_t0_pz_balsara")?,
            f_rates_gen_np_bal: m.load_function("ps_listless_rates_nodrho_slim_f32_gen_np_balsara")?,
            f_rates_gen_pz_bal: m.load_function("ps_listless_rates_nodrho_slim_f32_gen_pz_balsara")?,
            f_rates_m_v0_t0_np_smag: m.load_function("ps_listless_rates_nodrho_slim_f32_m_v0_t0_np_smag")?,
            f_rates_m_v0_t0_pz_smag: m.load_function("ps_listless_rates_nodrho_slim_f32_m_v0_t0_pz_smag")?,
            f_rates_m_v1_t0_np_smag: m.load_function("ps_listless_rates_nodrho_slim_f32_m_v1_t0_np_smag")?,
            f_rates_m_v1_t0_pz_smag: m.load_function("ps_listless_rates_nodrho_slim_f32_m_v1_t0_pz_smag")?,
            f_rates_gen_np_smag: m.load_function("ps_listless_rates_nodrho_slim_f32_gen_np_smag")?,
            f_rates_gen_pz_smag: m.load_function("ps_listless_rates_nodrho_slim_f32_gen_pz_smag")?,
        })
    }
}

/// Cell-sorted dyadic-cell float4 working buffers and kernels (M1-115 Tier-1 Step 2).
/// Allocated only when `WcsphParams::listless_float4` is true (`0` bytes and `0` module loads when false).
pub(super) struct ListlessState {
    pub(super) pos_drho_s: CudaSlice<f32>,
    pub(super) vel_vol_s: CudaSlice<f32>,
    pub(super) nonempty_cells: CudaSlice<u32>,
    pub(super) n_nonempty: CudaSlice<u32>,
    /// Opt-in `M1-127` `C1a` Balsara switch buffers (orig-index & sorted-index; `None` when off).
    pub(super) balsara: Option<CudaSlice<f32>>,
    pub(super) balsara_s: Option<CudaSlice<f32>>,
    pub(super) balsara_valid: bool,
    pub(super) f_bounds_pack: CudaFunction,
    pub(super) f_update_rho: CudaFunction,
    pub(super) f_update_vel: CudaFunction,
    pub(super) f_kick_update_vel: CudaFunction,
    pub(super) f_repack_pos: CudaFunction,
    pub(super) f_rates: CudaFunction,
    pub(super) f_ksum: CudaFunction,
    pub(super) f_surface_map: CudaFunction,
    pub(super) f_reset_two_sided: CudaFunction,
    pub(super) slim: ListlessSlimKernels,
}

impl ListlessState {
    pub(super) fn new(gpu: &Gpu, nf: usize, prm: &WcsphParams) -> Result<Self, DynErr> {
        let s = &gpu.stream;
        let m = gpu.ctx.load_module(Ptx::from_src(LISTLESS_PTX))?;
        let use_bal = prm.riemann_shear_limiter == RiemannShearLimiter::Balsara;
        let (balsara, balsara_s) = if use_bal {
            let ones = vec![1.0_f32; nf];
            (Some(s.clone_htod(&ones)?), Some(s.clone_htod(&ones)?))
        } else {
            (None, None)
        };
        Ok(Self {
            pos_drho_s: s.alloc_zeros(4 * nf)?,
            vel_vol_s: s.alloc_zeros(4 * nf)?,
            nonempty_cells: s.alloc_zeros(nf)?,
            n_nonempty: s.alloc_zeros(1)?,
            balsara,
            balsara_s,
            balsara_valid: false,
            f_bounds_pack: m.load_function("ps_listless_bounds_and_pack")?,
            f_update_rho: m.load_function("ps_listless_update_rho")?,
            f_update_vel: m.load_function("ps_listless_update_vel")?,
            f_kick_update_vel: m.load_function("ps_listless_kick_and_update_vel")?,
            f_repack_pos: m.load_function("ps_listless_repack_pos")?,
            f_rates: m.load_function("ps_listless_rates_f32")?,
            f_ksum: m.load_function("ps_listless_ksum_f32")?,
            f_surface_map: m.load_function("ps_listless_surface_flags_map_f32")?,
            f_reset_two_sided: m.load_function("ps_listless_density_reset_two_sided")?,
            slim: ListlessSlimKernels::new(gpu)?,
        })
    }
}

pub(super) const PS_MAX_WALL_BODIES: usize = 8;
pub(super) const PS_GUARD_HIT_CAP: u32 = 4096;

/// By-value constant-memory body descriptor matching `WallMapBodyF32` in `kernels/wall_map_fast.cu`.
#[repr(C)]
#[derive(Clone, Copy, Default)]
pub(super) struct WallMapBodyF32 {
    pub(super) map: u64,
    pub(super) reach_bits: u64,
    pub(super) central: u64,
    pub(super) nx: u32, pub(super) ny: u32, pub(super) nz: u32,
    pub(super) bnx: u32, pub(super) bny: u32, pub(super) bnz: u32,
    pub(super) bshift: u32, pub(super) group: u32,
    pub(super) rel_ox: f32, pub(super) rel_oy: f32, pub(super) rel_oz: f32,
    pub(super) mox: f32, pub(super) moy: f32, pub(super) moz: f32,
    pub(super) inv_step: f32, pub(super) dp: f32, pub(super) inv_dp: f32, pub(super) dp_over_step: f32,
    pub(super) r00: f32, pub(super) r01: f32, pub(super) r02: f32,
    pub(super) r10: f32, pub(super) r11: f32, pub(super) r12: f32,
    pub(super) r20: f32, pub(super) r21: f32, pub(super) r22: f32,
    pub(super) wx: f32, pub(super) wy: f32, pub(super) wz: f32,
    pub(super) alx: f32, pub(super) aly: f32, pub(super) alz: f32,
    pub(super) pad0: f32,
}

#[repr(C)]
#[derive(Clone, Copy, Default)]
pub(super) struct WallMapPackF32 {
    pub(super) count: u32,
    pub(super) pad0: u32,
    pub(super) bodies: [WallMapBodyF32; PS_MAX_WALL_BODIES],
}

/// Companion FP64 pushback descriptor matching `WallMapGuardBody` in `kernels/wall_map_fast.cu`.
#[repr(C)]
#[derive(Clone, Copy, Default)]
pub(super) struct WallMapGuardBody {
    pub(super) map: u64,
    pub(super) ox: f64, pub(super) oy: f64, pub(super) oz: f64,
    pub(super) mx: f64, pub(super) my: f64, pub(super) mz: f64,
    pub(super) step: f64, pub(super) dp: f64,
    pub(super) r00: f64, pub(super) r01: f64, pub(super) r02: f64,
    pub(super) r10: f64, pub(super) r11: f64, pub(super) r12: f64,
    pub(super) r20: f64, pub(super) r21: f64, pub(super) r22: f64,
    pub(super) wx: f64, pub(super) wy: f64, pub(super) wz: f64,
    pub(super) nx: u32, pub(super) ny: u32, pub(super) nz: u32, pub(super) group: u32,
}

#[repr(C)]
#[derive(Clone, Copy, Default)]
pub(super) struct WallMapGuardPack {
    pub(super) count: u32,
    pub(super) pad0: u32,
    pub(super) bodies: [WallMapGuardBody; PS_MAX_WALL_BODIES],
}

/// Sparse (`-DPS_MAP_SPARSE`) by-value constant-memory body descriptor matching `WallMapBodyF32` in `kernels/wall_map_fast.cu`.
#[repr(C)]
#[derive(Clone, Copy, Default)]
pub(super) struct WallMapBodySparseF32 {
    pub(super) map: u64,
    pub(super) reach_bits: u64,
    pub(super) central: u64,
    pub(super) block_table: u64,
    pub(super) nx: u32, pub(super) ny: u32, pub(super) nz: u32,
    pub(super) tnx: u32, pub(super) tny: u32,
    pub(super) bnx: u32, pub(super) bny: u32, pub(super) bnz: u32,
    pub(super) bshift: u32, pub(super) group: u32,
    pub(super) rel_ox: f32, pub(super) rel_oy: f32, pub(super) rel_oz: f32,
    pub(super) mox: f32, pub(super) moy: f32, pub(super) moz: f32,
    pub(super) inv_step: f32, pub(super) dp: f32, pub(super) inv_dp: f32, pub(super) dp_over_step: f32,
    pub(super) r00: f32, pub(super) r01: f32, pub(super) r02: f32,
    pub(super) r10: f32, pub(super) r11: f32, pub(super) r12: f32,
    pub(super) r20: f32, pub(super) r21: f32, pub(super) r22: f32,
    pub(super) wx: f32, pub(super) wy: f32, pub(super) wz: f32,
    pub(super) alx: f32, pub(super) aly: f32, pub(super) alz: f32,
    pub(super) pad0: f32,
}

#[repr(C)]
#[derive(Clone, Copy, Default)]
pub(super) struct WallMapPackSparseF32 {
    pub(super) count: u32,
    pub(super) pad0: u32,
    pub(super) bodies: [WallMapBodySparseF32; PS_MAX_WALL_BODIES],
}

/// Sparse (`-DPS_MAP_SPARSE`) companion FP64 pushback descriptor matching `WallMapGuardBody` / `WallMapGuardBodyRef`.
#[repr(C)]
#[derive(Clone, Copy, Default)]
pub(super) struct WallMapGuardBodySparse {
    pub(super) map: u64,
    pub(super) block_table: u64,
    pub(super) ox: f64, pub(super) oy: f64, pub(super) oz: f64,
    pub(super) mx: f64, pub(super) my: f64, pub(super) mz: f64,
    pub(super) step: f64, pub(super) dp: f64,
    pub(super) r00: f64, pub(super) r01: f64, pub(super) r02: f64,
    pub(super) r10: f64, pub(super) r11: f64, pub(super) r12: f64,
    pub(super) r20: f64, pub(super) r21: f64, pub(super) r22: f64,
    pub(super) wx: f64, pub(super) wy: f64, pub(super) wz: f64,
    pub(super) nx: u32, pub(super) ny: u32, pub(super) nz: u32, pub(super) group: u32,
    pub(super) tnx: u32, pub(super) tny: u32,
}

#[repr(C)]
#[derive(Clone, Copy, Default)]
pub(super) struct WallMapGuardPackSparse {
    pub(super) count: u32,
    pub(super) pad0: u32,
    pub(super) bodies: [WallMapGuardBodySparse; PS_MAX_WALL_BODIES],
}

const _: () = assert!(std::mem::size_of::<WallMapBodyF32>() == 160);
const _: () = assert!(std::mem::size_of::<WallMapPackF32>() == 1288);
const _: () = assert!(std::mem::size_of::<WallMapGuardBody>() == 184);
const _: () = assert!(std::mem::size_of::<WallMapGuardPack>() == 1480);
const _: () = assert!(std::mem::size_of::<WallMapBodySparseF32>() == 176);
const _: () = assert!(std::mem::size_of::<WallMapPackSparseF32>() == 1416);
const _: () = assert!(std::mem::size_of::<WallMapGuardBodySparse>() == 200);
const _: () = assert!(std::mem::size_of::<WallMapGuardPackSparse>() == 1608);

// SAFETY: `#[repr(C)]` plain-old-data structs matching CUDA C++ layouts byte-for-byte with no hidden padding.
unsafe impl DeviceRepr for WallMapBodyF32 {}
unsafe impl DeviceRepr for WallMapPackF32 {}
unsafe impl DeviceRepr for WallMapGuardBody {}
unsafe impl DeviceRepr for WallMapGuardPack {}
unsafe impl DeviceRepr for WallMapBodySparseF32 {}
unsafe impl DeviceRepr for WallMapPackSparseF32 {}
unsafe impl DeviceRepr for WallMapGuardBodySparse {}
unsafe impl DeviceRepr for WallMapGuardPackSparse {}

/// Multi-body FP32 exact-wall map kernels (`kernels/wall_map_fast.cu`, opt-in `wcsph.wall_map_fast_f32`).
/// Loaded only when `wall_map_fast_f32` is true (`0` extra module loads or memory when false).
pub(super) struct FastWallMaps {
    pub(super) f_rates: [CudaFunction; 8], // index = (write_drho as usize) | ((record_loads as usize) << 1) | ((central as usize) << 2)
    pub(super) f_drho_noclamp: CudaFunction,
    pub(super) f_drho_clamp: CudaFunction,
    pub(super) f_sums_multi: CudaFunction,
    pub(super) f_sums_lat: CudaFunction,
    pub(super) f_project_shift_apply: CudaFunction,
    pub(super) f_guard_multi: CudaFunction,
    pub(super) f_guard_pushback: CudaFunction,
    pub(super) guard_hit_count: Option<CudaSlice<u32>>,
    pub(super) guard_hit_indices: Option<CudaSlice<u32>>,
}

impl FastWallMaps {
    pub(super) fn new(gpu: &Gpu, prm: &WcsphParams) -> Result<Self, DynErr> {
        let s = &gpu.stream;
        let ptx = if prm.wall_map_sparse {
            crate::wall_map::sparse::WALL_MAP_FAST_SPARSE_HALF_PTX
        } else {
            WALL_MAP_FAST_HALF_PTX
        };
        let m = gpu.ctx.load_module(Ptx::from_src(ptx))?;
        let f_rates = [
            m.load_function("ps_wall_map_rates_multi_f32_000")?,
            m.load_function("ps_wall_map_rates_multi_f32_100")?,
            m.load_function("ps_wall_map_rates_multi_f32_010")?,
            m.load_function("ps_wall_map_rates_multi_f32_110")?,
            m.load_function("ps_wall_map_rates_multi_f32_001")?,
            m.load_function("ps_wall_map_rates_multi_f32_101")?,
            m.load_function("ps_wall_map_rates_multi_f32_011")?,
            m.load_function("ps_wall_map_rates_multi_f32_111")?,
        ];
        Ok(Self {
            f_rates,
            f_drho_noclamp: m.load_function("ps_wall_map_drho_multi_f32_noclamp")?,
            f_drho_clamp: m.load_function("ps_wall_map_drho_multi_f32_clamp")?,
            f_sums_multi: m.load_function("ps_wall_map_sums_multi_f32")?,
            f_sums_lat: m.load_function("ps_wall_map_sums_lat_f32")?,
            f_project_shift_apply: m.load_function("ps_wall_map_project_shift_and_apply_multi_f32")?,
            f_guard_multi: m.load_function("ps_wall_map_guard_multi_f32")?,
            f_guard_pushback: m.load_function("ps_wall_map_guard_pushback_f64")?,
            guard_hit_count: if prm.wall_map_guard { Some(s.alloc_zeros(1)?) } else { None },
            guard_hit_indices: if prm.wall_map_guard { Some(s.alloc_zeros(PS_GUARD_HIT_CAP as usize)?) } else { None },
        })
    }
}

/// The exact-wall maps on the device (M1-080); present with [`WcsphParams::exact_wall_map`].
pub(super) struct DeviceMaps {
    /// The maps without their values, which lie in `data`.
    pub(super) maps: Vec<WallMap>,
    pub(super) data: Vec<MapData>,
    /// Per map the `u32` brick table when `wcsph.wall_map_sparse` is enabled; empty for dense maps.
    pub(super) block_tables: Vec<CudaSlice<u32>>,
    /// Per map what its blocks hold; empty without [`WcsphParams::wall_map_reach_test`].
    pub(super) reach: Vec<DeviceReach>,
    /// S and G of all bodies at the liquid, 4 rows (one entry if no option reads them).
    pub(super) sums: CudaSlice<f64>,
    /// Per map the table of K (M1-118); empty without the central viscosity form.
    pub(super) central: Vec<CudaSlice<f32>>,
    /// G (3) and R T R^T (6) of all bodies at the liquid, 9 rows (one entry unless density_reset_two_sided).
    pub(super) surface_sums: CudaSlice<f64>,
    /// FP64 reference pinch-relief scratch (8 rows of n_fluid: G_vec, G_sum, Q_w, M_sum); allocated only when wall_map_pinch_relief && !wall_map_fast_f32.
    pub(super) pinch_scratch: Option<CudaSlice<f64>>,
    pub(super) f_pinch_accum: Option<CudaFunction>,
    pub(super) f_pinch_drho_finalize: Option<CudaFunction>,
    pub(super) f_guard_wedge: Option<CudaFunction>,
    pub(super) f_rates: CudaFunction,
    pub(super) f_sums: CudaFunction,
    pub(super) f_surface_sums: CudaFunction,
    pub(super) f_kernel_sum: CudaFunction,
    pub(super) f_project_shift: CudaFunction,
    pub(super) guard: Option<MapGuard>,
    pub(super) fast: Option<FastWallMaps>,
}

/// One [`ReachMap`] on the device.
pub(super) struct DeviceReach { pub(super) bits: CudaSlice<u8>, pub(super) dims: [u32; 3], pub(super) shift: u32 }

impl DeviceReach {
    /// The last arguments of the kernels with `_reach` in their name.
    pub(super) fn add<'a>(&'a self, b: &mut LaunchArgs<'a>) { b.arg(&self.bits).arg(&self.dims[0]).arg(&self.dims[1]).arg(&self.dims[2]).arg(&self.shift); }
}

/// Device state of the guard at the maps (M1-087); present with [`WcsphParams::wall_map_guard`].
pub(super) struct MapGuard {
    pub(super) f: CudaFunction,
    /// 9 per wall group since the start (kernels/wall_map.cu), 6 per group for the last step, uses per particle.
    pub(super) totals: CudaSlice<f64>,
    pub(super) now: CudaSlice<f64>,
    pub(super) touched: CudaSlice<u32>,
}

impl DeviceMaps {
    pub(super) fn new(gpu: &Gpu, mut maps: Vec<WallMap>, nf: usize, groups: usize, prm: &WcsphParams) -> Result<Self, DynErr> {
        let use_fast_f32 = prm.use_fast_f32_wall_map();
        let use_half = use_fast_f32;
        // First of all, so that whatever is made from the maps below is made from the values the device reads.
        if use_half { for m in &mut maps { m.round_to_half()?; } }
        let s = &gpu.stream;
        let ptx = match (prm.wall_map_sparse, use_half) {
            (false, false) => WALL_MAP_PTX,
            (false, true) => crate::wall_map::half::WALL_MAP_HALF_PTX,
            (true, false) => crate::wall_map::sparse::WALL_MAP_SPARSE_PTX,
            (true, true) => crate::wall_map::sparse::WALL_MAP_SPARSE_HALF_PTX,
        };
        let module = gpu.ctx.load_module(Ptx::from_src(ptx))?;
        // The test needs the values of the maps, which are dropped from the host below.
        let reach = maps
            .iter()
            .map(|m| {
                let r = ReachMap::build(m);
                Ok(DeviceReach { bits: s.clone_htod(&r.bits)?, dims: r.dims, shift: r.shift })
            })
            .collect::<Result<Vec<_>, DynErr>>()?;
        let kernel = |name: &str| module.load_function(&format!("{name}_reach"));
        let mut data = Vec::with_capacity(maps.len());
        let mut block_tables = Vec::with_capacity(if prm.wall_map_sparse { maps.len() } else { 0 });
        let mut central = Vec::new();
        for m in &mut maps {
            data.push(MapData::upload(s, m, use_half)?);
            if let Some(mut sp) = m.sparse.take() {
                block_tables.push(s.clone_htod(&sp.block_table)?);
                if !sp.central.is_empty() {
                    central.push(s.clone_htod(&std::mem::take(&mut sp.central))?);
                }
            } else {
                m.data = Vec::new();
                let c = std::mem::take(&mut m.central);
                if !c.is_empty() {
                    central.push(s.clone_htod(&c)?);
                }
            }
        }
        let sums = prm.particle_shifting > 0.0 || prm.density_reset_interval_steps > 0 || prm.wall_map_pinch_relief || prm.wall_map_ksum_splash_gate;
        let sums_rows = if prm.wall_map_pinch_relief { 5 } else { 4 };
        let ref_pinch = prm.wall_map_pinch_relief && !use_fast_f32;
        Ok(Self { maps, data, block_tables, sums: s.alloc_zeros(if sums { sums_rows * nf } else { 1 })?,
            surface_sums: s.alloc_zeros(if prm.density_reset_two_sided { 9 * nf } else { 1 })?,
            pinch_scratch: if ref_pinch { Some(s.alloc_zeros(8 * nf)?) } else { None },
            f_pinch_accum: if ref_pinch { Some(module.load_function("ps_wall_map_pinch_accum")?) } else { None },
            f_pinch_drho_finalize: if ref_pinch { Some(module.load_function("ps_wall_map_pinch_drho_finalize")?) } else { None },
            f_guard_wedge: if ref_pinch && prm.wall_map_guard { Some(module.load_function("ps_wall_map_guard_wedge_f64")?) } else { None },
            f_rates: kernel(match (prm.precision, prm.viscosity_form) {
                (Precision::F64, ViscosityForm::Morris) => "ps_wall_map_rates",
                (Precision::F32, ViscosityForm::Morris) => "ps_wall_map_rates_f32",
                (Precision::F64, ViscosityForm::MonaghanCentral) => "ps_wall_map_rates_central",
                (Precision::F32, ViscosityForm::MonaghanCentral) => "ps_wall_map_rates_central_f32",
            })?,
            f_sums: kernel("ps_wall_map_sums")?,
            f_surface_sums: kernel("ps_wall_map_surface_sums")?,
            f_kernel_sum: module.load_function("ps_wall_map_kernel_sum")?,
            f_project_shift: kernel("ps_wall_map_project_shift")?,
            guard: if prm.wall_map_guard {
                Some(MapGuard { f: kernel("ps_wall_map_guard")?, totals: s.alloc_zeros(9 * groups)?, now: s.alloc_zeros(6 * groups)?, touched: s.alloc_zeros(nf)? })
            } else { None },
            fast: if use_fast_f32 { Some(FastWallMaps::new(gpu, prm)?) } else { None },
            reach, central })
    }
}

/// Wall loads of one step: the totals of [`Solver::wall_loads`] and each moving body's own load.
#[derive(Debug, Clone, PartialEq)]
pub struct BodyLoads {
    pub stationary: WallLoad,
    /// All moving bodies together, summed as before M1-018.
    pub moving_total: WallLoad,
    /// `bodies[k]`: load on `Solver::bodies[k]` (wall group k + 1).
    pub bodies: Vec<WallLoad>,
}

/// Sums of the per-fluid load rows (12 x n: force and moment of the stationary, then of the moving walls).
#[allow(dead_code)]
pub(super) fn load_totals(v: &[f64], n: usize) -> [WallLoad; 2] {
    let sum = |q: usize| -> f64 { v[q * n..(q + 1) * n].iter().sum() };
    let g = |b: usize| WallLoad { force_n: std::array::from_fn(|k| sum(6 * b + k)), moment_origin_nm: std::array::from_fn(|k| sum(6 * b + 3 + k)) };
    [g(0), g(1)]
}

pub(super) fn add_load(l: &mut WallLoad, f: &WallLoad) {
    for k in 0..3 { l.force_n[k] += f.force_n[k]; l.moment_origin_nm[k] += f.moment_origin_nm[k]; }
}

/// Per-body sums (M1-018) in fluid-id order: a particle owned by one body gives it its moving-wall row of `v`, a
/// shared one its `(id, group)` records. The records arrive in arbitrary device order and are sorted first, so the
/// result does not depend on it.
#[allow(dead_code)]
pub(super) fn split_by_body(v: &[f64], n: usize, owner: &[u32], key: &[u32], load: &[f64], n_bodies: usize) -> Vec<WallLoad> {
    let mut sums = vec![[0.0f64; 6]; n_bodies];
    let mut order: Vec<usize> = (0..key.len() / 2).collect();
    order.sort_unstable_by_key(|&r| (key[2 * r], key[2 * r + 1]));
    let mut rec = order.into_iter().peekable();
    for (i, &o) in owner.iter().enumerate().take(n) {
        if o == SHARED {
            while let Some(r) = rec.next_if(|&r| key[2 * r] as usize == i) {
                let s = &mut sums[key[2 * r + 1] as usize - 1];
                for q in 0..6 { s[q] += load[6 * r + q]; }
            }
        } else if o > 0 {
            let s = &mut sums[o as usize - 1];
            for q in 0..6 { s[q] += v[(6 + q) * n + i]; }
        }
    }
    sums.into_iter().map(|s| WallLoad { force_n: [s[0], s[1], s[2]], moment_origin_nm: [s[3], s[4], s[5]] }).collect()
}

/// Wall index span [first, last + 1) of each moving group k = 1..=n_bodies (empty span (0, 0) for a body without
/// walls). Errors on a group above `n_bodies` (M1-013; the M1-002 rule "group 1 needs a body" generalised).
pub fn body_spans(groups: &[u32], n_bodies: usize) -> Result<Vec<(u32, u32)>, String> {
    let mut spans = vec![(u32::MAX, 0u32); n_bodies];
    for (k, &g) in groups.iter().enumerate() {
        if g == 0 { continue; }
        let b = g as usize - 1;
        if b >= n_bodies { return Err(format!("wall group {g} particles need a body (have {n_bodies})")); }
        let s = &mut spans[b];
        s.0 = s.0.min(k as u32);
        s.1 = s.1.max(k as u32 + 1);
    }
    Ok(spans.into_iter().map(|s| if s.0 == u32::MAX { (0, 0) } else { s }).collect())
}

pub(super) fn cfg(n: u32) -> LaunchConfig {
    LaunchConfig { grid_dim: (n.div_ceil(BLOCK_SIZE).max(1), 1, 1), block_dim: (BLOCK_SIZE, 1, 1), shared_mem_bytes: 0 }
}

/// What one launch of the rates kernel writes.
#[derive(Clone, Copy, PartialEq)]
pub(super) enum RatesPass {
    /// Accelerations, density rate and, on load steps, the wall loads.
    All,
    /// The same plus the per-body load split (M1-018).
    ByBody,
    /// The density rate only, from the velocities as they are now (M1-060).
    DensityRate,
}

pub(super) type DynErr = Box<dyn std::error::Error>;
