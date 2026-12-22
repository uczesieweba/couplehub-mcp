'use strict';
const INTERVAL_MS = 15 * 60 * 1000;
const CLOCK_TICK_MS = 60 * 1000;
const TIME_ZONE = 'Australia/Melbourne';
const hourFormat = new Intl.DateTimeFormat('en-AU', {
  timeZone: TIME_ZONE, hour: '2-digit', hourCycle: 'h23'
});
const statusEl = document.getElementById('status');
const lastEl = document.getElementById('last-request');
const toggle = document.getElementById('toggle');
const manual = document.getElementById('ping');
let enabled = true, busy = false, lastAttempt = null;
function isDaytime() {
  const hour = Number(hourFormat.formatToParts(new Date()).find(part => part.type === 'hour').value);
  return hour >= 8 && hour < 20;
}
function show(message, state) {
  statusEl.textContent = message;
  statusEl.dataset.state = state;
}
function applySchedule() {
  const daytime = isDaytime();
  manual.disabled = !enabled || !daytime || busy;
  if (!enabled) {
    show('Paused manually', 'paused');
    return false;
  }
  if (!daytime) {
    show('Overnight pause — resumes at 8 am Melbourne time', 'night');
    return false;
  }
  return true;
}
async function ping() {
  if (!applySchedule() || busy) return;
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
    lastEl.textContent = 'Last successful request: ' + new Date().toLocaleTimeString('en-AU', {timeZone: TIME_ZONE}) + ' (Melbourne)';
    if (enabled && isDaytime()) show('CoupleHub is responding', 'ok');
  } catch {
    if (enabled && isDaytime()) show('Request failed. Try again or wait for the next check.', 'error');
  } finally {
    busy = false;
    applySchedule();
  }
}
function tick() {
  if (!applySchedule() || busy) return;
  if (lastAttempt === null || Date.now() - lastAttempt >= INTERVAL_MS) return ping();
}
manual.onclick = ping;
toggle.onclick = () => {
  enabled = !enabled;
  toggle.textContent = enabled ? 'Pause' : 'Resume';
  if (applySchedule()) return ping();
};
setInterval(tick, CLOCK_TICK_MS);
document.addEventListener('visibilitychange', () => {if (!document.hidden) tick();});
window.addEventListener('focus', tick);
tick();
