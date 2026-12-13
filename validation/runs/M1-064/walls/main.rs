//! M1-064 (LLM-built): m1064-walls <case.json> <out.bin>: rest positions of the wall particles, per particle f64 x y z group, little-endian. No device.
use particlesimulation::scene::SceneCase;

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let a: Vec<String> = std::env::args().collect();
    if a.len() != 3 { return Err("usage: m1064-walls <case.json> <out.bin>".into()); }
    let j: serde_json::Value = serde_json::from_str(&std::fs::read_to_string(&a[1])?)?;
    let case: SceneCase = serde_json::from_value(j["scene"].clone())?;
    let st = case.initial_state()?;
    let b: Vec<u8> = st.walls.iter().zip(&st.groups).flat_map(|(w, g)| [w[0], w[1], w[2], *g as f64]).flat_map(f64::to_le_bytes).collect();
    Ok(std::fs::write(&a[2], b)?)
}
