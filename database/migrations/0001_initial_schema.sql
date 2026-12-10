-- ReleaseGuard V2.1.1 database API. Credentials are provisioned outside Git.
DO $$ BEGIN
 IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='rg_authenticator') THEN CREATE ROLE rg_authenticator LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS; END IF;
 IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='rg_reader') THEN CREATE ROLE rg_reader NOLOGIN; END IF;
 IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='rg_writer') THEN CREATE ROLE rg_writer NOLOGIN; END IF;
END;
$$;
GRANT rg_reader TO rg_authenticator;
GRANT rg_writer TO rg_authenticator;
CREATE SCHEMA IF NOT EXISTS rg;
CREATE SCHEMA IF NOT EXISTS api;
REVOKE ALL ON SCHEMA rg, api FROM public;
GRANT USAGE ON SCHEMA api TO rg_reader, rg_writer;
CREATE TABLE IF NOT EXISTS rg.settings (
    id integer PRIMARY KEY CHECK (id = 1), revision bigint NOT NULL
);
INSERT INTO rg.settings VALUES (1, 0) ON CONFLICT DO NOTHING;
CREATE TABLE IF NOT EXISTS rg.policy (
    profile text PRIMARY KEY, allowed jsonb NOT NULL
);
INSERT INTO rg.policy VALUES
('public', '["public-web"]'), ('partner', '["public-web","partner-api"]'),
('internal', '["public-web","document-service","customer-api"]'),
(
    'privileged',
    '["public-web","document-service","customer-api","customer-db"]'
),
('development', '["public-web","test-api"]'),
('monitoring', '["public-web","partner-api","document-service",
 "customer-api","customer-db","test-api"]') ON CONFLICT DO NOTHING;
CREATE TABLE IF NOT EXISTS rg.rounds (
    round_id uuid PRIMARY KEY,
    checked_at timestamptz NOT NULL,
    revision bigint NOT NULL,
    payload jsonb NOT NULL
);
CREATE INDEX IF NOT EXISTS rounds_time ON rg.rounds (checked_at DESC);
CREATE TABLE IF NOT EXISTS rg.results (
    round_id uuid REFERENCES rg.rounds ON DELETE CASCADE,
    app text,
    profile text NOT NULL,
    target text,
    expected text NOT NULL,
    verdict text NOT NULL CHECK (verdict IN ('PASS', 'FAIL', 'UNKNOWN')),
    basis text NOT NULL,
    observed jsonb NOT NULL,
    PRIMARY KEY (round_id, app, target)
);
CREATE TABLE IF NOT EXISTS rg.events (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    app text NOT NULL,
    profile text NOT NULL,
    target text NOT NULL,
    kind text NOT NULL,
    opened timestamptz NOT NULL,
    recovered timestamptz,
    closed_at timestamptz,
    closed_reason text,
    recovery_streak integer NOT NULL DEFAULT 0
);
CREATE UNIQUE INDEX IF NOT EXISTS one_open ON rg.events (
    app, target, kind
) WHERE closed_at IS NULL;
CREATE TABLE IF NOT EXISTS rg.audit (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    at timestamptz NOT NULL DEFAULT clock_timestamp(),
    action text NOT NULL,
    detail jsonb NOT NULL
);
-- All writes happen in a single transaction per RPC. No direct table grants.
CREATE OR REPLACE FUNCTION api.runtime_state()
RETURNS jsonb
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, rg
AS $$
 SELECT jsonb_build_object('revision',(SELECT revision FROM rg.settings WHERE id=1),
  'policies',(SELECT jsonb_object_agg(profile,allowed) FROM rg.policy),
  'snapshot',(SELECT payload FROM rg.rounds ORDER BY checked_at DESC LIMIT 1),
  'open_count',(SELECT count(*) FROM rg.events WHERE closed_at IS NULL),
  'incidents',COALESCE((SELECT jsonb_agg(to_jsonb(e) ORDER BY id DESC) FROM (SELECT * FROM rg.events ORDER BY id DESC LIMIT 200)e),'[]'::jsonb),
  'audit',COALESCE((SELECT jsonb_agg(to_jsonb(a) ORDER BY id DESC) FROM (SELECT * FROM rg.audit ORDER BY id DESC LIMIT 100)a),'[]'::jsonb));
$$;
-- Invalidate the previous snapshot before attempting external mutation.
CREATE OR REPLACE FUNCTION api.begin_change(p_revision bigint)
RETURNS bigint
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, rg
AS $$
DECLARE next_revision bigint;
BEGIN
 UPDATE rg.settings SET revision=revision+1 WHERE id=1 AND revision=p_revision RETURNING revision INTO next_revision;
 RETURN next_revision;
END;
$$;
CREATE OR REPLACE FUNCTION api.mark_change(
    p_action text,
    p_detail jsonb,
    p_profile text,
    p_allowed jsonb,
    p_app text,
    p_close_reason text
)
RETURNS bigint
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, rg
AS $$
DECLARE old_allowed jsonb; next_revision bigint;
BEGIN
 UPDATE rg.settings SET revision=revision+1 WHERE id=1 RETURNING revision INTO next_revision;
 IF p_profile IS NOT NULL THEN
  SELECT allowed INTO STRICT old_allowed FROM rg.policy WHERE profile=p_profile;
  UPDATE rg.policy SET allowed=p_allowed WHERE profile=p_profile;
  UPDATE rg.events SET closed_at=clock_timestamp(),closed_reason='EXPECTATION_CHANGED'
    WHERE closed_at IS NULL AND profile=p_profile AND kind IN ('UNAUTHORIZED_ACCESS','EXPECTED_ACCESS_FAILED')
      AND (old_allowed ? target) <> (p_allowed ? target);
 END IF;
 IF p_app IS NOT NULL AND p_close_reason IS NOT NULL THEN
  UPDATE rg.events SET closed_at=clock_timestamp(),closed_reason=p_close_reason WHERE app=p_app AND closed_at IS NULL;
 END IF;
 INSERT INTO rg.audit(action,detail) VALUES(p_action,p_detail);
 RETURN next_revision;
END;
$$;
CREATE OR REPLACE FUNCTION api.commit_round(
    p_payload jsonb,
    p_revision bigint
)
RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, rg
AS $$
DECLARE cur bigint; rid uuid; ts timestamptz; e record;
BEGIN
 SELECT revision INTO cur FROM rg.settings WHERE id=1 FOR UPDATE;
 IF cur<>p_revision THEN RETURN false; END IF;
 rid=(p_payload->>'round_id')::uuid; ts=(p_payload->>'checked_at')::timestamptz;
 IF EXISTS(SELECT 1 FROM rg.rounds WHERE round_id=rid) THEN RETURN true; END IF;
 INSERT INTO rg.rounds VALUES(rid,ts,p_revision,p_payload);
 INSERT INTO rg.results SELECT rid,x.app,x.profile,x.target,x.expected,x.verdict,x.basis,x.observed
   FROM jsonb_to_recordset(p_payload->'rows') AS x(app text,profile text,target text,expected text,verdict text,basis text,observed jsonb);
 FOR e IN SELECT * FROM jsonb_to_recordset(p_payload->'evidence') AS x(app text,profile text,target text,kind text,verdict text) LOOP
  IF e.verdict='FAIL' THEN
   INSERT INTO rg.events(app,profile,target,kind,opened) VALUES(e.app,e.profile,e.target,e.kind,ts)
    ON CONFLICT(app,target,kind) WHERE closed_at IS NULL DO UPDATE SET recovery_streak=0;
  ELSIF e.verdict='PASS' THEN
   UPDATE rg.events SET recovery_streak=recovery_streak+1,
    recovered=CASE WHEN recovery_streak>=1 THEN ts ELSE NULL END,
    closed_at=CASE WHEN recovery_streak>=1 THEN ts ELSE NULL END,
    closed_reason=CASE WHEN recovery_streak>=1 THEN 'RECOVERED' ELSE NULL END
    WHERE app=e.app AND target=e.target AND kind=e.kind AND closed_at IS NULL;
  ELSE
   UPDATE rg.events SET recovery_streak=0 WHERE app=e.app AND target=e.target AND kind=e.kind AND closed_at IS NULL;
  END IF;
 END LOOP;
 DELETE FROM rg.rounds WHERE checked_at < clock_timestamp()-interval '24 hours';
 RETURN true;
END;
$$;
CREATE OR REPLACE VIEW api.check_results AS
SELECT
    r.round_id,
    r.app,
    r.profile,
    r.target,
    r.expected,
    r.verdict,
    r.basis,
    r.observed,
    q.checked_at AS judged_at,
    (r.observed ->> 'checked_at')::timestamptz AS checked_at
FROM rg.results AS r
INNER JOIN rg.rounds AS q ON r.round_id = q.round_id;

CREATE OR REPLACE VIEW api.path_status AS
WITH latest AS (
    SELECT
        r.app,
        r.profile,
        r.target,
        r.expected,
        r.verdict,
        r.basis,
        r.observed,
        r.round_id,
        q.checked_at AS judged_at,
        q.revision <> (
            SELECT settings.revision
            FROM rg.settings
            WHERE settings.id = 1
        ) AS config_changed,
        q.checked_at < now() - interval '60 seconds' AS stale,
        (r.observed ->> 'checked_at')::timestamptz
        < now() - interval '60 seconds' AS stale_sample
    FROM rg.results AS r
    INNER JOIN rg.rounds AS q ON r.round_id = q.round_id
    WHERE q.round_id = (
        SELECT rounds.round_id
        FROM rg.rounds
        ORDER BY rounds.checked_at DESC
        LIMIT 1
    )
),

evaluated AS (
    SELECT
        app,
        profile,
        target,
        expected,
        observed,
        judged_at,
        round_id,
        CASE
            WHEN config_changed OR stale OR stale_sample THEN 'UNKNOWN'
            ELSE verdict
        END AS verdict,
        CASE
            WHEN config_changed THEN 'CONFIG_CHANGED'
            WHEN stale THEN 'STALE'
            WHEN stale_sample THEN 'STALE_SAMPLE'
            ELSE basis
        END AS basis
    FROM latest
)

SELECT
    app AS origin,
    app,
    profile,
    target,
    expected,
    verdict,
    basis,
    observed,
    judged_at,
    round_id
FROM evaluated;

CREATE OR REPLACE VIEW api.expected_policies AS
SELECT
    p.profile AS origin,
    p.profile,
    t.target,
    CASE WHEN p.allowed ? t.target THEN 'ALLOW' ELSE 'DENY' END AS expected
FROM rg.policy AS p
CROSS JOIN (
    VALUES
    ('public-web'),
    ('partner-api'),
    ('document-service'),
    ('customer-api'),
    ('customer-db'),
    ('test-api')
) AS t (target);

CREATE OR REPLACE VIEW api.incidents AS
WITH evaluated AS (
    SELECT
        id,
        app,
        profile,
        target,
        kind,
        opened AS opened_at,
        recovered AS recovered_at,
        closed_at,
        closed_reason,
        recovery_streak,
        CASE
            WHEN closed_at IS NULL THEN 'OPEN'
            WHEN recovered IS NOT NULL THEN 'RECOVERED'
            ELSE 'CLOSED'
        END AS state
    FROM rg.events
)

SELECT
    id,
    app AS origin,
    app,
    profile,
    target,
    kind,
    state,
    opened_at,
    recovered_at,
    closed_at,
    closed_reason,
    recovery_streak
FROM evaluated;

CREATE OR REPLACE VIEW api.service_status AS
WITH latest AS (
    SELECT
        checked_at,
        revision,
        payload
    FROM rg.rounds
    ORDER BY checked_at DESC
    LIMIT 1
),

evaluated AS (
    SELECT
        x.key AS target,
        q.checked_at,
        CASE
            WHEN q.revision <> (
                SELECT settings.revision
                FROM rg.settings
                WHERE settings.id = 1
            ) THEN 'UNKNOWN'
            WHEN q.checked_at < now() - interval '60 seconds' THEN 'UNKNOWN'
            ELSE x.value
        END AS health
    FROM latest AS q
    CROSS JOIN LATERAL jsonb_each_text(q.payload -> 'services') AS x
)

SELECT
    target,
    health,
    checked_at
FROM evaluated;

CREATE OR REPLACE VIEW api.probe_status AS
WITH latest AS (
    SELECT
        checked_at,
        revision,
        payload
    FROM rg.rounds
    ORDER BY checked_at DESC
    LIMIT 1
),

evaluated AS (
    SELECT
        q.checked_at AS last_checked_at,
        (x.value ->> 'probe_ok')::boolean AS probe_ok,
        (x.value ->> 'baseline_ok')::boolean AS baseline_ok,
        x.value ->> 'app' AS probe,
        x.value ->> 'profile' AS profile,
        q.checked_at >= now() - interval '60 seconds'
        AND q.revision = (
            SELECT settings.revision
            FROM rg.settings
            WHERE settings.id = 1
        ) AS fresh
    FROM latest AS q
    CROSS JOIN LATERAL jsonb_array_elements(q.payload -> 'apps') AS x (value)
)

SELECT
    probe,
    profile,
    last_checked_at,
    fresh,
    probe_ok,
    baseline_ok
FROM evaluated;

CREATE OR REPLACE VIEW api.verdict_summary AS
SELECT
    verdict,
    count(*) AS count
FROM api.path_status
GROUP BY verdict;

CREATE OR REPLACE VIEW api.verdict_by_origin AS
SELECT
    origin,
    verdict,
    count(*) AS count
FROM api.path_status
GROUP BY origin, verdict;

CREATE OR REPLACE VIEW api.service_stats AS
WITH samples AS (
    SELECT
        x.key AS target,
        count(*) FILTER (WHERE x.value = 'UP') AS up_samples,
        count(*) FILTER (WHERE x.value = 'DOWN') AS down_samples,
        count(*) FILTER (WHERE x.value = 'UNKNOWN') AS unknown_samples,
        round(
            100.0 * count(*) FILTER (WHERE x.value = 'UP')
            / nullif(count(*) FILTER (WHERE x.value IN ('UP', 'DOWN')), 0),
            2
        ) AS availability_pct
    FROM rg.rounds AS q
    CROSS JOIN LATERAL jsonb_each_text(q.payload -> 'services') AS x
    WHERE q.checked_at >= now() - interval '24 hours'
    GROUP BY x.key
),

responses AS (
    SELECT
        r.target,
        round(avg((r.observed ->> 'response_ms')::numeric), 2)
        AS avg_response_ms
    FROM rg.results AS r
    INNER JOIN rg.rounds AS recent ON r.round_id = recent.round_id
    WHERE
        recent.checked_at >= now() - interval '24 hours'
        AND r.app = 'reference'
        AND r.observed ->> 'tcp_connected' = 'true'
    GROUP BY r.target
)

SELECT
    s.target,
    s.up_samples,
    s.down_samples,
    s.unknown_samples,
    s.availability_pct,
    r.avg_response_ms
FROM samples AS s
LEFT JOIN responses AS r ON s.target = r.target;

CREATE OR REPLACE VIEW api.audit_log AS
SELECT
    id,
    at,
    action,
    detail
FROM rg.audit;

REVOKE ALL ON ALL FUNCTIONS IN SCHEMA api FROM public;
REVOKE ALL ON ALL TABLES IN SCHEMA api FROM public;
GRANT SELECT ON ALL TABLES IN SCHEMA api TO rg_reader;
GRANT EXECUTE ON FUNCTION api.begin_change(bigint) TO rg_writer;
GRANT EXECUTE ON FUNCTION api.runtime_state() TO rg_writer;
GRANT EXECUTE ON FUNCTION
api.mark_change(text, jsonb, text, jsonb, text, text) TO rg_writer;
GRANT EXECUTE ON FUNCTION api.commit_round(jsonb, bigint) TO rg_writer;
NOTIFY pgrst, 'reload schema';
