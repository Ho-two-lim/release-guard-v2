// ReleaseGuard 대시보드
// PostgREST(/api)에서 판정·검사 결과·이력을 받아 화면에 표시합니다.
// 판정과 통계는 Backend와 DB가 계산하며, 이 화면은 받은 값을 그대로 보여 줍니다.

const app = document.getElementById('app');
const REFRESH_MS = 10000;
// 개발용 가짜 데이터: 주소의 ?mock=0|s2|e2b|e4, 또는 미리보기 페이지가 정한 window.PREVIEW_MOCK
const mockScenario = () => new URLSearchParams(location.search).get('mock') || window.PREVIEW_MOCK;

// ---------------------------------------------------------------------------
// 고정 설정: 출발점과 대상(테스트베드 배치는 고정이므로 화면 설정으로 둡니다)
// ---------------------------------------------------------------------------

const ORIGINS = [
  { id: 'internal', name: 'Internal', desc: '신뢰 영역', short: 'I' },
  { id: 'tenant', name: 'Tenant', desc: '다른 팀 영역', short: 'T' },
  { id: 'edge_direct', name: 'Edge-Direct', desc: '비인가 외부', short: 'D' },
  { id: 'edge_office', name: 'Edge-Office', desc: '사무실(EC2 Proxy)', short: 'O' },
];
const TARGETS = [
  { id: 'public-web', name: '공개 웹 서비스', ns: 'team4-rg-public', proto: 'HTTP', zone: 'Public' },
  { id: 'customer-api', name: '고객정보 API', ns: 'team4-rg-private', proto: 'HTTP', zone: 'Private · Route 없음' },
  { id: 'document-service', name: '문서 관리 서비스', ns: 'team4-rg-private', proto: 'HTTP', zone: 'Private · IP 제한' },
  { id: 'customer-db', name: '고객정보 DB', ns: 'team4-rg-restricted', proto: 'TCP', zone: 'Restricted · TCP' },
];
const ORIGIN = Object.fromEntries(ORIGINS.map(o => [o.id, o]));
const TARGET = Object.fromEntries(TARGETS.map(t => [t.id, t]));
const isEdge = origin => origin.startsWith('edge');
const excluded = (origin, target) => isEdge(origin) && TARGET[target].proto === 'TCP'; // TCP는 외부 검사 안 함

const COLORS = {
  PASS: '#22c55e', FAIL: '#f43f5e', UNKNOWN: '#f59e0b', EXCLUDED: '#5d6578',
  OPEN: '#f43f5e', RECOVERED: '#22c55e',
  accent: '#6366f1', info: '#22d3ee',
};
const ORIGIN_COLORS = { internal: '#6366f1', tenant: '#a855f7', edge_direct: '#f43f5e', edge_office: '#38bdf8' };
const CATEGORY = {
  external: { label: '외부 노출', color: '#f43f5e', rank: 0 },
  tenant: { label: '테넌트 격리', color: '#a855f7', rank: 1 },
  availability: { label: '가용성 장애', color: '#f59e0b', rank: 2 },
};
const ICON_PATHS = {
  route: 'M7 7h13l-3-3M17 17H4l3 3',
  pass: 'M20 6 9 17l-5-5',
  fail: 'M18 6 6 18M6 6l12 12',
  unknown: 'M9.1 9a3 3 0 0 1 5.8 1c0 2-3 3-3 3M12 17h.01',
  alert: 'M12 9v4m0 4h.01M10.3 3.9 2.4 18a2 2 0 0 0 1.7 3h15.8a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z',
  info: 'M12 16v-4m0-4h.01M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0Z',
  check: 'M20 6 9 17l-5-5',
};

// 경로별 확인할 곳과 복구 방법. 리소스 이름은 테스트베드 담당과 맞춰 수정합니다.
const HINTS = {
  'customer-api': {
    tenant: ['team4-rg-private의 NetworkPolicy customer-api-ingress가 Monitoring Zone만 허용하는지 확인', 'oc -n team4-rg-private apply -f demo/policy-restore.yaml'],
    edge: ['고객정보 API는 Route가 없어야 정상. Route customer-api와 NetworkPolicy customer-api-ingress를 함께 확인', '정책을 먼저 되돌린 뒤 oc -n team4-rg-private delete route customer-api'],
  },
  'document-service': {
    tenant: ['team4-rg-private의 NetworkPolicy document-service-ingress 확인', 'oc -n team4-rg-private apply -f demo/policy-restore.yaml'],
    edge: ['Route document-service의 ip_allowlist 주석(EC2 Proxy IP만 허용)이 남아 있는지 확인', 'oc -n team4-rg-private apply -f demo/doc-route-restore.yaml'],
  },
  'customer-db': {
    tenant: ['team4-rg-restricted의 NetworkPolicy customer-db-ingress가 Monitoring Zone만 허용하는지 확인', 'oc -n team4-rg-restricted apply -f demo/db-policy-restore.yaml'],
  },
};

// ---------------------------------------------------------------------------
// 공통
// ---------------------------------------------------------------------------

async function api(path) {
  const sc = mockScenario();
  if (sc && window.MOCK_API) return window.MOCK_API(path, sc);
  const res = await fetch('api/' + path, { headers: { Accept: 'application/json' } });
  if (!res.ok) throw new Error(`API ${path.split('?')[0]} → HTTP ${res.status}`);
  return res.json();
}

function esc(value) {
  return String(value ?? '-').replace(/[&<>"']/g, c => (
    { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

const pct = (n, total) => (total ? Math.round((n / total) * 100) : 0);
const time = iso => (iso ? new Date(iso).toTimeString().slice(0, 8) : '–'); // HH:MM:SS
const pathNo = (origin, target) => 'path-' + String(
  TARGETS.findIndex(t => t.id === target) * ORIGINS.length + ORIGINS.findIndex(o => o.id === origin) + 1).padStart(2, '0');
const pathHref = (origin, target) => `#path/${origin}/${target}`;

function duration(sec) {
  if (sec == null) return '진행 중';
  const m = Math.floor(sec / 60), s = Math.round(sec % 60);
  return m ? `${m}분 ${s}초` : `${s}초`;
}

function icon(name, size = 18) {
  return `<svg viewBox="0 0 24 24" width="${size}" height="${size}" aria-hidden="true"><path fill="none"
    stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" d="${ICON_PATHS[name]}"/></svg>`;
}

function badge(text, color) {
  return `<span class="badge" style="--c:${color || COLORS[text] || '#8b93a7'}">${esc(text)}</span>`;
}

function tag(text, color) {
  return `<span class="tag" style="--c:${color}">${esc(text)}</span>`;
}

// FAIL은 기대값에 따라 의미가 다릅니다: Deny인데 접근됨 = 비인가 접근 가능, Allow인데 실패 = 접근 이상
function verdictLabel(row) {
  if (!row) return '검사 제외';
  if (row.verdict !== 'FAIL') return row.verdict;
  return row.expected === 'deny' ? 'FAIL · 비인가 접근 가능' : 'FAIL · 접근 이상';
}

function categoryOf(origin, expected) {
  if (expected === 'allow') return 'availability';
  return isEdge(origin) ? 'external' : 'tenant';
}

const categoryTag = key => tag(CATEGORY[key].label, CATEGORY[key].color);
const originTag = id => tag(ORIGIN[id]?.name || id, ORIGIN_COLORS[id] || '#8b93a7');

function kpi({ label, value, sub, color, iconName, ratio, valueColor }) {
  const bar = ratio === undefined ? '' : `<div class="kpi-bar"><span style="width:${ratio}%"></span></div>`;
  return `<section class="card span-3 kpi" style="--c:${color}">
    <div class="kpi-top"><span class="kpi-icon">${icon(iconName)}</span>${esc(label)}</div>
    <div class="kpi-value"${valueColor ? ` style="color:${valueColor}"` : ''}>${value}</div>${bar}<div class="kpi-sub">${esc(sub)}</div></section>`;
}

function donutCard(title, caption, items, centerLabel, span = 'span-4') {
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
    <span class="label">${esc(i.label)}</span><span class="n">${i.value}<small>${pct(i.value, total)}%</small></span></li>`).join('');
  return `<section class="card ${span}"><div class="card-head"><div><h2>${esc(title)}</h2><p>${esc(caption)}</p></div></div>
    <div class="donut"><div class="donut-chart"><svg viewBox="0 0 140 140" width="140" height="140" role="img" aria-label="${esc(title)}">
      <circle r="${r}" cx="70" cy="70" fill="none" stroke="#1b2029" stroke-width="16"/>${arcs}</svg>
      <div class="center"><b>${total}</b><small>${esc(centerLabel)}</small></div></div>
    <ul class="legend">${legend}</ul></div></section>`;
}

function card(title, caption, body, span = '', extraHead = '') {
  return `<section class="card ${span}"><div class="card-head"><div><h2>${esc(title)}</h2>${caption ? `<p>${esc(caption)}</p>` : ''}</div>${extraHead}</div>${body}</section>`;
}

function setHeader(page, eyebrow, title) {
  document.querySelectorAll('.nav').forEach(t => t.classList.toggle('active', t.dataset.page === page));
  document.getElementById('eyebrow').textContent = eyebrow;
  document.getElementById('title').textContent = title;
}

// path_status 배열을 "출발점|대상" 키로 찾을 수 있게 바꿉니다.
const indexPaths = rows => Object.fromEntries(rows.map(r => [`${r.origin}|${r.target}`, r]));

// 화면 필터와 선택 상태(10초 갱신에도 유지)
const view = { verdict: '전체', origin: '전체', mode: '목록', query: '', sortKey: null, asc: true, history: '전체', selTarget: null };

function segment(name, options) {
  return `<div class="segment" role="group" data-filter="${name}">${options.map(o =>
    `<button type="button" class="${view[name] === o ? 'on' : ''}" aria-pressed="${view[name] === o}" data-value="${o}">${o}</button>`).join('')}</div>`;
}

function bindSegments(onChange) {
  document.querySelectorAll('.segment').forEach(seg => seg.addEventListener('click', e => {
    const btn = e.target.closest('button');
    if (!btn) return;
    view[seg.dataset.filter] = btn.dataset.value;
    seg.querySelectorAll('button').forEach(b => {
      b.classList.toggle('on', b === btn);
      b.setAttribute('aria-pressed', b === btn);
    });
    onChange(seg.dataset.filter);
  }));
}

const guideCard = () => `<section class="card"><div class="card-head"><div><h2>판정과 위반 종류 안내</h2>
  <p>기대 접근 정책(Git)과 출발점별 실제 요청 결과를 비교합니다.</p></div></div>
  <div class="guide-row"><span class="guide-label">판정</span><div class="guide">
    <div>${badge('PASS')}기대와 일치</div>
    <div>${badge('FAIL')}비인가 접근 가능 또는 접근 이상</div>
    <div>${badge('UNKNOWN')}판정 보류(차단 정상이 아님)</div>
  </div></div>
  <div class="guide-row"><span class="guide-label">위반 종류</span><div class="guide">
    <div>${categoryTag('external')}Edge 경로 위반, 가장 위험</div>
    <div>${categoryTag('tenant')}Tenant 경로 위반</div>
    <div>${categoryTag('availability')}Allow 경로 접근 실패</div>
  </div></div></section>`;

// ---------------------------------------------------------------------------
// 1페이지: 개요
// ---------------------------------------------------------------------------

async function renderOverview() {
  const [paths, [summary], byOrigin, services, probes, open] = await Promise.all([
    api('path_status'), api('verdict_summary'), api('verdict_by_origin'), api('service_stats'),
    api('probe_status'), api('incidents?state=eq.OPEN&order=opened_at.desc'),
  ]);
  setHeader('overview', 'Overview', '접근 정책 현황');
  const s = summary || { total: 0, pass: 0, fail: 0, unknown: 0 };
  const byIdx = indexPaths(paths);
  const sumOf = ids => byOrigin.filter(o => ids.includes(o.origin)).reduce((n, o) => n + o.total, 0);

  // 경고 배너: 외부 노출 위반, Probe·Proxy 이상
  const alerts = [];
  const exposed = [...new Set(paths.filter(p => p.verdict === 'FAIL' && p.expected === 'deny' && isEdge(p.origin)).map(p => p.target))];
  if (exposed.length) {
    alerts.push(`<div class="alert danger" role="status">${icon('alert')}<span><b>${esc(exposed.map(t => TARGET[t]?.name || t).join(', '))}이(가) 클러스터 외부에서 접근 가능합니다</b>
      Route 노출과 NetworkPolicy 완화가 겹쳤는지 확인하세요. 정책을 먼저 되돌린 뒤 Route를 정리합니다.</span></div>`);
  }
  probes.filter(p => !p.fresh || p.baseline_ok === false).forEach(p => {
    const why = !p.fresh ? `마지막 검사가 ${p.age_sec}초 전으로 신선도 기준을 넘었습니다` : '기준 경로(공개 웹) 검사가 실패했습니다';
    alerts.push(`<div class="alert warn" role="status">${icon('alert')}<span><b>${esc(ORIGIN[p.probe]?.name || p.probe)} 결과를 UNKNOWN으로 표시 중</b>
      ${why}. ${p.probe === 'edge_office' ? '사무실 접근 장애가 아니라 EC2 Proxy 이상일 수 있습니다.' : 'Probe 상태를 확인하세요.'}</span></div>`);
  });

  const openCards = open.length ? open.map(i => {
    const cat = i.kind === 'availability' ? 'availability' : categoryOf(i.origin, 'deny');
    return `<a class="viol-card" style="--c:${CATEGORY[cat].color}" href="${pathHref(i.origin, i.target)}">
      <span class="viol-top">${categoryTag(cat)}<span class="mono">${time(i.opened_at)} 발생</span></span>
      <b>${esc(ORIGIN[i.origin]?.name)} → ${esc(TARGET[i.target]?.name || i.target)}</b>
      <span class="muted">${esc(i.basis || '')}</span></a>`;
  }).join('') : '<p class="empty-box">열린 위반이나 장애가 없습니다.</p>';

  const originBars = byOrigin.map(o => {
    const tone = o.fail ? COLORS.FAIL : (o.unknown ? COLORS.UNKNOWN : COLORS.PASS);
    const label = o.fail ? `FAIL ${o.fail} / ${o.total}` : (o.unknown ? `UNKNOWN ${o.unknown} / ${o.total}` : `PASS ${o.pass} / ${o.total}`);
    return `<div class="bar-row"><div class="bar-label"><span><b>${esc(ORIGIN[o.origin]?.name || o.origin)}</b> <small>${esc(ORIGIN[o.origin]?.desc || '')}</small></span>
      <span style="color:${tone}">${label}</span></div>
      <div class="stack"><span style="flex:${o.pass};background:${COLORS.PASS}"></span><span style="flex:${o.fail};background:${COLORS.FAIL}"></span><span style="flex:${o.unknown};background:${COLORS.UNKNOWN}"></span></div></div>`;
  }).join('');

  const serviceRows = services.map(v => `<div class="svc-row"><span class="dot-live" style="--c:${v.availability_24h >= 99 ? COLORS.PASS : COLORS.UNKNOWN}"></span>
    <span class="svc-name">${esc(TARGET[v.target]?.name || v.target)}<small>${esc(TARGET[v.target]?.proto || '')} · ${esc(TARGET[v.target]?.zone.split(' ')[0] || '')}</small></span>
    <span class="mono">${esc(v.availability_24h)}%</span><span class="mono muted">${esc(v.avg_response_ms)}ms</span></div>`).join('');

  if (!view.selTarget || !TARGET[view.selTarget]) {
    view.selTarget = (paths.find(p => p.verdict === 'FAIL') || paths.find(p => p.verdict === 'UNKNOWN') || { target: 'customer-api' }).target;
  }
  const edgeOffice = probes.find(p => p.probe === 'edge_office');
  const proxyDown = edgeOffice && (!edgeOffice.fresh || edgeOffice.baseline_ok === false);

  app.innerHTML = [
    ...alerts,
    kpi({ label: '검사 경로', value: s.total, sub: `내부 ${sumOf(['internal', 'tenant'])} · 외부 ${sumOf(['edge_direct', 'edge_office'])} · 출발점 4곳`, color: COLORS.accent, iconName: 'route', ratio: 100 }),
    kpi({ label: 'PASS', value: s.pass, sub: `통과율 ${pct(s.pass, s.total)}%`, color: COLORS.PASS, iconName: 'pass', ratio: pct(s.pass, s.total) }),
    kpi({ label: 'FAIL', value: s.fail, sub: open.length ? `열린 위반·장애 ${open.length}건` : '열린 위반 없음', color: COLORS.FAIL, iconName: 'fail', ratio: pct(s.fail, s.total), valueColor: s.fail ? COLORS.FAIL : '' }),
    kpi({ label: 'UNKNOWN', value: s.unknown, sub: s.unknown ? 'Probe·Proxy 이상으로 판정 보류' : '판정 보류 없음', color: COLORS.UNKNOWN, iconName: 'unknown', ratio: pct(s.unknown, s.total), valueColor: s.unknown ? COLORS.UNKNOWN : '' }),
    `<div class="notice">${icon('info', 16)}<span>판정은 출발점별 실제 요청 결과를 Git의 기대 접근 정책과 비교한 것입니다.
      UNKNOWN은 Probe나 Proxy 상태 때문에 판정을 보류한 것으로, 차단 정상을 뜻하지 않습니다.</span></div>`,
    card('열린 위반 · 장애', `${open.length}건`, `<div class="viol-list">${openCards}</div>`, '', '<a class="link" href="#history">전체 이력 보기 →</a>'),
    donutCard('판정 분포', `검사 경로 ${s.total}개 기준`, [
      { label: 'PASS', value: s.pass, color: COLORS.PASS },
      { label: 'FAIL', value: s.fail, color: COLORS.FAIL },
      { label: 'UNKNOWN', value: s.unknown, color: COLORS.UNKNOWN }], '경로'),
    card('출발점별 판정', '테넌트 격리와 외부 노출을 나눠 봅니다', `<div class="bars">${originBars}</div>`, 'span-4'),
    card('서비스 가용성', 'Internal Probe 기준 · 24시간', `<div class="svc-list">${serviceRows}</div>`, 'span-4'),
    card('테스트베드 구성도', '배치는 고정, 판정 색과 배지만 DB 값으로 갱신 · 대상을 누르면 오른쪽에 요약',
      `<div class="topo-wrap"><div class="topo">${topology(byIdx, proxyDown)}</div>
        <aside class="status-panel" id="target-panel">${targetPanel(byIdx, view.selTarget)}</aside></div>`, '',
      `<div class="chips">${['PASS', 'FAIL', 'UNKNOWN', 'EXCLUDED'].map(k =>
        `<span class="chip"><i style="--c:${COLORS[k]}"></i>${k === 'EXCLUDED' ? '검사 제외' : k}</span>`).join('')}</div>`),
  ].join('');

  document.querySelectorAll('.topo [data-target]').forEach(el => {
    const pick = () => {
      view.selTarget = el.dataset.target;
      document.getElementById('target-panel').innerHTML = targetPanel(byIdx, view.selTarget);
      document.querySelectorAll('.topo [data-target]').forEach(n => n.classList.toggle('selected', n === el));
    };
    el.addEventListener('click', pick);
    el.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); pick(); } });
  });
}

// 구성도: 배치는 고정 좌표, 색은 path_status 판정
// 대상 순서는 라우터 연결선과 맞춘 것입니다(공개 웹·문서 관리는 Route, 고객정보 API는 Route 없음).
const TOPO_ORDER = ['public-web', 'document-service', 'customer-api', 'customer-db'];
function topology(byIdx, proxyDown) {
  const color = (o, t) => (excluded(o, t) ? COLORS.EXCLUDED : COLORS[byIdx[`${o}|${t}`]?.verdict] || COLORS.EXCLUDED);
  const apiExposed = ['edge_direct', 'edge_office'].some(o => byIdx[`${o}|customer-api`]?.verdict === 'FAIL');
  const line = (d, stroke = '#5b6478', dash = '') =>
    `<path d="${d}" fill="none" stroke="${stroke}" stroke-width="1.8" ${dash ? `stroke-dasharray="${dash}"` : ''} marker-end="url(#arrow)"/>`;
  const box = (x, y, w, h, title, sub, opts = {}) => `<g ${opts.attrs || ''}>
    <rect class="tile" x="${x}" y="${y}" width="${w}" height="${h}" rx="10" fill="${opts.fill || '#161a22'}" stroke="${opts.stroke || '#2e3542'}" stroke-width="${opts.sw || 1}"/>
    <text x="${x + w / 2}" y="${y + h / 2 - 4}" text-anchor="middle" font-size="13.5" font-weight="600" fill="#e6e8ee">${esc(title)}</text>
    <text x="${x + w / 2}" y="${y + h / 2 + 15}" text-anchor="middle" font-size="11.5" fill="${opts.subColor || '#8b93a7'}">${esc(sub)}</text></g>`;

  const targetNode = (t, y) => {
    const row = ORIGINS.map(o => byIdx[`${o.id}|${t.id}`]);
    const worst = row.some(r => r?.verdict === 'FAIL') ? COLORS.FAIL : (row.some(r => r?.verdict === 'UNKNOWN') ? COLORS.UNKNOWN : '#2e3542');
    const dots = ORIGINS.map((o, i) => `<text x="${544 + i * 46}" y="${y + 53}" font-size="11.5" fill="#8b93a7">${o.short}</text>
      <circle cx="${562 + i * 46}" cy="${y + 49}" r="5" fill="${color(o.id, t.id)}"/>`).join('');
    return `<g class="tnode${view.selTarget === t.id ? ' selected' : ''}" data-target="${t.id}" tabindex="0" role="button" aria-label="${esc(t.name)} 요약 보기">
      <rect class="tile" x="528" y="${y}" width="208" height="72" rx="10" fill="#161a22" stroke="${worst}" stroke-width="${worst === '#2e3542' ? 1 : 1.6}"/>
      <text x="544" y="${y + 26}" font-size="13.5" font-weight="600" fill="#e6e8ee">${esc(t.name)}<tspan font-size="11" font-weight="400" fill="#8b93a7"> ${esc(t.zone.split(' · ')[0])}</tspan></text>
      ${dots}</g>`;
  };

  return `<svg viewBox="0 0 1000 464" role="img" aria-label="테스트베드 구성도" font-family="Pretendard, 'Segoe UI', sans-serif">
    <defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M0,0 L10,5 L0,10 z" fill="context-stroke"/></marker></defs>
    <rect x="24" y="24" width="200" height="416" rx="12" fill="none" stroke="#3a404c" stroke-dasharray="6 5"/>
    <rect x="256" y="24" width="720" height="416" rx="12" fill="rgba(99,102,241,0.05)" stroke="#3a3f7a" stroke-dasharray="6 5"/>
    <text x="40" y="48" font-size="12" fill="#8b93a7">클러스터 외부</text>
    <text x="272" y="48" font-size="12" fill="#a5b4fc">ROSA 공유 클러스터</text>
    ${line('M200 136H232V216H294')}
    ${line('M200 312H232V248H294', proxyDown ? COLORS.UNKNOWN : '#5b6478', proxyDown ? '4 4' : '')}
    <path d="M456 232H496M496 92V232" fill="none" stroke="#5b6478" stroke-width="1.8"/>
    ${line('M496 92H526')}${line('M496 188H526')}
    <path d="M496 232V284" fill="none" stroke="${apiExposed ? COLORS.FAIL : '#4a505c'}" stroke-width="1.8" ${apiExposed ? '' : 'stroke-dasharray="4 4"'}/>
    ${line('M496 284H526', apiExposed ? COLORS.FAIL : '#4a505c', apiExposed ? '' : '4 4')}
    ${box(48, 104, 152, 64, 'Edge-Direct', '비인가 외부 출발지')}
    ${box(48, 280, 152, 64, 'EC2 Proxy', proxyDown ? '응답 없음 · Edge-Office' : '사무실 · Edge-Office',
      proxyDown ? { stroke: COLORS.UNKNOWN, subColor: COLORS.UNKNOWN } : {})}
    ${box(296, 184, 160, 96, 'OpenShift 라우터', '공개 Route 입구')}
    ${TOPO_ORDER.map((id, i) => targetNode(TARGET[id], 56 + i * 96)).join('')}
    ${box(784, 104, 168, 72, 'Internal Probe', 'Monitoring · Edge 포함', { fill: '#1a1d33', stroke: '#3a3f7a', subColor: '#a5b4fc' })}
    ${box(784, 248, 168, 72, 'Tenant Probe', 'Tenant Zone', { fill: '#1a1d33', stroke: '#3a3f7a', subColor: '#a5b4fc' })}
  </svg>`;
}

function targetPanel(byIdx, targetId) {
  const t = TARGET[targetId];
  const rows = ORIGINS.map(o => ({ o, r: byIdx[`${o.id}|${t.id}`] }));
  const fail = rows.filter(x => x.r?.verdict === 'FAIL').length;
  const pass = rows.filter(x => x.r?.verdict === 'PASS').length;
  const worst = rows.find(x => x.r?.verdict === 'FAIL') || rows.find(x => x.r?.verdict === 'UNKNOWN') || rows[1];
  return `<div class="pop-head"><b>${esc(t.name)}</b><span class="mono">${esc(t.ns)}</span></div>
    <div class="pop-nums"><div><small>FAIL</small><strong style="color:${COLORS.FAIL}">${fail}</strong></div>
      <div><small>PASS</small><strong style="color:${COLORS.PASS}">${pass}</strong></div></div>
    <ul class="pop-list">${rows.map(({ o, r }) => `<li><span>${esc(o.name)}</span>
      <b style="color:${r ? COLORS[r.verdict] : COLORS.EXCLUDED}">${esc(r ? r.verdict : '검사 제외')}</b></li>`).join('')}</ul>
    ${worst.r ? `<a class="link" href="${pathHref(worst.o.id, t.id)}">경로 상세 보기 →</a>` : ''}`;
}

// ---------------------------------------------------------------------------
// 2페이지: 접근 경로(목록 · 매트릭스)
// ---------------------------------------------------------------------------

const PATH_COLUMNS = [
  { key: 'no', label: '경로 번호' }, { key: 'origin', label: '출발점' }, { key: 'target', label: '대상' },
  { key: 'expected', label: '기대' }, { key: 'verdict', label: '판정' }, { key: 'basis', label: '근거' },
  { key: 'judged_at', label: '판정 시각' },
];
const VERDICT_RANK = { FAIL: 0, UNKNOWN: 1, PASS: 2, '검사 제외': 3 };

async function renderPaths() {
  const [paths, [summary], open] = await Promise.all([
    api('path_status'), api('verdict_summary'), api('incidents?state=eq.OPEN'),
  ]);
  setHeader('paths', 'Access Paths', '접근 경로');
  const s = summary || { total: 0, fail: 0, unknown: 0 };
  const byIdx = indexPaths(paths);
  const policyOpen = open.filter(i => i.kind !== 'availability');
  const ext = policyOpen.filter(i => isEdge(i.origin)).length;

  // 모든 출발점 × 대상 조합(외부 TCP는 검사 제외로 표시)
  const all = [];
  TARGETS.forEach(t => ORIGINS.forEach(o => {
    const r = byIdx[`${o.id}|${t.id}`];
    all.push({
      no: pathNo(o.id, t.id), origin: o.id, target: t.id, row: r,
      expected: r ? (r.expected === 'allow' ? 'Allow' : 'Deny') : '–',
      verdict: r ? r.verdict : '검사 제외', basis: r ? r.basis : 'TCP는 외부 경로 검사 안 함', judged_at: r?.judged_at,
    });
  }));

  app.innerHTML = [
    kpi({ label: '검사 경로', value: s.total, sub: `검사 제외 ${all.length - paths.length}`, color: COLORS.accent, iconName: 'route' }),
    kpi({ label: 'FAIL', value: s.fail, sub: '비인가 접근 가능 또는 접근 이상', color: COLORS.FAIL, iconName: 'fail', valueColor: s.fail ? COLORS.FAIL : '' }),
    kpi({ label: 'UNKNOWN', value: s.unknown, sub: 'Probe·Proxy 이상으로 판정 보류', color: COLORS.UNKNOWN, iconName: 'unknown', valueColor: s.unknown ? COLORS.UNKNOWN : '' }),
    kpi({ label: '열린 정책 위반', value: policyOpen.length, sub: policyOpen.length ? `외부 노출 ${ext} · 테넌트 격리 ${policyOpen.length - ext}` : '열린 위반 없음', color: '#a855f7', iconName: 'alert' }),
    guideCard(),
    `<section class="card"><div class="card-head"><div><h2>경로 목록</h2><p id="count"></p></div>
      <div class="toolbar">
        <label class="sr" for="search">경로 검색</label>
        <input class="search" id="search" type="search" placeholder="대상, 출발점, 경로 번호 검색" value="${esc(view.query)}">
        ${segment('verdict', ['전체', 'PASS', 'FAIL', 'UNKNOWN'])}
        ${segment('origin', ['전체', ...ORIGINS.map(o => o.name)])}
        ${segment('mode', ['목록', '매트릭스'])}
      </div></div>
      <div id="path-body"></div></section>`,
  ].join('');

  const fill = () => {
    const q = view.query.trim().toLowerCase();
    const rows = all.filter(r =>
      (view.verdict === '전체' || r.verdict === view.verdict)
      && (view.origin === '전체' || ORIGIN[r.origin].name === view.origin)
      && (!q || [r.no, ORIGIN[r.origin].name, TARGET[r.target].name, r.target].some(v => String(v).toLowerCase().includes(q))));
    document.getElementById('count').textContent = view.mode === '목록'
      ? `${rows.length}건 표시 · 행을 누르면 상세보기` : '출발점 × 대상 · 칸을 누르면 상세보기';
    document.getElementById('path-body').innerHTML = view.mode === '목록' ? pathTable(rows) : pathMatrix(byIdx);
    const table = document.querySelector('#path-body table');
    if (!table) return;
    table.querySelectorAll('th').forEach(th => th.addEventListener('click', () => {
      view.asc = view.sortKey === th.dataset.key ? !view.asc : true;
      view.sortKey = th.dataset.key;
      fill();
    }));
    table.querySelector('tbody').addEventListener('click', e => {
      const tr = e.target.closest('tr[data-href]');
      if (tr) location.hash = tr.dataset.href;
    });
  };
  bindSegments(fill);
  document.getElementById('search').addEventListener('input', e => { view.query = e.target.value; fill(); });
  fill();
}

function pathTable(rows) {
  const key = r => (view.sortKey === 'origin' ? ORIGIN[r.origin].name : view.sortKey === 'target' ? TARGET[r.target].name : r[view.sortKey]);
  rows = [...rows].sort((a, b) => (view.sortKey
    ? String(key(a) ?? '').localeCompare(String(key(b) ?? ''), 'ko', { numeric: true }) * (view.asc ? 1 : -1)
    : VERDICT_RANK[a.verdict] - VERDICT_RANK[b.verdict]));
  const body = rows.length ? rows.map(r => `
    <tr ${r.row ? `data-href="${pathHref(r.origin, r.target)}" tabindex="0"` : 'class="muted-row"'}>
      <td class="id">${r.no}</td>
      <td>${originTag(r.origin)}</td>
      <td class="target">${esc(TARGET[r.target].name)}<small class="sub mono">${esc(TARGET[r.target].ns)}</small></td>
      <td>${esc(r.expected)}</td>
      <td>${badge(r.verdict === '검사 제외' ? '검사 제외' : r.verdict, r.verdict === '검사 제외' ? COLORS.EXCLUDED : undefined)}</td>
      <td class="basis">${esc(r.basis)}</td>
      <td class="id">${time(r.judged_at)}</td>
    </tr>`).join('') : `<tr><td colspan="${PATH_COLUMNS.length}" class="empty">조건에 맞는 경로가 없습니다.</td></tr>`;
  return `<div class="table-wrap"><table><thead><tr>${PATH_COLUMNS.map(c =>
    `<th data-key="${c.key}">${c.label}<span class="arrow">${c.key === view.sortKey ? (view.asc ? '↑' : '↓') : ''}</span></th>`).join('')}</tr></thead>
    <tbody>${body}</tbody></table></div>`;
}

function pathMatrix(byIdx) {
  const head = `<div class="mx-row mx-head"><div>대상</div>${ORIGINS.map(o => `<div><b>${esc(o.name)}</b><small>${esc(o.desc)}</small></div>`).join('')}</div>`;
  const rows = TARGETS.map(t => `<div class="mx-row"><div class="mx-target"><b>${esc(t.name)}</b><small class="mono">${esc(t.ns)}</small></div>
    ${ORIGINS.map(o => {
      const r = byIdx[`${o.id}|${t.id}`];
      if (!r) return `<div class="cell" style="--c:${COLORS.EXCLUDED}"><b>검사 제외</b><small>TCP는 외부 검사 안 함</small></div>`;
      return `<a class="cell" style="--c:${COLORS[r.verdict]}" href="${pathHref(o.id, t.id)}"><b>${esc(r.verdict)}</b><small>${esc(r.basis)}</small></a>`;
    }).join('')}</div>`).join('');
  return `<div class="matrix-wrap"><div class="matrix">${head}${rows}</div></div>`;
}

// ---------------------------------------------------------------------------
// 경로 상세
// ---------------------------------------------------------------------------

async function renderDetail(origin, target) {
  if (!ORIGIN[origin] || !TARGET[target]) {
    setHeader('paths', 'Path Detail', '경로 상세보기');
    app.innerHTML = `<p class="error">알 수 없는 경로입니다: ${esc(origin)} → ${esc(target)}</p>`;
    return;
  }
  const q = `origin=eq.${origin}&target=eq.${target}`;
  const [[row], [internal], [probe], checks, history] = await Promise.all([
    api(`path_status?${q}`), api(`path_status?origin=eq.internal&target=eq.${target}`),
    api(`probe_status?probe=eq.${origin}`),
    api(`check_results?probe=eq.${origin}&target=eq.${target}&order=checked_at.desc&limit=10`),
    api(`incidents?${q}&order=opened_at.desc&limit=10`),
  ]);
  setHeader('paths', 'Path Detail', '경로 상세보기');
  const o = ORIGIN[origin], t = TARGET[target];
  if (!row) {
    app.innerHTML = `<p class="error">${esc(o.name)} → ${esc(t.name)} 경로의 판정이 없습니다(검사 제외이거나 아직 검사 전).</p>`;
    return;
  }
  const cat = categoryOf(origin, row.expected);
  const latest = checks[0];
  const actual = latest ? (latest.success ? `접근 성공 · ${latest.status_code ?? 'TCP'}` : `접근 실패 · ${latest.failure_type || '오류'}`) : '검사 결과 없음';

  const impact = {
    PASS: '기대 접근 정책과 일치합니다.',
    UNKNOWN: 'Probe나 Proxy 상태 때문에 판정을 보류했습니다. 차단 정상으로 보지 않습니다.',
    FAIL: {
      external: `클러스터 밖 출발지에서 ${t.name}에 접근할 수 있습니다. 가장 위험한 위반입니다.`,
      tenant: `같은 클러스터를 쓰는 다른 팀 영역에서 ${t.name}에 접근할 수 있습니다. 서비스 가용성은 정상일 수 있어 상태 카드만으로는 드러나지 않습니다.`,
      availability: `허용된 출발지(${o.name})에서 ${t.name}에 접근하지 못합니다.`,
    }[cat],
  }[row.verdict];

  // 판정 조건 표시(판정은 Backend가 했으며, 여기서는 그 근거 데이터를 보여 줍니다)
  const cond = (ok, text) => `<li class="${ok ? 'ok' : 'no'}">${icon(ok ? 'check' : 'fail', 14)}${esc(text)}</li>`;
  const conds = [
    cond(probe?.fresh, `${o.name} Probe 신선도 ${probe ? probe.age_sec + '초 전' : '정보 없음'} (기준 90초)`),
    cond(probe?.baseline_ok, '기준 경로(공개 웹) 같은 주기 성공'),
  ];
  if (row.expected === 'deny') {
    conds.push(cond(internal?.verdict === 'PASS', 'Internal Probe 같은 대상 접근 성공'));
    conds.push(cond(latest?.failure_type !== 'dns', '대상 주소 DNS 해석 성공'));
  }

  const hint = (HINTS[target] || {})[isEdge(origin) ? 'edge' : 'tenant'];
  const fix = row.verdict === 'PASS' ? '<p class="muted">조치할 것이 없습니다.</p>'
    : cat === 'availability' || !hint
      ? `<ol class="steps"><li>대상 Deployment 상태와 이미지 태그, Service·Endpoint를 확인합니다.</li>
         <li>${isEdge(origin) ? 'Route와 EC2 Proxy 상태도 함께 확인합니다.' : 'NetworkPolicy가 Monitoring Zone을 허용하는지 확인합니다.'}</li>
         <li>정상 응답이 다시 들어오면 PASS로 바뀌고 이력이 RECOVERED로 닫힙니다.</li></ol>`
      : `<ol class="steps"><li>${esc(hint[0])}.</li><li>되돌리기: <code>${esc(hint[1])}</code></li>
         <li>${o.name} 접근이 실패하고 판정 조건이 충족되면 PASS로 바뀌며 위반 이력이 RECOVERED로 닫힙니다.</li></ol>`;

  const section = (title, body, color, span = '') => `<section class="card section ${span}" style="--c:${color}">
    <h3><i></i>${title}</h3><div class="content">${body}</div></section>`;

  app.innerHTML = [
    `<section class="card detail-head">
      <a class="back" href="#paths">← 접근 경로</a>
      <h2>${esc(o.name)} → ${esc(t.name)}</h2>
      <div class="meta">${badge(verdictLabel(row), COLORS[row.verdict])}${row.verdict === 'FAIL' ? categoryTag(cat) : ''}
        <span>경로 번호 <b class="mono">${pathNo(origin, target)}</b></span>
        <span>출발점 <b>${esc(o.name)}</b> ${esc(o.desc)}</span>
        <span>대상 <b>${esc(target)}</b> <span class="mono">${esc(t.ns)} · ${esc(t.proto)}</span></span></div></section>`,
    section('판정 근거', `<p>${esc(row.basis)}</p><div class="facts">
      <div><small>기대</small><b>${row.expected === 'allow' ? 'Allow' : 'Deny'}</b></div>
      <div><small>최근 실제 결과</small><b style="color:${latest?.success && row.expected === 'deny' ? COLORS.FAIL : 'inherit'}">${esc(actual)}</b></div>
      <div><small>판정 시각</small><b class="mono">${time(row.judged_at)}</b></div></div>`, COLORS[row.verdict], 'span-6'),
    section('영향과 판정 조건', `<p>${esc(impact)}</p><ul class="conds">${conds.join('')}</ul>`, CATEGORY[cat].color, 'span-6'),
    section('확인할 곳과 복구', fix, COLORS.PASS),
    `<section class="card span-8"><div class="card-head"><div><h2>최근 검사 결과</h2>
      <p>check_results · ${esc(o.name)} → ${esc(target)} · 10초 주기</p></div></div>
      <div class="table-wrap flat"><table><thead><tr><th>검사 시각</th><th>접근 결과</th><th>응답 코드</th><th>응답 시간</th><th>실패 유형</th></tr></thead>
      <tbody>${checks.length ? checks.map(c => `<tr class="static">
        <td class="id">${time(c.checked_at)}</td>
        <td style="color:${c.success ? (row.expected === 'deny' ? COLORS.FAIL : COLORS.PASS) : 'var(--muted)'}">${c.success ? '접근 성공' : '접근 실패'}</td>
        <td class="id">${esc(c.status_code ?? '–')}</td><td class="id">${c.response_ms != null ? c.response_ms + 'ms' : '–'}</td>
        <td class="muted">${esc(c.failure_type || '–')}</td></tr>`).join('') : '<tr><td colspan="5" class="empty">검사 결과가 없습니다.</td></tr>'}</tbody></table></div></section>`,
    `<section class="card span-4"><div class="card-head"><div><h2>이 경로의 이력</h2><p>incidents</p></div></div>
      <div class="hist-list">${history.length ? history.map(h => `<div class="hist-item" style="--c:${COLORS[h.state]}">
        <div>${badge(h.state)}<span class="mono muted">${h.state === 'OPEN' ? '진행 중' : duration(h.duration_sec)}</span></div>
        <span class="mono">${time(h.opened_at)} → ${h.recovered_at ? time(h.recovered_at) : '–'}</span></div>`).join('')
        : '<p class="muted">이력이 없습니다.</p>'}</div></section>`,
  ].join('');
}

// ---------------------------------------------------------------------------
// 3페이지: 이력 · 상태
// ---------------------------------------------------------------------------

async function renderHistory() {
  const since = new Date(Date.now() - 60 * 60 * 1000).toISOString();
  const [incidents, services, probes, series] = await Promise.all([
    api('incidents?order=opened_at.desc&limit=100'), api('service_stats'), api('probe_status'),
    api(`check_results?probe=eq.internal&checked_at=gte.${since}&select=target,response_ms,checked_at&order=checked_at.asc`),
  ]);
  setHeader('history', 'History & Status', '이력 · 상태');

  const spark = target => {
    const pts = series.filter(p => p.target === target && p.response_ms != null);
    if (pts.length < 2) return '<p class="muted small">그래프를 그릴 검사 결과가 부족합니다.</p>';
    const max = Math.max(2000, ...pts.map(p => p.response_ms)) * 1.1;
    const t0 = new Date(pts[0].checked_at).getTime(), t1 = new Date(pts[pts.length - 1].checked_at).getTime();
    const xy = pts.map(p => `${(((new Date(p.checked_at).getTime() - t0) / ((t1 - t0) || 1)) * 200).toFixed(1)},${(44 - (p.response_ms / max) * 40).toFixed(1)}`).join(' ');
    const ty = (44 - (2000 / max) * 40).toFixed(1);
    return `<svg class="spark" viewBox="0 0 200 44" preserveAspectRatio="none" role="img" aria-label="${esc(TARGET[target]?.name)} 응답 시간 추이">
      <line x1="0" y1="${ty}" x2="200" y2="${ty}" stroke="#5a3a44" stroke-dasharray="3 3" vector-effect="non-scaling-stroke"/>
      <polyline points="${xy}" fill="none" stroke="${COLORS.accent}" stroke-width="1.6" vector-effect="non-scaling-stroke"/></svg>`;
  };

  app.innerHTML = [
    `<section class="card"><div class="card-head"><div><h2>장애 · 위반 이력</h2>
      <p>incidents · 발생과 복구 시각, 지속 시간 · 측정 기록표의 탐지 시각 근거</p></div>
      <div class="toolbar">${segment('history', ['전체', 'OPEN', 'RECOVERED'])}</div></div>
      <div id="hist-body"></div></section>`,
    `<div class="section-title"><h2>서비스 응답 시간</h2><p>Internal Probe 기준 · 최근 1시간 · 점선은 정상 기준 2초</p></div>`,
    ...services.map(v => `<section class="card span-3 svc-card"><div class="svc-head"><b>${esc(TARGET[v.target]?.name || v.target)}</b>
      ${badge(v.availability_24h >= 99 ? '정상' : '주의', v.availability_24h >= 99 ? COLORS.PASS : COLORS.UNKNOWN)}</div>
      <small class="muted">${esc(TARGET[v.target]?.proto || '')} · ${esc(TARGET[v.target]?.zone.split(' ')[0] || '')}</small>
      <div class="facts compact"><div><small>가용률 24h</small><b class="mono">${esc(v.availability_24h)}%</b></div>
      <div><small>평균 응답</small><b class="mono">${esc(v.avg_response_ms)}ms</b></div></div>${spark(v.target)}</section>`),
    `<div class="section-title"><h2>Probe · Proxy 상태</h2><p>신선도 기준 90초 · 넘거나 기준 경로가 실패하면 그 출발점의 판정은 UNKNOWN</p></div>`,
    ...probes.map(p => {
      const bad = !p.fresh || p.baseline_ok === false;
      const c = bad ? COLORS.UNKNOWN : COLORS.PASS;
      const label = !p.fresh ? '신선도 초과' : (p.baseline_ok === false ? (p.probe === 'edge_office' ? 'Proxy 이상' : '기준 경로 실패') : '정상');
      return `<section class="card span-3 probe-card" style="--c:${c}"><div class="svc-head"><b>${esc(ORIGIN[p.probe]?.name || p.probe)}</b>${badge(label, c)}</div>
        <small class="muted">${esc(ORIGIN[p.probe]?.desc || '')}</small>
        <div class="age"><span>마지막 검사</span><b class="mono">${esc(p.age_sec)}초 전</b></div>
        <div class="kpi-bar"><span style="width:${Math.min(100, (p.age_sec / 90) * 100)}%"></span></div>
        <small class="muted">${p.baseline_ok === false ? '기준 경로(공개 웹) 실패 · 판정 UNKNOWN' : '기준 경로 정상'}</small></section>`;
    }),
  ].join('');

  const fill = () => {
    const rows = incidents.filter(i => view.history === '전체' || i.state === view.history);
    document.getElementById('hist-body').innerHTML = `<div class="table-wrap"><table><thead><tr>
      <th>종류</th><th>경로</th><th>상태</th><th>발생 → 복구</th><th>지속 시간</th></tr></thead><tbody>${rows.length ? rows.map(i => {
        const cat = i.kind === 'availability' ? 'availability' : categoryOf(i.origin, 'deny');
        return `<tr data-href="${pathHref(i.origin, i.target)}" tabindex="0"><td>${categoryTag(cat)}</td>
          <td class="title">${esc(ORIGIN[i.origin]?.name || i.origin)} → ${esc(TARGET[i.target]?.name || i.target)}</td>
          <td>${badge(i.state)}</td><td class="id">${time(i.opened_at)} → ${i.recovered_at ? time(i.recovered_at) : '–'}</td>
          <td class="id">${i.state === 'OPEN' ? '진행 중' : duration(i.duration_sec)}</td></tr>`;
      }).join('') : '<tr><td colspan="5" class="empty">이력이 없습니다.</td></tr>'}</tbody></table></div>`;
    document.querySelector('#hist-body tbody').addEventListener('click', e => {
      const tr = e.target.closest('tr[data-href]');
      if (tr) location.hash = tr.dataset.href;
    });
  };
  bindSegments(fill);
  fill();
}

// ---------------------------------------------------------------------------
// 사이드바 Probe 요약
// ---------------------------------------------------------------------------

async function renderProbeSummary() {
  const probes = await api('probe_status');
  const ok = probes.filter(p => p.fresh && p.baseline_ok !== false).length;
  const box = document.getElementById('probe-summary');
  box.querySelector('.live').style.background = ok === probes.length ? 'var(--pass)' : 'var(--unknown)';
  box.querySelector('strong').textContent = `Probe · Proxy ${ok}/${probes.length} 정상`;
}

// ---------------------------------------------------------------------------
// 라우팅과 10초 자동 갱신
// #overview, #paths, #path/<origin>/<target>, #history
// ---------------------------------------------------------------------------

let busy = false, lastOk = null;

function setStale(on, err) {
  const box = document.getElementById('stale');
  app.classList.toggle('is-stale', on);
  box.hidden = !on;
  if (on) {
    const ago = lastOk ? Math.round((Date.now() - lastOk) / 1000) : null;
    box.innerHTML = `${icon('alert', 16)}<span><b>데이터 지연</b> 마지막 성공 ${lastOk ? time(lastOk) + ` (${ago}초 전)` : '없음'}.
      화면의 판정이 최신이 아닐 수 있습니다. ${esc(err?.message || '')}</span>`;
  }
}

async function route(opts = {}) {
  if (busy) return;
  busy = true;
  const hash = decodeURIComponent(location.hash.slice(1)) || 'overview';
  // 자동 갱신 때 입력 중인 검색창과 표 스크롤을 유지합니다.
  const focusId = document.activeElement?.id;
  const caret = document.activeElement?.selectionStart;
  const tableScroll = document.querySelector('.table-wrap')?.scrollTop;
  if (!opts.auto) app.innerHTML = '<p class="loading">불러오는 중...</p>';
  try {
    if (hash.startsWith('path/')) {
      const [, origin, target] = hash.split('/');
      await renderDetail(origin, target);
    } else if (hash === 'paths') await renderPaths();
    else if (hash === 'history') await renderHistory();
    else await renderOverview();
    await renderProbeSummary();
    lastOk = new Date();
    setStale(false);
    document.getElementById('updated').textContent = `마지막 갱신 ${time(lastOk)} · 10초마다 자동`;
    if (opts.auto) {
      if (focusId && document.getElementById(focusId)) {
        const el = document.getElementById(focusId);
        el.focus();
        if (caret != null && el.setSelectionRange) el.setSelectionRange(caret, caret);
      }
      const wrap = document.querySelector('.table-wrap');
      if (wrap && tableScroll) wrap.scrollTop = tableScroll;
    }
  } catch (e) {
    // 자동 갱신이 실패하면 이전 화면을 지우지 않고, 최신이 아니라는 표시를 붙입니다.
    if (lastOk) setStale(true, e);
    else app.innerHTML = `<p class="error">데이터를 불러오지 못했습니다: ${esc(e.message)}</p>`;
  } finally {
    busy = false;
    if (!opts.auto) window.scrollTo(0, 0);
  }
}

// 표의 행은 키보드 Enter로도 상세로 이동합니다.
app.addEventListener('keydown', e => {
  const tr = e.key === 'Enter' && e.target.closest ? e.target.closest('tr[data-href]') : null;
  if (tr) location.hash = tr.dataset.href;
});
document.getElementById('refresh').addEventListener('click', () => route({ auto: true }));
window.addEventListener('hashchange', () => route());
window.addEventListener('rg-reload', () => route({ auto: true })); // 미리보기의 시나리오 전환용
setInterval(() => { if (!document.hidden) route({ auto: true }); }, REFRESH_MS);
route();
