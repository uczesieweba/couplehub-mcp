'use strict';
const INTERVAL_MS = 15 * 60 * 1000;
const statusEl = document.getElementById('status');
const lastEl = document.getElementById('last-request');
const toggle = document.getElementById('toggle');
const manual = document.getElementById('ping');
let enabled = true, busy = false, lastAttempt = 0;
function show(message, state) {
  statusEl.textContent = message;
  statusEl.dataset.state = state;
}
async function ping() {
  if (!enabled || busy) return;
  busy = true;
  lastAttempt = Date.now();
  manual.disabled = true;
  show('Checking CoupleHub…', 'pending');
  try {
    const response = await fetch('/health', {
      cache: 'no-store', credentials: 'omit', redirect: 'error',
      signal: AbortSignal.timeout(60000)
    });
    if (!response.ok || (await response.text()).trim() !== 'OK') throw Error('Health check failed');
    lastEl.textContent = 'Last successful request: ' + new Date().toLocaleTimeString();
    if (enabled) show('CoupleHub is responding', 'ok');
  } catch {
    if (enabled) show('Request failed. Try again or wait for the next check.', 'error');
  } finally {
    busy = false;
    manual.disabled = !enabled;
  }
}
manual.onclick = ping;
toggle.onclick = () => {
  enabled = !enabled;
  toggle.textContent = enabled ? 'Pause' : 'Resume';
  manual.disabled = !enabled || busy;
  if (enabled) ping();
  else show('Paused', 'paused');
};
setInterval(ping, INTERVAL_MS);
function checkAfterResume() {
  if (!document.hidden && Date.now() - lastAttempt >= INTERVAL_MS) ping();
}
document.addEventListener('visibilitychange', checkAfterResume);
window.addEventListener('focus', checkAfterResume);
ping();
