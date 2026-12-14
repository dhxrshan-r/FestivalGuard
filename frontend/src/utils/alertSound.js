/**
 * Web Audio API alert chime helper for High/Critical crowd safety events.
 * Fails silently when AudioContext is unavailable or blocked by autoplay policy.
 */
export function playAlertChime(severity = 'High') {
  try {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return false;
    const ctx = new AudioCtx();
    const isCritical = severity === 'Critical';
    const tones = isCritical ? [880, 660, 880] : [660, 520];
    tones.forEach((freq, idx) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = 'sine';
      osc.frequency.value = freq;
      const start = ctx.currentTime + idx * 0.14;
      gain.gain.setValueAtTime(0.08, start);
      gain.gain.exponentialRampToValueAtTime(0.001, start + 0.12);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(start);
      osc.stop(start + 0.12);
    });
    return true;
  } catch {
    return false;
  }
}

export function shouldTriggerAudioCue(alert, seenIds) {
  if (!alert || !alert.id || seenIds.has(alert.id)) return false;
  return alert.severity === 'Critical' || alert.severity === 'High';
}
