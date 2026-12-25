//! The reach test of the wall maps (M1-115, opt-in `wcsph.wall_map_reach_test`): which reads of a map cannot change any number. Most liquid is far from most
//! walls, and a kernel that reads eight nodes there finds nothing. The test is built from the finished map, so it needs no formula per shape and
//! serves every shape, also one that turns: the place is looked up in the body's own frame, as the map is.
//!
//! One byte per block of 2^[`BLOCK_SHIFT`] cells along each axis says what the nodes of these cells hold. The first and the last cell of an axis are blocks of
//! their own ([`block`]): a place beyond the grid is read there, and most liquid is beyond the grids of the bodies in it. A read takes the eight nodes of one cell with weights
//! from 0 to 1, so nothing outside the block can reach the result, and a block without a bit is proof for every place in it:
//!
//! | bit | not set means | kernels (kernels/wall_map.cu) that then end without writing |
//! | --- | --- | --- |
//! | [`FIELDS`] | L <= 0, S = 0 and G = 0 at all nodes | rates: they return on `!(w.l > 0)`. Surface sums: the same. Sums: S, G and S_lat (only computed with L > 0) are +0 or -0, and adding them to a sum that the host cleared to +0 changes no bit. Rates of the central viscosity form (M1-118): they return on the same `!(w.l > 0)` before they read K, whose trace is L |
//! | [`BEHIND`] | no node has d < 0 | guard: the first of its steps ends on `!(d < 0)`, the way is 0 and it returns |
//! | [`SLOPE`] | d is the same number at all nodes | shift projection: the slope is rounding alone, below its limit of 1e-12 ([`FLAT_UP_TO`]), and it returns |
//!
//! Host copy of `nothing_to_read`: [`ReachMap::acts`]. Production caller: `DeviceMaps::new` in wcsph.rs.
use super::{WallMap, FIELDS as PER_NODE};

pub const FIELDS: u8 = 1;
pub const SLOPE: u8 = 2;
pub const BEHIND: u8 = 4;
/// Blocks of 4 x 4 x 4 cells (two spacings wide): counted on the 3.0 s state of `base_2mm` in validation/runs/M1-115/reach_test/RULES.md.
pub const BLOCK_SHIFT: u32 = 2;
/// Largest distance [spacings] for which equal nodes give a slope below 1e-12. The slope along an axis adds eight terms v w w', |w w'| <= 1, that cancel in
/// pairs. Each term and each sum is off by at most 2^-53 of 2 |v|, so the slope is below 2 * 8 * 2 * 2 * 2^-53 |v| = 7.2e-15 |v| per axis, 1.3e-14 |v| in all.
const FLAT_UP_TO: f32 = 50.0;

/// Block of cell `i` along an axis with `n` nodes: 0 for the first cell, the last for the last one, 2^shift cells each between them.
fn block(i: usize, n: u32, shift: u32) -> usize {
    let last = (n.max(2) - 2) as usize; // an axis with one node is one cell
    if i == 0 { 0 } else if i >= last { blocks(n, shift) as usize - 1 } else { 1 + ((i - 1) >> shift) }
}

/// Blocks along an axis with `n` nodes.
fn blocks(n: u32, shift: u32) -> u32 {
    let cells = n.max(2) - 1;
    if cells <= 2 { cells } else { 2 + ((cells - 3) >> shift) + 1 }
}

/// First and last node of block `b`.
fn nodes(b: u32, n: u32, shift: u32) -> std::ops::RangeInclusive<usize> {
    let last = n.max(2) - 2;
    let (first_cell, last_cell) = if b == 0 { (0, 0) } else if b + 1 == blocks(n, shift) { (last, last) } else { (1 + ((b - 1) << shift), (b << shift).min(last - 1)) };
    first_cell as usize..=(last_cell + 1).min(n - 1) as usize
}

/// What the blocks of one map hold.
#[derive(Debug, Clone, PartialEq)]
pub struct ReachMap {
    pub shift: u32,
    /// Blocks per axis, x fastest.
    pub dims: [u32; 3],
    pub bits: Vec<u8>,
}

impl ReachMap {
    pub fn build(map: &WallMap) -> Self { Self::with_blocks(map, BLOCK_SHIFT) }

    fn with_blocks(map: &WallMap, shift: u32) -> Self {
        let dims = map.dims.map(|n| blocks(n, shift));
        let nodes = |k: usize, b: u32| nodes(b, map.dims[k], shift);
        let mut bits = Vec::with_capacity(dims.iter().map(|d| *d as usize).product());
        if let Some(sp) = &map.sparse {
            use super::sparse::{BRICK_NODES, BRICK_SHIFT, SENTINEL_INSIDE, SENTINEL_OUTSIDE};
            let (tnx, tny) = (sp.brick_dims[0] as usize, sp.brick_dims[1] as usize);
            let eval_sentinel = |bid: u32| -> u8 {
                let v = &sp.data[bid as usize * BRICK_NODES * PER_NODE..][..7];
                let mut b = if v[6].abs() <= FLAT_UP_TO { 0 } else { SLOPE };
                if !(v[4] <= 0.0 && v[..4].iter().all(|q| *q == 0.0)) { b |= FIELDS; }
                if v[6] < 0.0 || v[6].is_nan() { b |= BEHIND; }
                b
            };
            let bits_out = eval_sentinel(SENTINEL_OUTSIDE);
            let bits_in = eval_sentinel(SENTINEL_INSIDE);
            for bz in 0..dims[2] {
                let rz = nodes(2, bz);
                let (sbz0, sbz1) = (*rz.start() >> BRICK_SHIFT, *rz.end() >> BRICK_SHIFT);
                for by in 0..dims[1] {
                    let ry = nodes(1, by);
                    let (sby0, sby1) = (*ry.start() >> BRICK_SHIFT, *ry.end() >> BRICK_SHIFT);
                    for bx in 0..dims[0] {
                        let rx = nodes(0, bx);
                        let (sbx0, sbx1) = (*rx.start() >> BRICK_SHIFT, *rx.end() >> BRICK_SHIFT);
                        let mut all_out = true;
                        let mut all_in = true;
                        'check: for sbz in sbz0..=sbz1 {
                            for sby in sby0..=sby1 {
                                for sbx in sbx0..=sbx1 {
                                    let bid = sp.block_table[sbx + tnx * (sby + tny * sbz)];
                                    if bid != SENTINEL_OUTSIDE { all_out = false; }
                                    if bid != SENTINEL_INSIDE { all_in = false; }
                                    if !all_out && !all_in { break 'check; }
                                }
                            }
                        }
                        if all_out { bits.push(bits_out); continue; }
                        if all_in { bits.push(bits_in); continue; }
                        let first = sp.node_slice(*rx.start(), *ry.start(), *rz.start())[6];
                        let mut b = if first.abs() <= FLAT_UP_TO { 0 } else { SLOPE };
                        for k in rz.clone() {
                            for j in ry.clone() {
                                for i in rx.clone() {
                                    let v = &sp.node_slice(i, j, k)[..7];
                                    if !(v[4] <= 0.0 && v[..4].iter().all(|q| *q == 0.0)) { b |= FIELDS; }
                                    if v[6] != first { b |= SLOPE; }
                                    if v[6] < 0.0 || v[6].is_nan() { b |= BEHIND; }
                                }
                            }
                        }
                        bits.push(b);
                    }
                }
            }
            return ReachMap { shift, dims, bits };
        }
        let (nx, ny) = (map.dims[0] as usize, map.dims[1] as usize);
        for bz in 0..dims[2] { for by in 0..dims[1] { for bx in 0..dims[0] {
            let at = |i: usize, j: usize, k: usize| PER_NODE * (i + nx * (j + ny * k));
            let first = map.data[at(*nodes(0, bx).start(), *nodes(1, by).start(), *nodes(2, bz).start()) + 6];
            let mut b = if first.abs() <= FLAT_UP_TO { 0 } else { SLOPE };
            for k in nodes(2, bz) { for j in nodes(1, by) { for i in nodes(0, bx) {
                let v = &map.data[at(i, j, k)..][..7];
                // Written so that a value that is not a number sets the bit.
                if !(v[4] <= 0.0 && v[..4].iter().all(|q| *q == 0.0)) { b |= FIELDS; }
                if v[6] != first { b |= SLOPE; }
                if v[6] < 0.0 || v[6].is_nan() { b |= BEHIND; }
            } } }
            bits.push(b);
        } } }
        ReachMap { shift, dims, bits }
    }

    /// Whether a kernel that asks for `bit` has anything to do at `p` in the rest frame of the body.
    pub fn acts(&self, map: &WallMap, p: [f64; 3], bit: u8) -> bool {
        let i = map.cell(p).0;
        let c: [usize; 3] = std::array::from_fn(|k| block(i[k], map.dims[k], self.shift));
        self.bits[c[0] + self.dims[0] as usize * (c[1] + self.dims[1] as usize * c[2])] & bit != 0
    }
}

#[cfg(test)]
mod tests;
