import test from 'node:test';
import assert from 'node:assert/strict';

// Minimal browser globals so client.js can load in Node test runner
const store = new Map();
globalThis.localStorage = {
  getItem: (k) => (store.has(k) ? store.get(k) : null),
  setItem: (k, v) => store.set(k, String(v)),
  removeItem: (k) => store.delete(k),
};
globalThis.window = {
  location: { protocol: 'https:', host: 'festival.example.com' },
};

const {
  apiErrorMessage,
  buildStreamUrl,
  buildWsUrl,
  getRefreshToken,
  getToken,
  setToken,
} = await import('../api/client.js');

test('apiErrorMessage normalizes string, 422 array, and fallback errors', () => {
  assert.equal(
    apiErrorMessage({ response: { data: { detail: 'Camera not found.' } } }),
    'Camera not found.'
  );
  assert.equal(
    apiErrorMessage({
      response: {
        data: {
          detail: [{ loc: ['body', 'name'], msg: 'Field required' }],
        },
      },
    }),
    'name: Field required'
  );
  assert.equal(apiErrorMessage({}, 'Default error'), 'Default error');
});

test('token helpers and URL builders encode JWT correctly', () => {
  setToken('jwt-abc', 'ref-xyz');
  assert.equal(getToken(), 'jwt-abc');
  assert.equal(getRefreshToken(), 'ref-xyz');
  assert.equal(buildStreamUrl('/api/streams/cam1/stream.mjpg'), '/api/streams/cam1/stream.mjpg?token=jwt-abc');
  assert.equal(buildWsUrl('/api/ws/telemetry'), 'wss://festival.example.com/api/ws/telemetry?token=jwt-abc');

  setToken(null);
  assert.equal(getToken(), null);
  assert.equal(getRefreshToken(), null);
});
