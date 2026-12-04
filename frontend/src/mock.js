// 개발용 가짜 데이터(Backend API 준비 전 화면 확인용)
// 사용법: index.html?mock=0 (정상) | ?mock=s2 (Tenant 위반) | ?mock=e2b (외부 노출) | ?mock=e4 (Proxy 중단)
// &offline=30 을 붙이면 30초 뒤부터 API 실패를 흉내 내 "데이터 지연" 표시를 확인할 수 있습니다.
// 응답 형식은 API 명세 초안(../API-draft.md)과 같습니다. 운영 배포에서는 nginx가 이 파일을 내보내지 않습니다.
(function () {
  const params = new URLSearchParams(location.search);
  const offlineAfter = Number(params.get('offline') || 0) * 1000;
  const loadedAt = Date.now();

  const ORIGINS = ['internal', 'tenant', 'edge_direct', 'edge_office'];
  const TARGETS = ['public-web', 'customer-api', 'document-service', 'customer-db'];
  const EXPECTED = {
    'public-web': ['allow', 'allow', 'allow', 'allow'],
    'customer-api': ['allow', 'deny', 'deny', 'deny'],
    'document-service': ['allow', 'deny', 'deny', 'allow'],
    'customer-db': ['allow', 'deny', null, null],
  };
  const KEYWORD_OK = { allow: '200 OK, 키워드 확인', deny: null };
  const BASE_DENY = {
    tenant: 'timeout · 네 조건 충족',
    edge_direct: { 'customer-api': 'Route 미도달(503) · 네 조건 충족', 'document-service': 'IP 제한으로 차단 · 네 조건 충족' },
    edge_office: { 'customer-api': 'Route 미도달(503) · 네 조건 충족' },
  };

  const iso = ms => new Date(ms).toISOString();
  const ago = sec => iso(Date.now() - sec * 1000);

  function build(sc) {
    const breach = new Set();
    if (sc === 's2') breach.add('tenant|customer-api');
    if (sc === 'e2b') ['tenant', 'edge_direct', 'edge_office'].forEach(o => breach.add(`${o}|customer-api`));
    const proxyDown = sc === 'e4';

    const path_status = [];
    TARGETS.forEach(t => ORIGINS.forEach((o, i) => {
      const expected = EXPECTED[t][i];
      if (!expected) return;
      let verdict = 'PASS';
      let basis = expected === 'allow' ? (t === 'customer-db' ? 'TCP 연결 성공' : KEYWORD_OK.allow)
        : (o === 'tenant' ? BASE_DENY.tenant : BASE_DENY[o][t]);
      let judged = 4;
      if (breach.has(`${o}|${t}`)) {
        verdict = 'FAIL';
        basis = `${o === 'tenant' ? 'Tenant Probe' : o === 'edge_direct' ? '클러스터 출구 IP 요청' : 'EC2 Proxy 경유 요청'}이 HTTP 200과 본문 키워드 ${t}를 받음. 기대 Deny`;
        judged = o === 'tenant' ? 38 : 32;
      }
      if (proxyDown && o === 'edge_office') {
        verdict = 'UNKNOWN';
        basis = 'EC2 Proxy 기준 경로(공개 웹) 실패로 판정 보류';
      }
      path_status.push({ origin: o, target: t, expected, verdict, basis, judged_at: ago(judged) });
    }));

    const count = rows => ({
      total: rows.length,
      pass: rows.filter(r => r.verdict === 'PASS').length,
      fail: rows.filter(r => r.verdict === 'FAIL').length,
      unknown: rows.filter(r => r.verdict === 'UNKNOWN').length,
    });
    const verdict_summary = [count(path_status)];
    const verdict_by_origin = ORIGINS.map(o => ({ origin: o, ...count(path_status.filter(r => r.origin === o)) }));

    const service_stats = [
      { target: 'public-web', availability_24h: 99.9, avg_response_ms: 41 },
      { target: 'customer-api', availability_24h: 100, avg_response_ms: 37 },
      { target: 'document-service', availability_24h: 99.8, avg_response_ms: 52 },
      { target: 'customer-db', availability_24h: 100, avg_response_ms: 4 },
    ];

    const probe_status = [
      { probe: 'internal', last_checked_at: ago(8), age_sec: 8, fresh: true, baseline_ok: true },
      { probe: 'tenant', last_checked_at: ago(6), age_sec: 6, fresh: true, baseline_ok: true },
      { probe: 'edge_direct', last_checked_at: ago(8), age_sec: 8, fresh: true, baseline_ok: true },
      { probe: 'edge_office', last_checked_at: ago(9), age_sec: 9, fresh: true, baseline_ok: !proxyDown },
    ];

    let id = 1;
    const inc = (kind, origin, target, openedSec, recoveredSec, basis) => ({
      id: id++, kind, origin, target,
      state: recoveredSec == null ? 'OPEN' : 'RECOVERED',
      opened_at: ago(openedSec), recovered_at: recoveredSec == null ? null : ago(recoveredSec),
      duration_sec: recoveredSec == null ? null : openedSec - recoveredSec, basis,
    });
    const incidents = [];
    path_status.filter(r => r.verdict === 'FAIL').forEach(r => incidents.push(
      inc('policy_violation', r.origin, r.target, r.origin === 'tenant' ? 38 : 32, null, r.basis)));
    incidents.push(
      inc('availability', 'internal', 'document-service', 1340, 1225, '잘못된 이미지 태그로 재배포'),
      inc('policy_violation', 'edge_direct', 'document-service', 2650, 2559, 'IP 제한 주석 제거'),
      inc('policy_violation', 'tenant', 'customer-db', 3976, 3830, 'Restricted Zone 정책 완화'),
      inc('policy_violation', 'tenant', 'customer-api', 5605, 5470, '정책 완화 리허설'));

    // 검사 결과 원본: Internal은 최근 1시간(그래프용), 나머지는 최근 10분
    const check_results = [];
    const ms = { 'public-web': 41, 'customer-api': 37, 'document-service': 52, 'customer-db': 4 };
    ORIGINS.forEach((o, i) => TARGETS.forEach(t => {
      const expected = EXPECTED[t][i];
      if (!expected) return;
      const span = o === 'internal' ? 3600 : 600;
      for (let sec = span; sec >= 0; sec -= 10) {
        const jitter = Math.round(Math.sin(sec / 70 + i) * 4 + (t === 'document-service' && sec > 1220 && sec < 1350 ? 600 : 0));
        let success = expected === 'allow';
        if (breach.has(`${o}|${t}`) && sec <= (o === 'tenant' ? 40 : 34)) success = true;
        if (proxyDown && o === 'edge_office' && sec <= 72) success = false;
        const tcp = t === 'customer-db';
        let failure = null;
        if (!success) failure = isEdgeRoute(o, t) && !(proxyDown && o === 'edge_office') ? 'route_503' : 'timeout';
        if (!success && o === 'edge_direct' && t === 'document-service') failure = 'connection_reset';
        check_results.push({
          probe: o, target: t, protocol: tcp ? 'tcp' : 'http', success,
          status_code: success ? (tcp ? null : 200) : (failure === 'route_503' ? 503 : null),
          response_ms: success ? ms[t] + jitter : null, failure_type: failure,
          error_message: null, checked_at: ago(sec + (o === 'tenant' ? 0 : 2)),
        });
      }
    }));
    return { path_status, verdict_summary, verdict_by_origin, service_stats, probe_status, incidents, check_results };
  }
  const isEdgeRoute = (o, t) => o.startsWith('edge') && t === 'customer-api';

  // PostgREST 문법 일부만 흉내: col=eq.x, col=gte.x, order=col.asc|desc, limit=n (select는 무시)
  window.MOCK_API = async function (path, sc) {
    await new Promise(r => setTimeout(r, 60));
    if (offlineAfter && Date.now() - loadedAt > offlineAfter) throw new Error('(mock) API 연결 실패');
    const [table, query = ''] = path.split('?');
    let rows = (build(sc)[table] || []).map(r => ({ ...r }));
    let order = null, limit = null;
    new URLSearchParams(query).forEach((v, k) => {
      if (k === 'select') return;
      if (k === 'order') { const [col, dir] = v.split('.'); order = { col, dir }; return; }
      if (k === 'limit') { limit = Number(v); return; }
      const [op, ...rest] = v.split('.');
      const val = rest.join('.');
      if (op === 'eq') rows = rows.filter(r => String(r[k]) === val);
      if (op === 'gte') rows = rows.filter(r => r[k] >= val);
    });
    if (order) rows.sort((a, b) => (a[order.col] > b[order.col] ? 1 : -1) * (order.dir === 'desc' ? -1 : 1));
    if (limit) rows = rows.slice(0, limit);
    return rows;
  };
})();
