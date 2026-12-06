// app.js 상태 처리 단위 테스트. 브라우저 대신 가짜 DOM과 fetch로 실제 스크립트를 실행합니다.
// 실행: scripts/check.sh frontend (또는 node --test frontend/tests/app.test.js)
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const SOURCE = fs.readFileSync(path.join(__dirname, '../src/app.js'), 'utf8');
const TARGETS = ['public-web', 'partner-api', 'document-service', 'customer-api', 'customer-db', 'test-api'];

function element() {
  return {
    value: '', textContent: '', innerHTML: '', className: '', disabled: false, hidden: false, style: {}, dataset: {},
    classList: { toggle() {}, add() {}, remove() {} },
    append() {}, remove() {}, showModal() {}, close() {}, addEventListener() {},
    querySelector() { return element(); }, querySelectorAll() { return []; }, closest() { return element(); },
  };
}

function sampleState(revision = 7) {
  const apps = [{ app: 'reference', profile: 'monitoring', ready: true, replicas: 1, probe_ok: true, baseline_ok: true },
    { app: 'development-demo', profile: 'development', ready: true, replicas: 1, probe_ok: true, baseline_ok: true }];
  const rows = apps.flatMap(a => TARGETS.map(t => ({ app: a.app, profile: a.profile, target: t, expected: 'DENY', verdict: 'PASS', basis: 'TCP_FAILED_WITH_REFERENCE', observed: {} })));
  rows[7].verdict = 'FAIL';
  return {
    round_id: 'round-1', checked_at: new Date().toISOString(), revision, config_revision: revision, open_count: 1,
    pending: false, fresh: true, worker_error: null, apps, rows, services: Object.fromEntries(TARGETS.map(t => [t, 'UP'])),
    policies: { development: ['public-web', 'test-api'] }, actual_policies: {}, incidents: [], audit: [],
  };
}

function setup(mode, { token = 'valid-token', revision = 7 } = {}) {
  const elems = new Map(), requests = [], actions = [element(), element()];
  const clock = { now: 0 };
  let ready;
  const ctx = vm.createContext({
    console, structuredClone, Date, URL, AbortController, setTimeout, clearTimeout, setInterval: () => 0,
    CSS: { escape: s => s }, location: { hash: '' }, performance: { now: () => clock.now },
    window: { addEventListener() {} },
    document: {
      getElementById(id) { if (!elems.has(id)) elems.set(id, element()); return elems.get(id); },
      querySelectorAll: sel => (sel === '.action' ? actions : []), querySelector: () => element(),
      addEventListener: (name, fn) => { if (name === 'DOMContentLoaded') ready = fn; },
    },
    fetch: async (url, opts = {}) => {
      requests.push([url, opts]);
      if (url === 'api/access-mode') return { ok: true, status: 200, json: async () => ({ mode }) };
      const ok = mode === 'demo' || opts.headers?.['X-RG-Token'] === token;
      const body = !ok ? { error: 'unauthorized' } : url === 'api/state' ? sampleState(revision) : { ok: true, message: '완료' };
      return { ok, status: ok ? 200 : 401, json: async () => body };
    },
  });
  vm.runInContext(SOURCE, ctx);
  const run = code => vm.runInContext(code, ctx);
  const settle = () => new Promise(r => setImmediate(r));
  return { elems, requests, actions, clock, run, settle, start: () => ready() };
}

test('esc는 HTML 특수 문자를 이스케이프합니다', () => {
  const { run } = setup('demo');
  assert.equal(run(`esc('<a href="x">&\\'')`), '&lt;a href=&quot;x&quot;&gt;&amp;&#39;');
  assert.equal(run('esc(null)'), '-');
});

test('demo 모드는 토큰 없이 자동 연결하고 판정 수를 표시합니다', async () => {
  const t = setup('demo');
  t.start(); await t.settle(); await t.settle(); await t.settle();
  assert.equal(t.requests[0][0], 'api/access-mode');
  assert.equal(t.requests[1][0], 'api/state');
  assert.equal(t.requests[1][1].headers['X-RG-Token'], '');
  assert.equal(t.elems.get('authForm').hidden, true);
  assert.equal(t.elems.get('pass').textContent, 11);
  assert.equal(t.elems.get('fail').textContent, 1);
  assert.equal(t.actions[0].disabled, false);
});

test('조회 불가 시 모든 판정과 서비스를 UNKNOWN으로 바꾸고 정책 적용을 막습니다', async () => {
  const t = setup('demo');
  t.start(); await t.settle(); await t.settle(); await t.settle();
  assert.equal(t.elems.get('save').disabled, false);
  t.run(`unavailableState('connection lost')`);
  assert.equal(t.run(`state.rows.every(r => r.verdict === 'UNKNOWN' && r.basis === 'STATE_UNAVAILABLE')`), true);
  assert.equal(t.run(`Object.values(state.services).every(v => v === 'UNKNOWN')`), true);
  assert.equal(t.elems.get('save').disabled, true);
  assert.equal(t.elems.get('open').textContent, '—');
});

test('설정 revision이 초안과 다르면 정책 적용을 막고 다시 불러오면 풉니다', async () => {
  const t = setup('demo');
  t.start(); await t.settle(); await t.settle(); await t.settle();
  t.run(`accept({ ...state, config_revision: 8 })`);
  assert.equal(t.run('draftRevision'), 7);
  assert.equal(t.elems.get('save').disabled, true);
  t.run('draftRevision = 8; draftInfo()');
  assert.equal(t.elems.get('save').disabled, false);
});

test('마지막 성공 조회가 60초를 넘으면 결과를 무효 처리합니다', async () => {
  const t = setup('demo');
  t.start(); await t.settle(); await t.settle(); await t.settle();
  t.clock.now = 61000;
  t.run('expire()');
  assert.equal(t.run(`state.rows[0].verdict`), 'UNKNOWN');
  assert.equal(t.elems.get('save').disabled, true);
});

test('정식 정책 적용 요청에 초안 revision을 함께 보냅니다', async () => {
  const t = setup('demo');
  t.start(); await t.settle(); await t.settle(); await t.settle();
  await t.run(`action('policyMsg', 'policy', { profile: 'development', base_revision: draftRevision, allowed: ['public-web'] })`);
  const post = t.requests.find(([url]) => url === 'api/policy');
  assert.deepEqual(JSON.parse(post[1].body), { profile: 'development', base_revision: 7, allowed: ['public-web'] });
  assert.equal(post[1].method, 'POST');
});

test('admin 모드는 인증 전 조회하지 않고, 올바른 토큰만 연결하며, 인증 해제 시 상태를 지웁니다', async () => {
  const t = setup('admin');
  t.start(); await t.settle(); await t.settle();
  assert.equal(t.elems.get('authForm').hidden, false);
  assert.equal(t.requests.length, 1);
  assert.equal(t.actions[0].disabled, true);

  t.elems.get('token').value = 'wrong';
  await t.run('connectAdmin()');
  assert.equal(t.run('canAccess()'), false);

  t.elems.get('token').value = 'valid-token';
  await t.run('connectAdmin()');
  assert.equal(t.run('canAccess()'), true);
  assert.equal(t.requests.at(-1)[1].headers['X-RG-Token'], 'valid-token');
  assert.equal(t.elems.get('token').value, '');
  assert.equal(t.actions[0].disabled, false);

  t.run('disconnectAdmin()');
  assert.equal(t.run('canAccess()'), false);
  assert.equal(t.run('token'), '');
  assert.equal(t.run('state'), null);
  assert.equal(t.actions[0].disabled, true);
});
