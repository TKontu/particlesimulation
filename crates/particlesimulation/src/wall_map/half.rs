//! The numbers of a wall map as IEEE half floats on the device (M1-115 step 4, opt-in `wcsph.wall_map_half`): 28 instead of 56 bytes per node.
//!
//! The host rounds a finished map to half floats ([`WallMap::round_to_half`]) before anything else is made from it, and sends the 16-bit patterns
//! ([`WallMap::to_halves`]). The device turns each into single precision where it reads it. Every half float is a single-precision number, so device and host
//! work with the same stored values bit for bit, and [`WallMap::read`] and [`WallMap::distance`] of the rounded map stay the host oracles.
//! How much accuracy the rounding costs: validation/runs/M1-115/f16_read_accuracy/NOTES.md. Production caller: `DeviceMaps::new` in wcsph.rs.
use super::WallMap;

/// kernels/wall_map.cu compiled for half floats: the same kernels under the same names, only the type of the map differs (build.rs). Kept as a module of its
/// own so that the kernels without the option stay as they are and no kernel asks at each read what it reads.
pub const WALL_MAP_HALF_PTX: &str = include_str!(concat!(env!("OUT_DIR"), "/wall_map_half.ptx"));

/// Nearest half float, ties to the even one; from 65520 on infinity, up to 2^-25 (a tie) zero.
pub fn to_half(x: f32) -> u16 {
    let b = x.to_bits();
    let sign = (b >> 16) as u16 & 0x8000;
    let (e, m) = ((b >> 23 & 0xff) as i32, b & 0x7f_ffff);
    if e == 0xff { return sign | 0x7c00 | if m != 0 { 0x200 } else { 0 }; }
    let e = e - 112; // 127 - 15
    if e > 30 { return sign | 0x7c00; }
    if e < -10 { return sign; }
    let (m, cut, above) = if e > 0 { (m, 13, (e as u32) << 10) } else { (m | 0x80_0000, 14 - e, 0) };
    let (kept, rest, tie) = (above + (m >> cut), m & ((1 << cut) - 1), 1 << (cut - 1));
    sign | (kept + (rest > tie || rest == tie && kept & 1 == 1) as u32) as u16 // a carry moves on into the exponent
}

/// The same number in single precision, exactly.
pub fn from_half(h: u16) -> f32 {
    let (sign, e, m) = ((h as u32 & 0x8000) << 16, h as u32 >> 10 & 0x1f, h as u32 & 0x3ff);
    match e {
        0 => f32::from_bits(sign | (m as f32 / (1 << 24) as f32).to_bits()),
        31 => f32::from_bits(sign | 0x7f80_0000 | m << 13),
        _ => f32::from_bits(sign | (e + 112) << 23 | m << 13),
    }
}

impl WallMap {
    /// Round every stored number to the nearest half float, in place. Refused if one is beyond the largest half float or is no number; the map is then not to be used.
    pub fn round_to_half(&mut self) -> Result<(), String> {
        let group = self.group;
        let values: &mut [f32] = match &mut self.sparse {
            Some(sp) => &mut sp.data,
            None => &mut self.data,
        };
        for v in values {
            let r = from_half(to_half(*v));
            if !r.is_finite() { return Err(format!("wcsph.wall_map_half: the wall map of group {group} holds {v}, beyond the largest half float (65504); run without the option")); }
            *v = r;
        }
        Ok(())
    }

    /// The 16-bit patterns of a map that [`WallMap::round_to_half`] has rounded.
    pub fn to_halves(&self) -> Vec<u16> {
        let values: &[f32] = match &self.sparse {
            Some(sp) => &sp.data,
            None => &self.data,
        };
        values.iter().map(|v| to_half(*v)).collect()
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::wall_map::{build_maps, WallShape};
    use crate::wcsph::{validate_run_controls, WcsphParams};

    const DP: f64 = 0.002;

    fn corner() -> WallMap { build_maps(&[(3, WallShape::Outside { lo: [0.0; 3], hi: [0.01, 0.012, f64::INFINITY] })], DP, 1.5 * DP).unwrap().remove(0) }

    /// What the device gets is what the host oracle reads, and rounding twice is rounding once.
    #[test]
    fn the_halves_sent_are_the_rounded_map() {
        let plain = corner();
        let mut m = plain.clone();
        m.round_to_half().unwrap();
        let sent = m.to_halves();
        assert_eq!(sent.len(), plain.data.len());
        assert!(sent.iter().zip(&m.data).all(|(h, v)| from_half(*h).to_bits() == v.to_bits()));
        assert!(m.data.iter().zip(&plain.data).all(|(a, b)| a.to_bits() == from_half(to_half(*b)).to_bits()) && m.data != plain.data);
        let once = m.data.clone();
        m.round_to_half().unwrap();
        assert_eq!(m.data, once);
    }

    #[test]
    fn a_value_beyond_the_half_floats_is_refused() {
        for (v, ok) in [(65504.0f32, true), (65519.0, true), (65520.0, false), (-1e6, false), (f32::INFINITY, false), (f32::NAN, false)] {
            let mut m = corner();
            m.data[20] = v;
            let r = m.round_to_half();
            assert_eq!(r.is_ok(), ok, "{v}");
            if let Err(e) = r { assert!(e.contains("wall_map_half") && e.contains("group 3") && e.contains("65504"), "{e}"); }
        }
    }

    #[test]
    fn the_option_is_off_by_default_and_needs_the_map() {
        let d = WcsphParams::default();
        assert!(!d.wall_map_half && !serde_json::to_string(&d).unwrap().contains("wall_map_half"), "earlier records keep their text");
        let e = validate_run_controls(&WcsphParams { wall_map_half: true, ..d.clone() }).unwrap_err();
        assert!(e.contains("wall_map_half needs exact_wall_map"), "{e}");
        let on = WcsphParams { wall_map_half: true, exact_wall_map: true, ..d };
        validate_run_controls(&on).unwrap();
        let text = serde_json::to_string(&on).unwrap();
        assert!(text.contains("\"wall_map_half\":true"));
        assert_eq!(serde_json::from_str::<WcsphParams>(&text).unwrap(), on);
    }
}
