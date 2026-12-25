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
  {id: 'ted', url: 'https://ted-mcp-43yo.onrender.com/health', expected: 'JSON with "status" set to "ok"'},
  {id: 'hub', url: '/health', expected: 'plain text "OK"'}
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

// Only display public health data in the tab that made the request. Never put
// the response body, headers or browser error in localStorage.
const safeHeaders = [
  'content-type', 'content-length', 'content-encoding', 'date', 'retry-after',
  'cache-control', 'age', 'server', 'rndr-id', 'x-request-id', 'x-render-origin-server',
  'cf-ray', 'cf-cache-status', 'ratelimit', 'ratelimit-remaining', 'ratelimit-reset',
  'x-ratelimit-limit', 'x-ratelimit-remaining', 'x-ratelimit-reset'
];
const BODY_LIMIT = 65536;

function validate(service, response, body) {
  const text = body.trim();
  const http = 'HTTP ' + response.status;
  if (response.status === 429) return ['Rate limited (429)', 'The server asked us to slow down. Manual checks for this service are paused until the next scheduled check.'];
  if (!response.ok) return [http, 'The server returned an HTTP error. See the response below.'];
  if (!text) return [http + ' · Empty body', 'The response contained no text.'];
  if (/^(?:<!doctype\s+html|<html\b)/i.test(text) || /^text\/html\b/i.test(response.headers.get('content-type'))) {
    return [http + ' · HTML page', 'The browser received a web page. It may be a loading or error page.'];
  }
  if (service.id === 'hub') {
    if (text !== 'OK') return [http + ' · Text mismatch', 'The response text didn’t match.'];
  } else {
    let data;
    try { data = JSON.parse(text); }
    catch { return [http + ' · Invalid JSON', 'The response could not be read as JSON.']; }
    if (data?.status !== 'ok') return [http + ' · Status mismatch', 'The JSON status was missing or different.'];
  }
  return ['Responding', 'Health check passed.'];
}

function displayReport(service, now, response, body, reason) {
  const {id, state, expected} = service;
  const elapsed = Date.now() - now;
  const lines = [
    (id === 'ted' ? 'Teddy' : 'CoupleHubMemory') + ' · ' + state.result,
    reason,
    'Expected ' + expected
  ];
  if (response) {
    lines.push(('HTTP ' + response.status + ' ' + response.statusText).trim());
    if (state.blockedUntil) lines.push('Retry no earlier than ' + new Date(state.blockedUntil).toISOString());
    lines.push('', 'Response body');
    if (body == null) lines.push('[Could not read the body]');
    else {
      // Make whitespace visible in short plain text without escaping JSON or HTML.
      const quote = body.length < 250 && !/^\s*[<{\[]/.test(body);
      lines.push(quote ? JSON.stringify(body) : body.slice(0, BODY_LIMIT));
      if (body.length > BODY_LIMIT) lines.push('[Showing the first ' + BODY_LIMIT + ' of ' + body.length + ' characters]');
    }
  } else {
    lines.push('No HTTP status, headers or body were available to the browser.');
  }
  lines.push('', 'GET ' + new URL(service.url, location.origin).href,
    'Started ' + new Date(now).toISOString() + ' (' + time.format(now) + ' Melbourne)',
    'Duration ' + elapsed + ' ms');
  if (response) {
    lines.push('', 'Selected response headers');
    const before = lines.length;
    for (const name of safeHeaders) {
      const value = response.headers.get(name);
      if (value) lines.push(name + ': ' + value);
    }
    if (lines.length === before) lines.push('[None visible to this tab]');
  }
  const summary = response?.ok ? reason + ' Expected ' + expected + '.' : reason;
  const report = {at:now, text:lines.join('\n'), summary, elapsed};
  service.report = report;
  if (state.result !== 'Responding') service.failure = report;
  byId(id + '-feedback').textContent = '';
}

function renderReport(service) {
  const {id, state, report, failure} = service;
  const details = byId(id + '-details');
  const reason = byId(id + '-reason');
  const current = report && report.at === state.checkedAt;
  const failed = state.result && !['Checking…', 'Responding'].includes(state.result);
  reason.hidden = !failed;
  if (failed) {
    reason.textContent = current ? report.summary
      : 'The earlier response wasn’t captured in this tab. Use Check now to see a fresh result.';
  }
  details.hidden = !report;
  if (!report) return;
  const previous = failure && failure !== report;
  const label = (current ? 'Response details' : 'Last check in this tab') + ' · ' + report.elapsed + ' ms';
  byId(id + '-summary').textContent = label + (previous ? ' · Last failure included' : '');
  const content = report.text + (previous ? '\n\nLast failure in this tab\n' + failure.text : '');
  const output = byId(id + '-report');
  if (output.textContent !== content) {
    output.textContent = content;
    output.scrollTop = 0;
    details.open = !!(failed && current);
  }
}

for (const {id} of services) {
  byId(id + '-copy').onclick = async () => {
    const output = byId(id + '-report');
    const feedback = byId(id + '-feedback');
    try {
      await navigator.clipboard.writeText(output.textContent);
      feedback.textContent = 'Copied';
    } catch {
      window.getSelection()?.selectAllChildren(output);
      feedback.textContent = 'Select and copy the text above.';
    }
  };
}

async function probe(service, forced) {
  const now = Date.now();
  const state = service.state = read(service.id, service.state);
  if (paused || overnight(now) || state.blockedUntil > now || (!forced && state.next > now)) return;

  // Schedule from request start so cold starts don't extend the interval.
  state.next = now + (12 * 60 + Math.floor(Math.random() * 121)) * 1000;
  state.blockedUntil = 0;
  state.checkedAt = now;
  state.result = 'Checking…';
  save(service.id, state);
  render();
  let response, body, reason;
  try {
    response = await fetch(service.url, {
      credentials: 'omit', cache: 'no-store', redirect: 'error', referrerPolicy: 'no-referrer',
      signal: AbortSignal.timeout(90_000)
    });
    if (response.status === 429) {
      const until = retryAfter(response.headers.get('Retry-After'));
      if (Number.isFinite(until) && until <= 8.64e15) state.next = Math.max(state.next, until);
      state.blockedUntil = state.next;
    }
    body = await response.text();
    [state.result, reason] = validate(service, response, body);
    if (state.result === 'Responding') state.last = Date.now();
  } catch (error) {
    const timedOut = error.name === 'TimeoutError';
    state.result = response ? 'HTTP ' + response.status + ' · Body unreadable'
      : timedOut ? 'Timed out' : 'No response';
    reason = (timedOut ? 'The 90-second timeout expired. ' : '') + error.name + ': ' + error.message;
  }
  save(service.id, state);
  displayReport(service, now, response, body, reason);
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
  for (const service of services) {
    const {id, state, busy} = service;
    renderReport(service);
    const {last, next, result} = state;
    const status = byId(id + '-status');
    const label = !active ? mode : result === 'Unexpected response' ? 'Earlier check failed' : result || 'Waiting';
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
