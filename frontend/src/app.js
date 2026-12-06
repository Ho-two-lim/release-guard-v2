// ReleaseGuard 대시보드
// Manager API(/api, docs/API.md V2.1.1)를 4초마다 조회해 현황 · 접근 매트릭스 · 앱 · 정책 · 시나리오 · 이력을 그립니다.
// 상태 처리 규칙(재검사 중/오래된 결과는 UNKNOWN, 정책 초안 revision 충돌, 60초 만료)은 백엔드 검증 UI와 같습니다.
// 화면의 인증 상태는 편의용이며 실제 권한 검사는 Manager가 모든 요청마다 수행합니다.

const TARGETS = ['public-web', 'partner-api', 'document-service', 'customer-api', 'customer-db', 'test-api'];
const PROFILES = ['public', 'partner', 'internal', 'privileged', 'development'];
const TARGET_INFO = {
  'public-web': 'HTTP 8080 · 공개 웹', 'partner-api': 'HTTP 8080 · 협력사 API', 'document-service': 'HTTP 8080 · 문서 서비스',
  'customer-api': 'HTTP 8080 · 고객 API', 'customer-db': 'TCP 5432 · 고객 DB', 'test-api': 'HTTP 8080 · 테스트 API',
};
const DEFAULT_POLICIES = {
  public: ['public-web'], partner: ['public-web', 'partner-api'], internal: ['public-web', 'document-service', 'customer-api'],
  privileged: ['public-web', 'document-service', 'customer-api', 'customer-db'], development: ['public-web', 'test-api'],
};
const PROFILE_COLORS = {
  public: '#22d3ee', partner: '#a855f7', internal: '#3b82f6', privileged: '#f59e0b', development: '#22c55e', monitoring: '#8b93a7',
};
const COLORS = {
  PASS: '#22c55e', UP: '#22c55e', RECOVERED: '#22c55e', OK: '#22c55e', Ready: '#22c55e',
  FAIL: '#f43f5e', DOWN: '#f43f5e', OPEN: '#f43f5e', 'Not Ready': '#f43f5e',
  UNKNOWN: '#f59e0b', Pending: '#f59e0b', Stopped: '#8b93a7', CLOSED: '#8b93a7',
};
const BASIS = {
  TCP_CONNECTED: 'TCP 연결 성공',
  TCP_FAILED_WITH_REFERENCE: 'TCP 연결 실패 · 기준 Probe와 Control 경로는 정상',
  INSUFFICIENT_EVIDENCE: '근거 부족 (DNS 실패 또는 기준 경로 이상)',
  ROLLOUT_PENDING: '재배포 진행 중',
  CONFIG_CHANGED: '설정 변경 후 재검사 대기',
  STALE: '검사 결과가 60초 이상 지남',
  STALE_SAMPLE: '이 표본이 60초 이상 지남',
  STATE_UNAVAILABLE: '상태 조회 불가',
};
const KINDS = {
  UNAUTHORIZED_ACCESS: '비인가 접근 가능', EXPECTED_ACCESS_FAILED: '허용 경로 접근 이상',
  SERVICE_DOWN: '서비스 장애', PROBE_DOWN: 'Probe 수집 중단',
};
const ACTIONS = {
  deploy: ['배포', '#6366f1'], delete: ['삭제', '#f43f5e'], profile: ['권한 변경', '#a855f7'], policy: ['정책 변경', '#3b82f6'],
  repair: ['복구', '#22c55e'], fault: ['오류 주입', '#f43f5e'], scenario: ['시나리오', '#f59e0b'],
};
const PAGES = {
  overview: ['Overview', '운영 현황'], matrix: ['Access Verification', '접근 검증'], apps: ['Applications', '앱 관리'],
  policy: ['Expected Policy', '정책 관리'], scenario: ['Scenario', '시나리오 실행 및 복구'], history: ['History', '이력'],
};
const APP_NAME = /^[a-z](?:[a-z0-9-]{0,28}[a-z0-9])?$/;

let accessMode = null, adminAuthorized = false, authPending = false;
let token = '', state = null, busy = false, refreshing = false, profileDrafts = {}, draftRevision = null;
let lastSuccess = 0, unavailable = false, epoch = 0, incidentFilter = 'ALL', statsLoaded = false;

const $ = id => document.getElementById(id);
const pct = (n, total) => (total ? Math.round((n / total) * 100) : 0);

function esc(value) {
  return String(value ?? '-').replace(/[&<>"']/g, c => (
    { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}
function badge(text, label = text) {
  return `<span class="badge" style="--c:${COLORS[text] || '#8b93a7'}">${esc(label)}</span>`;
}
function profileTag(p) {
  return `<span class="tag" style="--c:${PROFILE_COLORS[p] || '#8b93a7'}">${esc(p)}</span>`;
}
function codes(list, cls = '') {
  if (!list || !list.length) return '<span class="none">없음</span>';
  return list.map(t => `<span class="code ${cls}">${esc(t)}</span>`).join('');
}
function fmt(iso) {
  if (!iso) return '—';
  const d = new Date(iso);
  if (isNaN(d)) return iso;
  return d.toLocaleString('ko-KR', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false });
}
function timeCell(iso) { return `<span class="nowrap" title="${esc(iso)} (UTC 원본)">${esc(fmt(iso))}</span>`; }
function options(id, values, selected) {
  const s = $(id), old = selected ?? s.value;
  s.innerHTML = values.map(v => `<option value="${esc(v)}">${esc(v)}</option>`).join('');
  if (values.includes(old)) s.value = old;
}
function table(id, headers, rows, empty = '항목이 없습니다.') {
  const head = `<thead><tr>${headers.map(h => `<th>${h}</th>`).join('')}</tr></thead>`;
  const body = rows.length ? rows.map(r => `<tr>${r.map(c => `<td>${c ?? ''}</td>`).join('')}</tr>`).join('')
    : `<tr><td class="empty" colspan="${headers.length}">${esc(empty)}</td></tr>`;
  $(id).innerHTML = head + `<tbody>${body}</tbody>`;
}
function msg(id, text, cls = '') { const e = $(id); e.textContent = text; e.className = 'status ' + cls; }
let toastTimer;
function toast(text, cls = '') {
  const t = $('toast'); t.textContent = text; t.className = 'toast ' + cls; t.hidden = false;
  clearTimeout(toastTimer); toastTimer = setTimeout(() => { t.hidden = true; }, 4500);
}

// window.confirm 대신 화면 톤에 맞춘 확인 창
function ask(title, text, danger = false) {
  return new Promise(resolve => {
    const box = $('confirmBox');
    $('confirmTitle').textContent = title; $('confirmText').textContent = text;
    $('confirmYes').className = 'btn ' + (danger ? 'danger' : 'primary');
    const done = v => { box.close(); resolve(v); };
    $('confirmYes').onclick = () => done(true); $('confirmNo').onclick = () => done(false);
    box.oncancel = () => resolve(false);
    box.showModal();
  });
}

// ---------------------------------------------------------------------------
// API · 접근 모드
// ---------------------------------------------------------------------------

function canAccess() { return accessMode === 'demo' || (accessMode === 'admin' && adminAuthorized); }

async function api(path, body) {
  if (accessMode !== 'demo' && (accessMode !== 'admin' || !token)) throw Error('관리자 토큰으로 먼저 연결하세요.');
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), body === undefined ? 20000 : 90000);
  try {
    const res = await fetch('api/' + path, {
      method: body === undefined ? 'GET' : 'POST',
      headers: { 'X-RG-Token': token, 'Content-Type': 'application/json', Accept: 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body), signal: controller.signal,
    });
    let x = {};
    try { x = await res.json(); } catch { x = { error: `HTTP ${res.status}` }; }
    if (!res.ok) {
      if (res.status === 401 && accessMode === 'admin') { adminAuthorized = false; token = ''; $('token').value = ''; accessControls(); }
      const e = Error((x.partial ? '[부분 변경 가능] ' : '') + (x.error || res.status)); e.status = res.status; throw e;
    }
    return x;
  } catch (e) {
    if (e.name === 'AbortError') throw Error(body === undefined ? '조회 시간 초과' : '요청 시간 초과: 실제 변경 여부를 확인한 후 재시도하세요.', { cause: e });
    throw e;
  } finally { clearTimeout(timer); }
}

function accessControls() {
  document.querySelectorAll('.action').forEach(b => { b.disabled = busy || !canAccess(); });
  $('statsRefresh').disabled = !canAccess();
  $('reloadPolicy').disabled = busy || !canAccess();
  $('refreshBtn').disabled = busy || !canAccess();
  draftInfo();
}

async function initializeAccess() {
  try {
    const r = await fetch('api/access-mode', { headers: { Accept: 'application/json' } });
    if (!r.ok) throw Error('HTTP ' + r.status);
    const m = await r.json();
    if (m.mode !== 'demo' && m.mode !== 'admin') throw Error('알 수 없는 모드');
    accessMode = m.mode;
  } catch (e) {
    $('modeLabel').textContent = 'Manager 연결 실패';
    $('liveText').textContent = '접근 모드 확인 불가';
    $('liveDot').className = 'live bad';
    banner('bad', `Manager에 연결하지 못했습니다 (${e.message}). /api 프록시 설정과 Manager 상태를 확인하세요. 30초 뒤 다시 시도합니다.`);
    setTimeout(initializeAccess, 30000);
    return;
  }
  $('modeLabel').textContent = accessMode === 'demo' ? '데모 모드' : '관리자 인증 모드';
  $('modeDescription').textContent = accessMode === 'demo'
    ? '토큰 없이 모든 기능 사용 · 접근이 제한된 실습 환경 전용'
    : '관리자 토큰으로 인증하면 모든 조회 · 변경 기능을 쓸 수 있습니다. 새로 고침하면 다시 인증해야 합니다.';
  $('authForm').hidden = accessMode !== 'admin';
  accessControls();
  if (accessMode === 'demo') { banner(''); refresh(); }
  else { $('liveText').textContent = '관리자 인증 대기'; banner('warn', '관리자 토큰으로 연결하면 현황을 불러옵니다.'); msg('connectionMsg', '관리자 인증 대기'); }
}

function disconnectAdmin() {
  if (accessMode !== 'admin' || busy || authPending) return;
  epoch++; adminAuthorized = false; token = ''; $('token').value = ''; state = null; draftRevision = null;
  lastSuccess = 0; unavailable = true; profileDrafts = {}; statsLoaded = false;
  $('stats').innerHTML = '<tr><td class="empty">통계 조회를 누르면 불러옵니다.</td></tr>';
  for (const id of ['apps', 'checks', 'matrixTable', 'probes', 'policies', 'incidents', 'audit', 'services', 'openList', 'appList', 'donut']) $(id).innerHTML = '';
  for (const id of ['pass', 'fail', 'unknown', 'open']) $(id).textContent = '—';
  $('actual').textContent = '인증 대기'; $('stamp').textContent = '인증 대기';
  $('liveDot').className = 'live'; $('liveText').textContent = '관리자 인증 대기';
  banner('warn', '관리자 토큰으로 연결하면 현황을 불러옵니다.');
  msg('connectionMsg', '관리자 인증 대기');
  accessControls();
}

async function connectAdmin() {
  if (accessMode !== 'admin' || busy || authPending) return;
  const candidate = $('token').value;
  if (!candidate) { msg('connectionMsg', '관리자 토큰을 입력하세요.', 'error'); return; }
  disconnectAdmin(); authPending = true; token = candidate;
  const seq = ++epoch;
  try {
    const next = await api('state');
    if (seq !== epoch) return;
    adminAuthorized = true; accept(next); msg('connectionMsg', '관리자 인증 완료', 'ok');
  } catch (e) {
    adminAuthorized = false; token = ''; msg('connectionMsg', e.message, 'error');
  } finally { authPending = false; $('token').value = ''; accessControls(); }
}

// ---------------------------------------------------------------------------
// 상태 조회 · 신선도
// ---------------------------------------------------------------------------

function banner(kind, text) {
  const b = $('banner');
  b.hidden = !text; b.className = 'banner ' + kind; b.textContent = text || '';
}

function unavailableState(reason) {
  unavailable = true;
  if (state) {
    const next = structuredClone(state);
    next.pending = true; next.fresh = false;
    next.rows = next.rows.map(r => ({ ...r, verdict: 'UNKNOWN', basis: 'STATE_UNAVAILABLE' }));
    next.services = Object.fromEntries(TARGETS.map(t => [t, 'UNKNOWN']));
    next.worker_error = reason;
    render(next);
    $('stamp').textContent = `마지막 완료 라운드 ${fmt(next.checked_at)} · 조회 불가, 결과 무효`;
    banner('bad', reason + ' — 현재 판정은 UNKNOWN이며 이력은 마지막 조회값입니다.');
    $('liveDot').className = 'live bad'; $('liveText').textContent = '결과 무효';
  } else {
    banner('bad', reason);
  }
  draftInfo();
}

function accept(next) {
  lastSuccess = performance.now(); unavailable = false; render(next);
  if (!statsLoaded && location.hash === '#history') { statsLoaded = true; $('statsRefresh').click(); }
}

async function refresh() {
  if (!canAccess() || refreshing || busy || authPending) return;
  refreshing = true;
  const seq = epoch;
  try {
    const next = await api('state');
    if (!busy && seq === epoch) { accept(next); if (accessMode === 'admin') msg('connectionMsg', '연결됨', 'ok'); }
  } catch (e) {
    if (seq === epoch) unavailableState('조회 실패: ' + e.message);
  } finally { refreshing = false; }
}

function expire() {
  if (state && !unavailable && (performance.now() - lastSuccess > 60000 || (state.checked_at && Date.now() - Date.parse(state.checked_at) > 60000))) {
    unavailableState('검사 결과 유효기간(60초) 초과');
  }
}

// ---------------------------------------------------------------------------
// 렌더링
// ---------------------------------------------------------------------------

function render(s) {
  const first = !state;
  state = s;
  if (first) checks();
  renderStatus(s);
  renderOverview(s);
  renderMatrix(s);
  renderApps(s);
  renderPolicies(s);
  renderHistory(s);
  actual();
  markChanged();
  accessControls();
}

function renderStatus(s) {
  $('stamp').textContent = `마지막 검사 ${fmt(s.checked_at)} · ${s.pending ? '변경 후 재검사 중' : s.fresh ? '최신' : '오래된 결과'} · 라운드 ${s.round_id?.slice(0, 8) || '—'}`;
  const dot = $('liveDot');
  if (s.worker_error) { dot.className = 'live bad'; $('liveText').textContent = 'Worker 오류'; }
  else if (s.pending || !s.fresh) { dot.className = 'live warn'; $('liveText').textContent = s.pending ? '재검사 중' : '오래된 결과'; }
  else { dot.className = 'live ok'; $('liveText').textContent = '실시간 검사 중 · 4초 갱신'; }
  if (s.worker_error) banner('bad', 'Worker 오류: ' + s.worker_error);
  else if (s.pending) banner('warn', '설정 변경 후 재검사 중입니다. 다음 검사 라운드가 끝나기 전까지 기존 결과는 UNKNOWN으로 표시됩니다.');
  else if (!s.fresh) banner('warn', '마지막 검사 결과가 60초 이상 지났습니다. 판정은 UNKNOWN으로 처리됩니다.');
  else banner('');
}

function renderOverview(s) {
  const rows = s.rows || [], total = rows.length;
  const c = { PASS: 0, FAIL: 0, UNKNOWN: 0 };
  rows.forEach(r => { c[r.verdict] = (c[r.verdict] || 0) + 1; });
  $('pass').textContent = c.PASS; $('fail').textContent = c.FAIL; $('unknown').textContent = c.UNKNOWN;
  $('passBar').style.width = pct(c.PASS, total) + '%';
  $('failBar').style.width = pct(c.FAIL, total) + '%';
  $('unknownBar').style.width = pct(c.UNKNOWN, total) + '%';
  $('passSub').textContent = `전체 ${total}개 경로 중 ${pct(c.PASS, total)}% 일치`;
  $('open').textContent = unavailable ? '—' : (s.open_count ?? '—');
  navCount(unavailable ? 0 : s.open_count || 0);

  $('donut').innerHTML = donut([
    { label: 'PASS', value: c.PASS, color: COLORS.PASS },
    { label: 'FAIL', value: c.FAIL, color: COLORS.FAIL },
    { label: 'UNKNOWN', value: c.UNKNOWN, color: COLORS.UNKNOWN },
  ], '경로');

  $('services').innerHTML = TARGETS.map(t => {
    const v = (s.services || {})[t] || 'UNKNOWN';
    return `<div class="svc" style="--c:${COLORS[v]}"><div class="svc-top"><b>${esc(t)}</b>${badge(v)}</div><small>${esc(TARGET_INFO[t])}</small></div>`;
  }).join('');

  const open = (s.incidents || []).filter(i => !i.closed_at).slice(0, 6);
  $('openList').innerHTML = open.length ? open.map(i => `<div class="list-row">
      <div class="main-text"><b>${esc(i.app)} → ${esc(i.target)}</b><small>${esc(KINDS[i.kind] || i.kind)} · ${esc(fmt(i.opened))} 발생</small></div>
      <div class="side">${profileTag(i.profile)}${badge('OPEN')}</div></div>`).join('')
    : '<p class="empty ok">진행 중인 사건이 없습니다.</p>';

  const apps = s.apps || [];
  $('appList').innerHTML = apps.length ? apps.map(a => {
    const st = appStatus(a);
    return `<div class="list-row"><div class="main-text"><b>${esc(a.app)}</b><small>${esc(a.image || '—')} · ${esc(a.pod || 'Pod 없음')}</small></div>
      <div class="side">${profileTag(a.profile)}${badge(st[0], st[1])}</div></div>`;
  }).join('') : '<p class="empty">배포된 앱이 없습니다.</p>';
}

function navCount(n) {
  const a = document.querySelector('.nav[data-page="history"]');
  let b = a.querySelector('.count');
  if (!n) { b?.remove(); return; }
  if (!b) { b = document.createElement('span'); b.className = 'count'; a.append(b); }
  b.textContent = n;
}

function donut(items, centerLabel) {
  const total = items.reduce((s, i) => s + i.value, 0);
  const r = 56, c = 2 * Math.PI * r, gap = items.filter(i => i.value).length > 1 ? 3 : 0;
  let offset = 0;
  const arcs = items.filter(i => i.value > 0).map(i => {
    const len = (i.value / (total || 1)) * c;
    const arc = `<circle r="${r}" cx="70" cy="70" fill="none" stroke="${i.color}" stroke-width="16"
      stroke-dasharray="${Math.max(len - gap, 0.1)} ${c}" stroke-dashoffset="${-offset}" transform="rotate(-90 70 70)">
      <title>${esc(i.label)}: ${i.value} (${pct(i.value, total)}%)</title></circle>`;
    offset += len;
    return arc;
  }).join('');
  const legend = items.map(i => `<li><span class="dot" style="background:${i.color}"></span>
    <span class="label">${esc(i.label)}</span><span class="n">${i.value}<span class="pct">${pct(i.value, total)}%</span></span></li>`).join('');
  return `<div class="donut-chart"><svg viewBox="0 0 140 140" width="140" height="140">
      <circle r="${r}" cx="70" cy="70" fill="none" stroke="#1b2029" stroke-width="16"/>${arcs}</svg>
      <div class="center"><span class="center-value">${total}</span><span class="center-label">${esc(centerLabel)}</span></div></div><ul class="legend">${legend}</ul>`;
}

function appStatus(a) {
  if (a.ready) return ['Ready', 'Ready'];
  if (a.replicas === 0) return ['Stopped', 'Stopped'];
  if (a.rollout_pending) return ['Pending', 'Rollout 중'];
  return ['Not Ready', 'Not Ready'];
}

function renderMatrix(s) {
  const apps = s.apps || [];
  $('matrixCaption').textContent = `앱 ${apps.length}개 × 업무 서비스 ${TARGETS.length}개 = ${apps.length * TARGETS.length}개 경로`;
  const head = `<thead><tr><th>앱 / 프로파일</th>${TARGETS.map(t => `<th>${esc(t)}<span class="th-sub">${esc(TARGET_INFO[t].split(' · ')[0])}</span></th>`).join('')}</tr></thead>`;
  const body = apps.length ? apps.map(a => `<tr><td class="app-cell"><b>${esc(a.app)}</b>${profileTag(a.profile)}</td>${TARGETS.map(t => {
    const r = (s.rows || []).find(x => x.app === a.app && x.target === t);
    const v = r?.verdict || 'UNKNOWN';
    return `<td><button type="button" class="cell" style="--c:${COLORS[v]}" data-app="${esc(a.app)}" data-target="${esc(t)}"
      title="${esc(BASIS[r?.basis] || r?.basis || '결과 없음')}"><span class="exp ${r?.expected === 'ALLOW' ? 'allow' : ''}">${esc(r?.expected || '—')}</span><span class="v">${esc(v)}</span></button></td>`;
  }).join('')}</tr>`).join('') : `<tr><td class="empty" colspan="${TARGETS.length + 1}">검사 결과가 없습니다.</td></tr>`;
  $('matrixTable').innerHTML = head + `<tbody>${body}</tbody>`;

  const stale = s.pending || !s.fresh;
  table('probes', ['앱', 'Pod', 'Pod IP', 'Probe 응답', 'Control 기준 경로', '결과 유효성'], apps.map(a => [
    `<b>${esc(a.app)}</b>`, `<span class="mono">${esc(a.pod || '—')}</span>`, `<span class="mono">${esc(a.ip || '—')}</span>`,
    stale ? badge('UNKNOWN') : a.probe_ok ? badge('OK') : a.rollout_pending ? badge('Pending', '재배포 중') : badge('FAIL', '미수집'),
    stale || a.baseline_ok == null ? '<span class="none">—</span>' : a.baseline_ok ? badge('OK') : badge('FAIL'),
    stale ? badge('UNKNOWN') : badge('PASS', '최신'),
  ]), '배포된 앱이 없습니다.');
}

function renderApps(s) {
  const apps = s.apps || [];
  options('probeApp', apps.filter(a => a.app !== 'reference').map(a => a.app));
  table('apps', ['앱', '프로파일', '이미지', '상태', 'Pod', '관리'], apps.map(a => {
    const st = appStatus(a);
    let manage = '<span class="none">기준 앱 · 변경 불가</span>';
    if (a.app !== 'reference') {
      const sel = profileDrafts[a.app] || a.profile;
      manage = `<div class="actions-cell"><select class="input" data-draft="${esc(a.app)}">${PROFILES.map(p =>
        `<option value="${p}"${p === sel ? ' selected' : ''}>${p}</option>`).join('')}</select>
        <button type="button" class="btn sm action" data-act="profile" data-app="${esc(a.app)}">권한 변경</button>
        <button type="button" class="btn sm" data-act="preview" data-app="${esc(a.app)}">응답 확인</button>
        <button type="button" class="btn sm danger action" data-act="delete" data-app="${esc(a.app)}">삭제</button></div>`;
    }
    return [`<b>${esc(a.app)}</b>`, profileTag(a.profile), `<span class="mono">${esc(a.image || '—')}</span>`, badge(st[0], st[1]),
      `<span class="mono pod" title="${esc(a.pod || '')}">${esc(a.pod || '—')}</span>`, manage];
  }), '배포된 앱이 없습니다.');
  profileHint();
}

function profileHint() {
  const p = $('profile').value, allowed = state?.policies?.[p] || DEFAULT_POLICIES[p] || [];
  $('profileHint').innerHTML = `<b>${esc(p)}</b> 프로파일의 기대 허용 대상: ${codes(allowed)}`;
}

function renderPolicies(s) {
  const entries = Object.entries(s.policies || {});
  table('policies', ['프로파일', '기대 허용 대상', '선언된 대상', '명세 비교'], entries.map(([p, allowed]) => {
    const a = (s.actual_policies || {})[p], declared = a?.declared_targets;
    let declaredHtml = '<span class="none">대기</span>';
    if (declared) {
      declaredHtml = declared.map(t => `<span class="code ${allowed.includes(t) ? '' : 'add'}">${esc(t)}</span>`).join('')
        + allowed.filter(t => !declared.includes(t)).map(t => `<span class="code miss">${esc(t)}</span>`).join('')
        || '<span class="none">없음</span>';
    }
    const cmp = s.pending ? badge('UNKNOWN', '재검사 중') : a?.matches_expected_manifest ? badge('PASS', '일치') : badge('FAIL', '불일치 / 미수집');
    return [profileTag(p), codes(allowed), declaredHtml, cmp];
  }), '정책 정보가 없습니다.');
}

function renderHistory(s) {
  const status = i => !i.closed_at ? 'OPEN' : i.recovered ? 'RECOVERED' : 'CLOSED';
  const list = (s.incidents || []).filter(i => incidentFilter === 'ALL' || status(i) === incidentFilter);
  table('incidents', ['상태', '앱', '프로파일', '대상', '종류', '발생', '복구 / 종료'], list.map(i => [
    badge(status(i)), `<b>${esc(i.app)}</b>`, profileTag(i.profile), esc(i.target), esc(KINDS[i.kind] || i.kind),
    timeCell(i.opened), i.closed_at ? `${timeCell(i.closed_at)} <span class="code">${esc(i.closed_reason)}</span>` : '<span class="none">—</span>',
  ]), incidentFilter === 'ALL' ? '기록된 사건이 없습니다.' : `${incidentFilter} 사건이 없습니다.`);

  table('audit', ['시각', '동작', '내용'], (s.audit || []).map(i => {
    const [label, color] = ACTIONS[i.action] || [i.action, '#8b93a7'];
    return [timeCell(i.at), `<span class="tag" style="--c:${color}">${esc(label)}</span>`, `<span class="wrap">${auditDetail(i.detail)}</span>`];
  }), '관리 요청 이력이 없습니다.');
}

function auditDetail(d) {
  if (!d || typeof d !== 'object') return esc(d);
  return Object.entries(d).map(([k, v]) => `<span class="code">${esc(k)}: ${esc(Array.isArray(v) ? v.join(', ') || '없음' : v)}</span>`).join('');
}

// ---------------------------------------------------------------------------
// 정책 초안
// ---------------------------------------------------------------------------

function checks() {
  const div = $('checks');
  if (!state) { div.innerHTML = ''; return; }
  draftRevision = state.config_revision;
  const p = $('editProfile').value, allowed = state.policies?.[p] || [];
  div.innerHTML = TARGETS.map(t => `<label class="toggle"><input type="checkbox" value="${esc(t)}"${allowed.includes(t) ? ' checked' : ''}>
    <span class="sw"></span><span class="t"><b>${esc(t)}</b><small>${esc(TARGET_INFO[t])}</small></span></label>`).join('');
  actual(); markChanged(); draftInfo();
}

function markChanged() {
  const allowed = state?.policies?.[$('editProfile').value] || [];
  $('checks').querySelectorAll('input').forEach(c => c.closest('.toggle').classList.toggle('changed', c.checked !== allowed.includes(c.value)));
}

function draftInfo() {
  const changed = draftRevision !== null && state?.config_revision !== draftRevision;
  $('draftInfo').textContent = changed ? '설정이 바뀌었습니다. 최신 정책을 다시 불러오세요.'
    : draftRevision === null ? '' : `초안 revision ${draftRevision}`;
  $('draftInfo').style.color = changed ? 'var(--unknown)' : '';
  $('save').disabled = busy || !canAccess() || unavailable || draftRevision === null || changed;
}

function actual() {
  const p = $('editProfile').value, a = state?.actual_policies?.[p];
  if (!a) { $('actual').innerHTML = '<p class="empty">검사 결과 대기 중</p>'; return; }
  const note = state.pending || !state.fresh ? '<span class="hint">마지막 관측값</span>' : '';
  $('actual').innerHTML = `
    <div class="kv"><span>프로파일</span><div>${profileTag(p)} ${note}</div></div>
    <div class="kv"><span>Generation</span><div class="mono">${esc(a.generation ?? '없음')}</div></div>
    <div class="kv"><span>기대 명세</span><div>${a.matches_expected_manifest ? badge('PASS', '일치') : badge('FAIL', '불일치')}</div></div>
    <div class="kv"><span>선언된 대상</span><div>${codes(a.declared_targets)}</div></div>`;
}

// ---------------------------------------------------------------------------
// 관리 요청
// ---------------------------------------------------------------------------

async function action(id, path, body) {
  if (busy || !canAccess()) return;
  busy = true; epoch++;
  unavailableState('관리 요청 처리 중');
  document.querySelectorAll('.action').forEach(b => { b.disabled = true; });
  msg(id, '요청 처리 중…', 'busy');
  try {
    const r = await api(path, body);
    const text = r.message || '요청 완료. 다음 검사 라운드를 확인하세요.';
    msg(id, text, 'ok'); toast(text, 'ok');
    try { accept(await api('state')); if (path === 'policy' || path === 'repair') checks(); }
    catch (e) { unavailableState('요청 완료 후 상태 조회 실패: ' + e.message); }
  } catch (e) { msg(id, e.message, 'error'); toast(e.message, 'error'); }
  finally { busy = false; accessControls(); refresh(); }
}

function showDetail(title, html, data) {
  $('detailTitle').textContent = title;
  $('detailSummary').innerHTML = html || '';
  $('detailBody').textContent = typeof data === 'string' ? data : JSON.stringify(data, null, 2);
  $('detail').querySelector('details').open = !html;
  $('detail').showModal();
}

function cellDetail(app, target) {
  const r = (state?.rows || []).find(x => x.app === app && x.target === target) || { verdict: 'UNKNOWN' };
  const o = r.observed || {};
  const yn = v => v === true ? '<span class="badge" style="--c:#22d3ee">예</span>' : v === false ? '<span class="badge" style="--c:#8b93a7">아니오</span>' : '<span class="none">—</span>';
  // TCP 연결은 기대 정책과 맞으면 초록, 어긋나면 빨강으로 표시합니다(DENY인데 연결되면 위반).
  const tcp = v => v == null ? '<span class="none">—</span>'
    : badge(v === (r.expected === 'ALLOW') ? 'PASS' : 'FAIL', v ? '연결됨' : '연결 안 됨');
  const ev = (label, value) => `<div><small>${label}</small><b>${value}</b></div>`;
  const html = `<div class="verdict-line">기대 <span class="code">${esc(r.expected || '—')}</span> 판정 ${badge(r.verdict)}
      <span>${esc(BASIS[r.basis] || r.basis || '')}</span></div>
    <div class="evidence">
      ${ev('DNS', yn(o.dns_ok))}${ev('TCP 연결', tcp(o.tcp_connected))}${ev('HTTP 상태', esc(o.http_status ?? '—'))}
      ${ev('서비스 식별', yn(o.identity_ok))}${ev('Control 경로', yn(o.control_ok))}${ev('검사 시간', o.response_ms != null ? esc(o.response_ms) + ' ms' : '—')}
      ${ev('기준 TCP (전)', yn(o.reference_before_tcp))}${ev('기준 TCP (후)', yn(o.reference_after_tcp))}${ev('해석 IP', `<span class="mono">${esc(o.resolved_ip || '—')}</span>`)}
    </div>
    <div class="verdict-line">검사 시각 ${esc(fmt(o.checked_at))}${o.error ? ` · 오류 <span class="code">${esc(o.error)}</span>` : ''}</div>`;
  showDetail(`${app} → ${target}`, html, r);
}

// ---------------------------------------------------------------------------
// 페이지 이동 · 이벤트
// ---------------------------------------------------------------------------

function route() {
  const page = PAGES[location.hash.slice(1)] ? location.hash.slice(1) : 'overview';
  if (page === 'history' && !statsLoaded && canAccess()) { statsLoaded = true; $('statsRefresh').click(); }
  document.querySelectorAll('.page').forEach(p => { p.hidden = p.dataset.page !== page; });
  document.querySelectorAll('.nav').forEach(a => a.classList.toggle('active', a.dataset.page === page));
  $('eyebrow').textContent = PAGES[page][0];
  $('title').textContent = PAGES[page][1];
  document.title = `${PAGES[page][1]} · ReleaseGuard`;
}

function bind() {
  for (const id of ['profile', 'editProfile', 'faultProfile']) options(id, PROFILES, 'development');
  options('faultTarget', TARGETS, 'customer-db');
  options('serviceTarget', TARGETS, 'customer-api');
  profileHint();

  $('connect').onclick = connectAdmin;
  $('token').onkeydown = e => { if (e.key === 'Enter') connectAdmin(); };
  $('disconnect').onclick = disconnectAdmin;
  $('refreshBtn').onclick = () => refresh();
  $('detailClose').onclick = () => $('detail').close();
  $('profile').onchange = profileHint;

  $('deploy').onclick = async () => {
    const name = $('app').value.trim();
    if (!APP_NAME.test(name) || name === 'reference') { msg('appsMsg', '앱 이름은 소문자로 시작하는 1~30자 DNS 이름이어야 합니다 (reference 제외).', 'error'); return; }
    if (await ask('앱 배포', `${name} 앱을 ${$('profile').value} 프로파일, ${$('image').value} 이미지로 배포할까요?`)) {
      action('appsMsg', 'deploy', { name, profile: $('profile').value, image: $('image').value });
    }
  };
  $('apps').addEventListener('change', e => { const s = e.target.closest('[data-draft]'); if (s) profileDrafts[s.dataset.draft] = s.value; });
  $('apps').addEventListener('click', async e => {
    const b = e.target.closest('button[data-act]'); if (!b) return;
    const name = b.dataset.app, a = (state?.apps || []).find(x => x.app === name);
    if (b.dataset.act === 'profile') {
      const to = $('apps').querySelector(`[data-draft="${CSS.escape(name)}"]`).value;
      if (to === a?.profile) { msg('appsMsg', '이미 사용 중인 프로파일입니다.', 'error'); return; }
      if (await ask('권한 변경', `${name}: ${a?.profile} → ${to}\n새 Pod가 rollout됩니다.`)) {
        delete profileDrafts[name]; action('appsMsg', 'profile', { name, profile: to });
      }
    } else if (b.dataset.act === 'preview') {
      try { const r = await api('app-preview?name=' + encodeURIComponent(name)); showDetail(`${name} 실제 HTTP 응답`, `<div class="verdict-line">HTTP ${badge(r.status === 200 ? 'PASS' : 'FAIL', r.status)}</div>`, r.body ?? r); }
      catch (err) { msg('appsMsg', err.message, 'error'); }
    } else if (b.dataset.act === 'delete') {
      if (await ask('앱 삭제', `${name} 앱의 Deployment와 Service를 삭제합니다.\n남은 사건은 APP_REMOVED로 종료됩니다.`, true)) action('appsMsg', 'delete', { name });
    }
  });

  $('matrixTable').addEventListener('click', e => { const c = e.target.closest('.cell'); if (c) cellDetail(c.dataset.app, c.dataset.target); });

  $('editProfile').onchange = checks;
  $('checks').addEventListener('change', markChanged);
  $('reloadPolicy').onclick = async () => {
    if (busy) return;
    const seq = ++epoch;
    try { const next = await api('state'); if (seq !== epoch || busy) return; accept(next); checks(); msg('policyMsg', '최신 기대 정책을 불러왔습니다.', 'ok'); }
    catch (e) { unavailableState('조회 실패: ' + e.message); msg('policyMsg', e.message, 'error'); }
  };
  $('save').onclick = async () => {
    const p = $('editProfile').value, allowed = [...$('checks').querySelectorAll('input:checked')].map(x => x.value);
    if (await ask('정식 정책 적용', `${p} 프로파일의 기대 허용 대상을 다음으로 바꿉니다.\n${allowed.join(', ') || '(없음)'}`)) {
      action('policyMsg', 'policy', { profile: p, base_revision: draftRevision, allowed });
    }
  };
  $('repair').onclick = () => action('policyMsg', 'repair', { profile: $('editProfile').value });
  $('spec').onclick = () => showDetail('NetworkPolicy · ' + $('editProfile').value, '', state?.actual_policies?.[$('editProfile').value] || {});

  $('fault').onclick = async () => {
    const body = { profile: $('faultProfile').value, target: $('faultTarget').value, how: $('how').value };
    if (await ask('정책 오류 주입', `${body.profile} 프로파일의 ${body.target} 경로를 ${body.how === 'open' ? '엽니다 (금지 경로 열기)' : '막습니다 (허용 경로 막기)'}.`, true)) action('faultMsg', 'fault', body);
  };
  $('faultRepair').onclick = () => action('faultMsg', 'repair', { profile: $('faultProfile').value });
  $('serviceRun').onclick = () => action('serviceMsg', 'scenario', { mode: $('serviceMode').value, target: $('serviceTarget').value });
  $('probeRun').onclick = () => {
    if (!$('probeApp').value) { msg('probeMsg', '중단할 앱이 없습니다.', 'error'); return; }
    action('probeMsg', 'scenario', { mode: $('probeMode').value, name: $('probeApp').value });
  };

  $('incidentFilter').addEventListener('click', e => {
    const b = e.target.closest('button'); if (!b) return;
    incidentFilter = b.dataset.v;
    $('incidentFilter').querySelectorAll('button').forEach(x => x.classList.toggle('on', x === b));
    if (state) renderHistory(state);
  });
  $('statsRefresh').onclick = async () => {
    try {
      const rows = await api('service_stats');
      table('stats', ['서비스', 'UP', 'DOWN', 'UNKNOWN', '가용률', '평균 전체 검사 시간 (TCP 성공 표본)'], rows.map(r => {
        const v = r.availability_pct, color = v == null ? COLORS.UNKNOWN : v >= 99 ? COLORS.PASS : v >= 90 ? COLORS.UNKNOWN : COLORS.FAIL;
        return [`<b>${esc(r.target)}</b>`, esc(r.up_samples), esc(r.down_samples), esc(r.unknown_samples),
          `<div class="meter" style="--c:${color}"><div class="bar"><span style="width:${v ?? 0}%"></span></div><b>${v == null ? '—' : esc(v) + '%'}</b></div>`,
          r.avg_response_ms == null ? '<span class="none">—</span>' : esc(r.avg_response_ms) + ' ms'];
      }), '최근 24시간 표본이 없습니다.');
      msg('statsMsg', '통계 조회 완료 · ' + new Date().toLocaleString('ko-KR', { hour12: false }), 'ok');
    } catch (e) { msg('statsMsg', e.message, 'error'); }
  };

  window.addEventListener('hashchange', route);
  route();
  accessControls();
  initializeAccess();
  setInterval(refresh, 4000);
  setInterval(expire, 1000);
}

document.addEventListener('DOMContentLoaded', bind);
