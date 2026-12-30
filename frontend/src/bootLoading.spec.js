import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { monitorBackendStartup } from './bootLoading.js';

beforeEach(() => {
  vi.useFakeTimers();
  document.body.innerHTML = '<div id="boot-loading"><button id="boot-loading-skip">进入登录页</button></div>';
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
  document.body.replaceChildren();
});

it('checks the configured API and waits for a valid JSON readiness response', async () => {
  const fetch = vi.fn()
    .mockResolvedValueOnce({ ok: true, json: async () => { throw new SyntaxError('HTML fallback'); } })
    .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, roles: ['doctor', 'patient'] }) });
  vi.stubGlobal('fetch', fetch);
  const startup = monitorBackendStartup({ apiBase: 'https://api.example.test/v1', interval: 10 });
  expect(fetch.mock.calls[0][0]).toBe('https://api.example.test/v1/registrationCapabilities');
  await vi.advanceTimersByTimeAsync(0);
  expect(document.getElementById('boot-loading')).not.toBeNull();
  await vi.advanceTimersByTimeAsync(10);
  await startup;
  expect(document.getElementById('boot-loading')).toBeNull();
});

it('aborts an unresponsive probe and releases the login screen at the deadline', async () => {
  vi.stubGlobal('fetch', vi.fn((url, { signal }) => new Promise((resolve, reject) => {
    signal.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError')), { once: true });
  })));
  const startup = monitorBackendStartup({ timeout: 20, requestTimeout: 50 });
  await vi.advanceTimersByTimeAsync(20);
  await startup;
  expect(document.getElementById('boot-loading')).toBeNull();
});

it('lets the user leave the overlay while a probe is in progress', async () => {
  let probeSignal;
  vi.stubGlobal('fetch', vi.fn((url, { signal }) => new Promise((resolve, reject) => {
    probeSignal = signal;
    signal.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError')), { once: true });
  })));
  const startup = monitorBackendStartup();
  document.getElementById('boot-loading-skip').click();
  await startup;
  expect(probeSignal.aborted).toBe(true);
  expect(document.getElementById('boot-loading')).toBeNull();
});
