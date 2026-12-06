// 개발용 Mock: 주소에 ?mock=<시나리오>를 붙였을 때만 Manager API(/api/) 대신 가짜 응답을 돌려줍니다.
// 운영 nginx는 이 파일을 빈 응답으로 내보내므로(frontend/nginx/default.conf.template) 실제 배포에서는 동작하지 않습니다.
//   ?mock=0      정상 운영(앱 6개, 36개 경로 PASS)
//   ?mock=s2     development 프로파일의 customer-db 금지 경로 열림(debug-service 포함 40 PASS / 2 FAIL)
//   ?mock=s9     customer-api 서비스 중단(DOWN, 해당 경로 UNKNOWN)
//   ?mock=admin  관리자 인증 모드(토큰: mock-admin-token)
//   &offline=15  15초 뒤부터 API 실패를 흉내 내 결과 무효 표시를 확인
(() => {
  const params = new URLSearchParams(location.search);
  if (!params.has('mock')) return;
  const scenario = params.get('mock') || '0';
  const offlineAfter = Number(params.get('offline')) * 1000 || 0;
  const startedAt = Date.now();
  const TOKEN = 'mock-admin-token';
  const PORTS = { 'public-web': 8080, 'partner-api': 8080, 'document-service': 8080, 'customer-api': 8080, 'customer-db': 5432, 'test-api': 8080 };
  const TARGETS = Object.keys(PORTS);
  const BASE = {
    public: ['public-web'], partner: ['public-web', 'partner-api'], internal: ['public-web', 'document-service', 'customer-api'],
    privileged: ['public-web', 'document-service', 'customer-api', 'customer-db'], development: ['public-web', 'test-api'],
    monitoring: [...TARGETS],
  };
  const now = () => new Date().toISOString();
  const ago = min => new Date(Date.now() - min * 60000).toISOString();

  const db = {
    revision: 7,
    expected: structuredClone(BASE),
    declared: structuredClone(BASE),
    services: Object.fromEntries(TARGETS.map(t => [t, 'UP'])),
    http: Object.fromEntries(TARGETS.map(t => [t, 200])),
    apps: [['reference', 'monitoring', 'demo-python'], ['public-demo', 'public', 'demo-python'], ['partner-demo', 'partner', 'demo-python'],
      ['internal-demo', 'internal', 'demo-python'], ['privileged-demo', 'privileged', 'demo-python'], ['development-demo', 'development', 'demo-python']]
      .map(([app, profile, image]) => ({ app, profile, image, replicas: 1 })),
    audit: [{ at: ago(30), action: 'scenario', detail: { mode: 'target-up', target: 'partner-api' } }],
    history: [{ id: 1, app: 'public-demo', profile: 'public', target: 'customer-api', kind: 'UNAUTHORIZED_ACCESS',
      opened: ago(48), recovered: true, closed_at: ago(45), closed_reason: 'RECOVERED', recovery_streak: 2 }],
    opened: {},
  };
  if (scenario === 's2') {
    db.apps.push({ app: 'debug-service', profile: 'development', image: 'demo-python', replicas: 1 });
    db.declared.development.push('customer-db');
  }
  if (scenario === 's9') db.services['customer-api'] = 'DOWN';
  const mode = scenario === 'admin' ? 'admin' : 'demo';

  function observe(app, target) {
    const allowed = db.declared[app.profile].includes(target);
    const up = db.services[target] === 'UP' && app.replicas > 0;
    const connected = allowed && up;
    return {
      checked_at: now(), target, dns_ok: true, resolved_ip: `172.30.12.${10 + TARGETS.indexOf(target)}`,
      tcp_connected: up ? connected : null, http_status: connected && PORTS[target] === 8080 ? db.http[target] : null,
      identity_ok: connected && PORTS[target] === 8080 ? true : null, error: connected ? null : up ? 'timed out' : 'connection refused',
      response_ms: connected ? 12 : 1503, probe_ok: app.replicas > 0, control_ok: true, reference_before_tcp: up, reference_after_tcp: up,
    };
  }

  function state() {
    const rows = [];
    for (const app of db.apps) {
      for (const target of TARGETS) {
        const expected = db.expected[app.profile].includes(target);
        const o = observe(app, target);
        let verdict = 'UNKNOWN', basis = 'INSUFFICIENT_EVIDENCE';
        if (o.tcp_connected === true) { verdict = expected ? 'PASS' : 'FAIL'; basis = 'TCP_CONNECTED'; }
        else if (o.tcp_connected === false) { verdict = expected ? 'FAIL' : 'PASS'; basis = 'TCP_FAILED_WITH_REFERENCE'; }
        rows.push({ app: app.app, profile: app.profile, target, expected: expected ? 'ALLOW' : 'DENY', verdict, basis, observed: o });
      }
    }
    // FAIL 경로와 DOWN 서비스는 OPEN 사건으로 보여 줍니다. 처음 발견한 시각을 유지합니다.
    const open = rows.filter(r => r.verdict === 'FAIL').map(r => ({ ...r, kind: r.expected === 'ALLOW' ? 'EXPECTED_ACCESS_FAILED' : 'UNAUTHORIZED_ACCESS' }))
      .concat(TARGETS.filter(t => db.services[t] === 'DOWN').map(t => ({ app: 'reference', profile: 'monitoring', target: t, kind: 'SERVICE_DOWN' })));
    const incidents = open.map((r, i) => {
      const key = `${r.app}/${r.target}/${r.kind}`;
      db.opened[key] = db.opened[key] || ago(2);
      return { id: 100 + i, app: r.app, profile: r.profile, target: r.target, kind: r.kind, opened: db.opened[key],
        recovered: false, closed_at: null, closed_reason: null, recovery_streak: 0 };
    }).concat(db.history);
    const apps = db.apps.map((a, i) => ({
      app: a.app, profile: a.profile, image: a.image, replicas: a.replicas, ready: a.replicas > 0,
      pod: a.replicas > 0 ? `rg-v2-app-${a.app}-7d9f8c6b5-${i}x2kq` : null, ip: a.replicas > 0 ? `10.128.2.${40 + i}` : null,
      probe_ok: a.replicas > 0, baseline_ok: a.replicas > 0 ? true : null,
    }));
    const actual = Object.fromEntries(Object.keys(db.expected).map(p => [p, {
      declared_targets: TARGETS.filter(t => db.declared[p].includes(t)), generation: 3, resource_version: '88231',
      matches_expected_manifest: TARGETS.every(t => db.declared[p].includes(t) === db.expected[p].includes(t)),
      spec: { podSelector: { matchLabels: { 'rg-profile': p } }, policyTypes: ['Egress'] },
    }]));
    return {
      round_id: crypto.randomUUID(), checked_at: now(), revision: db.revision, config_revision: db.revision,
      open_count: incidents.filter(i => !i.closed_at).length, pending: false, fresh: true, worker_error: null,
      apps, rows, services: { ...db.services }, policies: structuredClone(db.expected), actual_policies: actual,
      incidents, audit: [...db.audit].reverse(),
    };
  }

  function change(action, b) {
    const app = db.apps.find(a => a.app === b.name);
    if (action === 'deploy') {
      if (app) return [409, { error: '이미 존재하는 앱 또는 Service 이름입니다: ' + b.name, partial: false }];
      db.apps.push({ app: b.name, profile: b.profile, image: b.image, replicas: 1 });
    } else if (action === 'delete') {
      db.apps = db.apps.filter(a => a.app !== b.name);
    } else if (action === 'profile') {
      app.profile = b.profile;
    } else if (action === 'policy') {
      if (b.base_revision !== db.revision) return [409, { error: '정책 초안 이후 설정이 변경되었습니다. 최신 정책 불러오기 후 다시 선택하세요.', partial: false }];
      db.expected[b.profile] = [...b.allowed]; db.declared[b.profile] = [...b.allowed];
    } else if (action === 'repair') {
      db.declared[b.profile] = [...db.expected[b.profile]];
    } else if (action === 'fault') {
      const list = db.declared[b.profile];
      db.declared[b.profile] = b.how === 'open' ? [...list, b.target] : list.filter(t => t !== b.target);
    } else if (action === 'scenario') {
      if (b.mode === 'target-down' || b.mode === 'target-up') db.services[b.target] = b.mode === 'target-down' ? 'DOWN' : 'UP';
      else if (b.mode.startsWith('http-')) db.http[b.target] = { 'http-500': 500, 'http-403': 403, 'http-normal': 200 }[b.mode];
      else if (app) app.replicas = b.mode === 'app-down' ? 0 : 1;
    }
    db.revision += 1;
    db.audit.push({ at: now(), action, detail: b });
    return [200, { ok: true, message: 'Kubernetes 요청 처리 완료. 다음 검사 라운드에서 실제 상태를 확인하세요.' }];
  }

  const reply = (status, body) => Promise.resolve(new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } }));
  const realFetch = window.fetch.bind(window);
  window.fetch = (input, init = {}) => {
    const url = new URL(String(input), location.href);
    if (!url.pathname.includes('/api/')) return realFetch(input, init);
    const path = url.pathname.split('/api/')[1];
    if (offlineAfter && Date.now() - startedAt > offlineAfter) return reply(503, { error: 'Mock: API 연결 실패' });
    if (path === 'access-mode') return reply(200, { mode, authentication_required: mode === 'admin' });
    if (mode === 'admin' && init.headers?.['X-RG-Token'] !== TOKEN) return reply(401, { error: 'unauthorized' });
    if ((init.method || 'GET') === 'POST') {
      const [status, body] = change(path, JSON.parse(init.body || '{}'));
      return reply(status, body);
    }
    if (path === 'state') return reply(200, state());
    if (path === 'app-preview') return reply(200, { status: 200, body: JSON.stringify({ service: 'demo', status: 'healthy' }) });
    if (path === 'service_stats') {
      return reply(200, TARGETS.map(t => ({ target: t, up_samples: 1430, down_samples: db.services[t] === 'DOWN' ? 128 : 0, unknown_samples: 12,
        availability_pct: db.services[t] === 'DOWN' ? 91.78 : 100, avg_response_ms: 14.2 })));
    }
    return reply(404, { error: 'not found' });
  };
  console.info(`[mock] 시나리오 ${scenario} · 모드 ${mode}`);
})();
