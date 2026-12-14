import test from 'node:test';
import assert from 'node:assert/strict';
import { playAlertChime, shouldTriggerAudioCue } from '../utils/alertSound.js';

test('shouldTriggerAudioCue triggers only once for High/Critical alerts', () => {
  const seen = new Set();
  assert.equal(shouldTriggerAudioCue(null, seen), false);
  assert.equal(shouldTriggerAudioCue({ id: 'a1', severity: 'Low' }, seen), false);
  assert.equal(shouldTriggerAudioCue({ id: 'a2', severity: 'Moderate' }, seen), false);
  assert.equal(shouldTriggerAudioCue({ id: 'a3', severity: 'High' }, seen), true);
  seen.add('a3');
  assert.equal(shouldTriggerAudioCue({ id: 'a3', severity: 'High' }, seen), false);
  assert.equal(shouldTriggerAudioCue({ id: 'a4', severity: 'Critical' }, seen), true);
});

test('playAlertChime degrades safely without AudioContext and plays when available', () => {
  const prevWindow = globalThis.window;
  try {
    globalThis.window = {};
    assert.equal(playAlertChime('Critical'), false);

    let oscCount = 0;
    globalThis.window = {
      AudioContext: class {
        constructor() {
          this.currentTime = 0;
          this.destination = {};
        }
        createOscillator() {
          oscCount += 1;
          return {
            type: 'sine',
            frequency: { value: 0 },
            connect() {},
            start() {},
            stop() {},
          };
        }
        createGain() {
          return {
            gain: {
              setValueAtTime() {},
              exponentialRampToValueAtTime() {},
            },
            connect() {},
          };
        }
      },
    };
    assert.equal(playAlertChime('Critical'), true);
    assert.equal(oscCount, 3);
  } finally {
    globalThis.window = prevWindow;
  }
});
