\set ON_ERROR_STOP on
BEGIN;
CREATE OR REPLACE FUNCTION api.runtime_state() RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,rg AS $$
 SELECT jsonb_build_object('revision',(SELECT revision FROM rg.settings WHERE id=1),
  'policies',(SELECT jsonb_object_agg(profile,allowed) FROM rg.policy),
  'snapshot',(SELECT payload FROM rg.rounds ORDER BY checked_at DESC LIMIT 1),
  'open_count',(SELECT count(*) FROM rg.events WHERE closed_at IS NULL),
  'incidents',COALESCE((SELECT jsonb_agg(to_jsonb(e) ORDER BY id DESC) FROM (SELECT * FROM rg.events ORDER BY id DESC LIMIT 200)e),'[]'::jsonb),
  'audit',COALESCE((SELECT jsonb_agg(to_jsonb(a) ORDER BY id DESC) FROM (SELECT * FROM rg.audit ORDER BY id DESC LIMIT 100)a),'[]'::jsonb));
$$;
-- Invalidate the previous snapshot before attempting external mutation.
CREATE OR REPLACE FUNCTION api.begin_change(p_revision bigint) RETURNS bigint LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,rg AS $$
DECLARE next_revision bigint;
BEGIN
 UPDATE rg.settings SET revision=revision+1 WHERE id=1 AND revision=p_revision RETURNING revision INTO next_revision;
 RETURN next_revision;
END $$;
CREATE OR REPLACE VIEW api.service_stats AS SELECT x.key AS target,count(*) FILTER(WHERE x.value='UP') AS up_samples,count(*) FILTER(WHERE x.value='DOWN') AS down_samples,count(*) FILTER(WHERE x.value='UNKNOWN') AS unknown_samples,round(100.0*count(*) FILTER(WHERE x.value='UP')/NULLIF(count(*) FILTER(WHERE x.value IN ('UP','DOWN')),0),2) AS availability_pct,(SELECT round(avg((r.observed->>'response_ms')::numeric),2) FROM rg.results r JOIN rg.rounds recent USING(round_id) WHERE recent.checked_at>=now()-interval '24 hours' AND r.app='reference' AND r.target=x.key AND r.observed->>'tcp_connected'='true') AS avg_response_ms FROM rg.rounds q CROSS JOIN LATERAL jsonb_each_text(q.payload->'services') x WHERE q.checked_at>=now()-interval '24 hours' GROUP BY x.key;
REVOKE ALL ON FUNCTION api.begin_change(bigint) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION api.begin_change(bigint) TO rg_writer;
COMMIT;
NOTIFY pgrst,'reload schema';
