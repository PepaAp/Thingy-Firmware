//! Linux process-wide CPU accounting; no extra runtime crate.
use std::{fs, process::Command};

pub fn ticks_per_second() -> Option<f64> {
    let output = Command::new("getconf").arg("CLK_TCK").output().ok()?;
    if !output.status.success() { return None; }
    let hz: f64 = std::str::from_utf8(&output.stdout).ok()?.trim().parse().ok()?;
    if hz.is_finite() && hz > 0.0 { Some(hz) } else { None }
}

fn parse_cpu_ticks(stat: &str) -> Option<u64> {
    // The parenthesized comm field can contain spaces and closing parentheses.
    // The suffix starts with field 3 (state); fields 14/15 are utime/stime.
    let mut fields = stat.rsplit_once(')')?.1.split_whitespace();
    let user: u64 = fields.nth(11)?.parse().ok()?;
    let system: u64 = fields.next()?.parse().ok()?;
    user.checked_add(system)
}
pub fn cpu_ticks() -> Option<u64> {
    parse_cpu_ticks(&fs::read_to_string("/proc/self/stat").ok()?)
}
pub fn cpu_percent(before: Option<u64>, after: Option<u64>, hz: Option<f64>, elapsed: f64) -> Option<f64> {
    if !elapsed.is_finite() || elapsed <= 0.0 { return None; }
    let hz = hz?;
    if !hz.is_finite() || hz <= 0.0 { return None; }
    Some(100.0 * after?.checked_sub(before?)? as f64 / hz / elapsed)
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn stat_parses_unusual_process_names() {
        assert_eq!(parse_cpu_ticks("123 (a name ) with spaces) S 1 2 3 4 5 6 7 8 9 10 24 6 0 0"), Some(30));
        assert_eq!(parse_cpu_ticks("invalid"), None);
    }
    #[test]
    fn one_core_percentage() {
        assert_eq!(cpu_percent(Some(100), Some(250), Some(100.0), 3.0), Some(50.0));
        assert_eq!(cpu_percent(Some(250), Some(100), Some(100.0), 3.0), None);
        assert_eq!(cpu_percent(Some(0), Some(100), None, 1.0), None);
    }
}
