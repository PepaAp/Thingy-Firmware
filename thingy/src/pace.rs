//! Frame pacing without changing SDL's KMSDRM/VSync renderer.
//! Idle fullscreen still presents a periodic frame: stopping entirely caused
//! a black screen on the target Pi in earlier tests.
use std::time::{Duration, Instant};

pub const DEFAULT_IDLE_FPS: u32 = 5;
pub const STARTUP_BURST: Duration = Duration::from_secs(2);
pub const ACTIVE_TAIL: Duration = Duration::from_millis(350);
pub const INPUT_POLL: Duration = Duration::from_millis(5);
pub const IDLE_WARMUP: Duration = Duration::from_secs(3);

pub struct Pace {
    interval: Duration,
    last_draw: Option<Instant>,
    active_until: Instant,
}
impl Pace {
    pub fn new(now: Instant, idle_fps: u32) -> Self {
        Self {
            interval: Duration::from_secs_f64(1.0 / f64::from(idle_fps)),
            last_draw: None,
            active_until: now,
        }
    }

    pub fn wake(&mut self, now: Instant) {
        self.active_until = self.active_until.max(now + ACTIVE_TAIL);
    }

    pub fn recorded_frame(&mut self, start: Instant, end: Instant) {
        if self.last_draw.is_none() {
            self.active_until = self.active_until.max(end + STARTUP_BURST);
        }
        // Schedule the next idle frame from the previous draw's start, not
        // its end, so the VSync wait doesn't accumulate in the idle period.
        self.last_draw = Some(start);
    }

    pub fn should_draw(&self, now: Instant, changed: bool, fullscreen: bool, continuous: bool) -> bool {
        if changed || continuous || self.last_draw.is_none() {
            return true;
        }
        if !fullscreen {
            return false;
        }
        if now < self.active_until {
            return true;
        }
        self.last_draw.is_some_and(|last| now.saturating_duration_since(last) >= self.interval)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn startup_then_periodic_idle() {
        let t = Instant::now();
        let mut p = Pace::new(t, 5);
        assert!(p.should_draw(t, false, true, false));
        p.recorded_frame(t, t + Duration::from_millis(16));
        assert!(p.should_draw(t + Duration::from_secs(1), false, true, false));
        let idle = t + Duration::from_secs(3);
        p.recorded_frame(idle, idle + Duration::from_millis(16));
        assert!(!p.should_draw(idle + Duration::from_millis(199), false, true, false));
        assert!(p.should_draw(idle + Duration::from_millis(200), false, true, false));
    }
    #[test]
    fn input_wakes_without_waiting_for_heartbeat() {
        let t = Instant::now();
        let mut p = Pace::new(t, 5);
        p.recorded_frame(t, t);
        let idle = t + Duration::from_secs(3);
        p.recorded_frame(idle, idle);
        let wake = idle + Duration::from_millis(5);
        assert!(!p.should_draw(wake, false, true, false));
        p.wake(wake);
        assert!(p.should_draw(wake, true, true, false));
        p.recorded_frame(wake, wake);
        assert!(p.should_draw(wake + Duration::from_millis(16), false, true, false));
        assert!(p.should_draw(wake + ACTIVE_TAIL - Duration::from_millis(1), false, true, false));
        let end = wake + ACTIVE_TAIL - Duration::from_millis(5);
        p.recorded_frame(end, end);
        assert!(!p.should_draw(wake + ACTIVE_TAIL, false, true, false));
    }
    #[test]
    fn changes_and_fallback_always_draw() {
        let t = Instant::now();
        let mut p = Pace::new(t, 5);
        p.recorded_frame(t, t);
        let idle = t + Duration::from_secs(3);
        p.recorded_frame(idle, idle);
        assert!(p.should_draw(idle, true, true, false));
        assert!(p.should_draw(idle, false, true, true));
        assert!(!p.should_draw(idle, false, false, false));
        assert!(p.should_draw(idle, true, false, false));
    }
}
