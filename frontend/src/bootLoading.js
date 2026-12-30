import { API_BASE_URL } from './api/config.js';

export async function monitorBackendStartup({
  apiBase = API_BASE_URL,
  timeout = 200_000,
  requestTimeout = 4_000,
  interval = 1_500,
} = {}) {
  const overlay = document.getElementById('boot-loading');
  if (!overlay) return;
  const skip = document.getElementById('boot-loading-skip');
  const deadline = Date.now() + timeout;
  const controller = new AbortController();
  const close = () => {
    controller.abort();
    overlay.remove();
  };
  skip?.addEventListener('click', close, { once: true });

  while (!controller.signal.aborted && Date.now() < deadline) {
    const probe = new AbortController();
    const abortProbe = () => probe.abort();
    controller.signal.addEventListener('abort', abortProbe, { once: true });
    const timer = setTimeout(abortProbe, Math.min(requestTimeout, deadline - Date.now()));
    try {
      const response = await fetch(`${apiBase}/registrationCapabilities`, { signal: probe.signal });
      if (response.ok) {
        const payload = await response.json();
        if (payload?.code === 0 && Array.isArray(payload.roles)) {
          close();
          return;
        }
      }
    } catch {
      // Wait for the Vite proxy or the configured API while the backend starts.
    } finally {
      clearTimeout(timer);
      controller.signal.removeEventListener('abort', abortProbe);
    }
    const remaining = deadline - Date.now();
    if (!controller.signal.aborted && remaining > 0) {
      await new Promise(resolve => setTimeout(resolve, Math.min(interval, remaining)));
    }
  }
  close();
}
