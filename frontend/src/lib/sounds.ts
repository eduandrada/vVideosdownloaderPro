/**
 * Subtle, zero-dependency Web Audio API tactile sound feedback for vVideosdownloaderPro.
 * Never throws if AudioContext is blocked or unsupported; respects user mute preference.
 */

const STORAGE_KEY = "vvideo_sounds_enabled";
let _ctx: AudioContext | null = null;

export function areSoundsEnabled(): boolean {
  if (typeof window === "undefined") return true;
  const val = localStorage.getItem(STORAGE_KEY);
  return val !== "0";
}

export function setSoundsEnabled(enabled: boolean): void {
  if (typeof window === "undefined") return;
  localStorage.setItem(STORAGE_KEY, enabled ? "1" : "0");
}

function getCtx(): AudioContext | null {
  if (typeof window === "undefined" || !areSoundsEnabled()) return null;
  try {
    const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!AudioCtx) return null;
    if (!_ctx) _ctx = new AudioCtx();
    if (_ctx.state === "suspended") {
      void _ctx.resume();
    }
    return _ctx;
  } catch {
    return null;
  }
}

function playTone(freq: number, durationSec: number, startOffset = 0, gainPeak = 0.045, type: OscillatorType = "sine") {
  const ctx = getCtx();
  if (!ctx) return;
  try {
    const now = ctx.currentTime + startOffset;
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = type;
    osc.frequency.setValueAtTime(freq, now);
    gain.gain.setValueAtTime(0.0001, now);
    gain.gain.exponentialRampToValueAtTime(gainPeak, now + 0.015);
    gain.gain.exponentialRampToValueAtTime(0.0001, now + durationSec);
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start(now);
    osc.stop(now + durationSec + 0.02);
  } catch {
    // Ignore autoplay / audio context restrictions
  }
}

export function playClickSound(): void {
  playTone(620, 0.06, 0, 0.03, "triangle");
}

export function playReadySound(): void {
  playTone(523.25, 0.11, 0, 0.04, "sine"); // C5
  playTone(659.25, 0.14, 0.08, 0.04, "sine"); // E5
}

export function playSuccessSound(): void {
  playTone(523.25, 0.12, 0, 0.045, "sine");    // C5
  playTone(659.25, 0.12, 0.08, 0.045, "sine"); // E5
  playTone(783.99, 0.22, 0.16, 0.05, "sine");  // G5
}

export function playErrorSound(): void {
  playTone(260, 0.14, 0, 0.04, "sawtooth");
  playTone(200, 0.18, 0.11, 0.035, "sawtooth");
}
