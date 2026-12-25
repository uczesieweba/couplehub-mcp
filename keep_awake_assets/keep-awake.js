'use strict';

const ZONE = 'Australia/Melbourne';
const MINUTE = 60_000;
const byId = id => document.getElementById(id);
const clock = new Intl.DateTimeFormat('en-AU', {
  timeZone: ZONE, hour: '2-digit', minute: '2-digit', hourCycle: 'h23'
});
const time = new Intl.DateTimeFormat('en-AU', {
  timeZone: ZONE, hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23'
});
const overnight = ms => Number(clock.format(ms).slice(0, 2)) < 6;
const services = [
  {id: 'ted', url: 'https://ted-mcp-43yo.onrender.com/health', valid: async r => (await r.json()).status === 'ok'},
  {id: 'hub', url: '/health', valid: async r => (await r.text()).trim() === 'OK'}
];
const toggle = byId('toggle');
const manual = byId('ping');
const prefix = 'keep-awake-v2:';
let timer;

// Share only timing and liveness data. A second tab or reload should not double the checks.
function read(key, fallback) {
  try { return JSON.parse(localStorage.getItem(prefix + key)) ?? fallback; }
  catch { return fallback; }
}
function save(key, value) {
  try { localStorage.setItem(prefix + key, JSON.stringify(value)); }
  catch { /* The current tab also works with storage disabled. */ }
}
let paused = read('paused', false);
for (const service of services) service.state = read(service.id, {});

function retryAfter(value) {
  if (!value) return 0;
  if (/^\d+$/.test(value)) return Date.now() + Number(value) * 1000;
  return Date.parse(value) || 0;
}

async function probe(service, forced) {
  const now = Date.now();
  const state = service.state = read(service.id, service.state);
  if (paused || overnight(now) || state.blockedUntil > now || (!forced && state.next > now)) return;

  // Schedule from request start so cold starts don't extend the interval.
  state.next = now + (12 * 60 + Math.floor(Math.random() * 121)) * 1000;
  state.blockedUntil = 0;
  state.result = 'Checking…';
  save(service.id, state);
  render();
  try {
    const response = await fetch(service.url, {
      credentials: 'omit', cache: 'no-store', redirect: 'error', referrerPolicy: 'no-referrer',
      signal: AbortSignal.timeout(90_000)
    });
    if (response.status === 429) {
      state.result = 'Rate limited (429)';
      state.next = Math.max(state.next, retryAfter(response.headers.get('Retry-After')));
      state.blockedUntil = state.next;
    } else if (!response.ok) {
      state.result = 'HTTP ' + response.status;
    } else if (await service.valid(response)) {
      state.last = Date.now();
      state.result = 'Responding';
    } else {
      state.result = 'Unexpected response';
    }
  } catch (error) {
    state.result = error.name === 'TimeoutError' ? 'Timed out' : 'Check failed';
  } finally {
    save(service.id, state);
  }
}

async function check(service, forced) {
  service.busy = true;
  try {
    if (navigator.locks) {
      await navigator.locks.request(prefix + service.id, {ifAvailable: true}, lock => {
        if (lock) return probe(service, forced);
        service.state = read(service.id, service.state);
      });
    } else {
      await probe(service, forced);
    }
  } finally {
    service.busy = false;
    render();
  }
}

function render() {
  const now = Date.now();
  const quiet = overnight(now);
  const active = !paused && !quiet;
  const mode = paused ? 'Paused' : quiet ? 'Overnight pause' : 'Running';
  byId('mode').textContent = mode;
  byId('clock').textContent = clock.format(now);
  toggle.disabled = false;
  toggle.textContent = paused ? 'Resume' : 'Pause';
  manual.disabled = !active || services.some(s => s.busy) || services.every(s => s.state.blockedUntil > now);

  let wakeIn = MINUTE - (now % MINUTE);
  for (const {id, state, busy} of services) {
    const {last, next, result} = state;
    const status = byId(id + '-status');
    const label = active ? result || 'Waiting' : mode;
    if (status.textContent !== label) status.textContent = label;
    status.dataset.state = !active || !result || result === 'Checking…' ? 'idle'
      : result === 'Responding' ? 'ok' : 'error';
    byId(id + '-last').textContent = last ? time.format(last) : '—';
    byId(id + '-next').textContent = paused ? '—' : quiet && !(next > now) ? '06:00'
      : !next || next <= now ? 'Due now' : overnight(next) ? '06:00' : time.format(next);
    if (active && !busy && next > now) wakeIn = Math.min(wakeIn, next - now);
  }
  clearTimeout(timer);
  timer = setTimeout(tick, wakeIn);
}

function tick(forced = false) {
  const now = Date.now();
  if (!paused && !overnight(now)) {
    for (const service of services) {
      if (!service.busy && (forced || !(service.state.next > now))) check(service, forced);
    }
  }
  render();
}

toggle.onclick = () => {
  paused = !paused;
  save('paused', paused);
  tick();
};
manual.onclick = () => { if (!manual.disabled) tick(true); };
window.addEventListener('storage', event => {
  if (!event.key?.startsWith(prefix)) return;
  paused = read('paused', paused);
  for (const s of services) if (!s.busy) s.state = read(s.id, s.state);
  tick();
});
document.addEventListener('visibilitychange', () => { if (!document.hidden) tick(); });
window.addEventListener('focus', () => tick());
window.addEventListener('pageshow', () => tick());
tick();
