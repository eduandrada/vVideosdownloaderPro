/**
 * Subtle, zero-dependency Web Audio API tactile sound feedback for vVideosdownloaderPro v7.0.0.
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
    const AudioCtx =
      window.AudioContext ||
      (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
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

function playTone(
  freq: number,
  durationSec: number,
  startOffset = 0,
  gainPeak = 0.045,
  type: OscillatorType = "sine",
  endFreq?: number
) {
  const ctx = getCtx();
  if (!ctx) return;
  try {
    const now = ctx.currentTime + startOffset;
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = type;
    osc.frequency.setValueAtTime(freq, now);
    if (endFreq && endFreq > 0) {
      osc.frequency.exponentialRampToValueAtTime(endFreq, now + durationSec);
    }
    gain.gain.setValueAtTime(0.0001, now);
    gain.gain.exponentialRampToValueAtTime(gainPeak, now + 0.014);
    gain.gain.exponentialRampToValueAtTime(0.0001, now + durationSec);
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start(now);
    osc.stop(now + durationSec + 0.025);
  } catch {
    // Ignore autoplay / audio context restrictions
  }
}

export function playClickSound(): void {
  playTone(620, 0.055, 0, 0.028, "triangle", 740);
}

/** Crisp tactile pop when a link is detected & pasted. */
export function playPasteSound(): void {
  playTone(440, 0.07, 0, 0.032, "sine", 660);
  playTone(880, 0.09, 0.045, 0.026, "triangle");
}

/** Subtle rising chime when video metadata analysis finishes. */
export function playReadySound(): void {
  playTone(523.25, 0.11, 0, 0.038, "sine"); // C5
  playTone(659.25, 0.13, 0.07, 0.04, "sine"); // E5
  playTone(783.99, 0.16, 0.14, 0.035, "triangle"); // G5
}

/** Celebratory harmonic chord arpeggio when a download completes & verifies. */
export function playSuccessSound(): void {
  playTone(523.25, 0.14, 0, 0.048, "sine");      // C5
  playTone(659.25, 0.14, 0.075, 0.048, "sine");  // E5
  playTone(783.99, 0.16, 0.15, 0.05, "sine");    // G5
  playTone(1046.5, 0.34, 0.225, 0.055, "sine");  // C6 (bright resolution)
  playTone(523.25, 0.34, 0.225, 0.022, "triangle"); // Warm octave body
}

export function playErrorSound(): void {
  playTone(260, 0.14, 0, 0.04, "sawtooth", 220);
  playTone(195, 0.18, 0.11, 0.035, "sawtooth", 170);
}
