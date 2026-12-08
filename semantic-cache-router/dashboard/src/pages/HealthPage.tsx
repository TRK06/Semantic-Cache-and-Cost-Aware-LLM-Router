import { useQuery } from '@tanstack/react-query';
import {
  Activity, Database, HeartPulse, Layers, RefreshCw, Server, ShieldCheck, Sparkles, Wifi,
} from 'lucide-react';
import { api } from '../api/client';
import type { HealthComponent } from '../api/types';
import {
  Card, CardHeading, ErrorState, InlineNote, LoadingBlock, StatusBadge, statusTone, timestamp,
} from '../components/ui';

const icons: Record<string, typeof Database> = {
  fastapi: Activity,
  database: Database,
  redis: Layers,
  embedding_backend: Sparkles,
  semantic_validator: ShieldCheck,
  semantic_cache: ShieldCheck,
  llm_provider: Server,
  analytics_api: Wifi,
};

function ComponentCard({component}: {component: HealthComponent}) {
  const Icon=icons[component.component] ?? Server;
  const label=component.component.replaceAll('_',' ').replace(/\b\w/g,(letter) => letter.toUpperCase());
  return <Card className="health-component">
    <div className="health-component-head"><span className="health-icon"><Icon size={18} /></span>
      <div><h3>{label}</h3><StatusBadge label={component.label} tone={statusTone(component.status)} /></div></div>
    <p>{component.detail}</p>
  </Card>;
}

export function HealthPage() {
  const healthQuery=useQuery({queryKey:['health'],queryFn:api.health,refetchInterval:20_000});
  const infoQuery=useQuery({queryKey:['system-info'],queryFn:api.systemInfo,staleTime:120_000});
  const health=healthQuery.data; const info=infoQuery.data;
  const unavailable=health?.components.filter((component) => !['connected','disabled'].includes(component.status)).length ?? 0;
  return <div className="page">
    <header className="page-heading">
      <div><span className="eyebrow">SYSTEM</span><h1>System Health</h1>
        <p>Real dependency statuses, not inferred configuration. Unavailable provider fields remain explicitly labelled.</p></div>
      <div className="page-actions">
        <button type="button" className="btn btn-secondary btn-sm" onClick={() => { healthQuery.refetch(); infoQuery.refetch(); }} disabled={healthQuery.isFetching}>
          <RefreshCw size={14} className={healthQuery.isFetching ? 'spin' : ''} /> Refresh
        </button>
      </div>
    </header>

    {healthQuery.isLoading && <LoadingBlock label="Checking system health" />}
    {healthQuery.error && <ErrorState title="Health endpoint unavailable" message={healthQuery.error instanceof Error ? healthQuery.error.message : 'Could not reach the health endpoint.'} onRetry={() => healthQuery.refetch()} />}

    {health && <>
      <Card className={`overall-health ${health.status==='ok' ? 'ok' : 'degraded'}`}>
        <div className="overall-health-main"><span className="overall-health-icon"><HeartPulse size={25} /></span>
          <div><span className="eyebrow">OVERALL STATUS</span><h2>{health.status==='ok' ? 'Core services are operational' : 'The platform is degraded'}</h2>
            <p>Last check {timestamp(health.checked_at)}. {unavailable>0 ? `${unavailable} optional component${unavailable===1 ? ' is' : 's are'} unavailable; see details below.` : 'Mock or disabled components are labelled explicitly.'}</p></div></div>
        <StatusBadge label={health.status==='ok' ? 'Operational' : 'Degraded'} tone={statusTone(health.status)} />
      </Card>

      {health.provider_mode==='mock' && <InlineNote tone="blue"><Server size={15} /><span><strong>MockProvider</strong> is active: mock responses are returned and no real external LLM call is made. Actual provider cost is Not available.</span></InlineNote>}
      {health.semantic_cache_policy.mode==='exact_only' && <InlineNote tone="neutral"><ShieldCheck size={15} /><span><strong>Semantic cache disabled:</strong> the platform uses exact normalized matching only. This is a configured safety default, not an outage.</span></InlineNote>}

      <div className="health-grid">{health.components.map((component) => <ComponentCard key={component.component} component={component} />)}</div>

      <div className="content-grid two-one">
        <Card>
          <CardHeading title="Semantic policy and validator" subtitle="How cache reuse is gated" />
          <div className="stat-pairs">
            <div><span>Mode</span><strong>{health.semantic_cache_policy.mode}</strong></div>
            <div><span>Policy status</span><strong>{health.semantic_cache_policy.status.replaceAll('_',' ')}</strong></div>
            <div><span>Effective semantic reuse</span><strong>{health.semantic_cache_policy.effective_semantic_enabled ? 'Enabled' : 'Disabled'}</strong></div>
            <div><span>Similarity threshold</span><strong>{health.semantic_cache_policy.semantic_threshold}</strong></div>
            <div><span>Validator required</span><strong>{health.semantic_cache_policy.validator_required ? 'Yes' : 'No'}</strong></div>
            <div><span>Validator availability</span><strong>{health.semantic_validator.available===null || health.semantic_validator.available===undefined ? 'Not available' : (health.semantic_validator.available ? 'Available' : 'Unavailable')}</strong></div>
            <div><span>Failure policy</span><strong>{health.semantic_cache_policy.failure_policy.replaceAll('_',' ')}</strong></div>
            <div><span>Intent guard</span><strong>{health.semantic_cache_policy.intent_conflict_guard?.replaceAll('_',' ') ?? 'Not available'}</strong></div>
          </div>
          {health.semantic_validator.error && <p className="form-error">{health.semantic_validator.error}</p>}
        </Card>

        <Card>
          <CardHeading title="Embedding backend" subtitle="Used for semantic candidates" />
          <div className="stat-pairs compact">
            <div><span>Backend</span><strong>{health.embedding.backend}</strong></div>
            <div><span>Model</span><strong className="mono">{health.embedding.model}</strong></div>
            <div><span>Dimensions</span><strong>{health.embedding.dimensions}</strong></div>
            <div><span>Available</span><strong>{health.embedding.available ? 'Yes' : 'No'}</strong></div>
            <div><span>Provider configured</span><strong>{health.embedding.provider_configured}</strong></div>
          </div>
          {health.embedding.error && <p className="form-error">{health.embedding.error}</p>}
          <p className="fine-print">If the embedding backend is unavailable, semantic reuse is bypassed. Exact normalized matching remains available.</p>
        </Card>
      </div>
    </>}

    {info && <Card>
      <CardHeading title="Deployment information" subtitle="Safe backend configuration only; no secrets" />
      <div className="stat-pairs">
        <div><span>Application</span><strong>{info.app_name}</strong></div>
        <div><span>Environment</span><strong>{info.environment}</strong></div>
        <div><span>Database driver</span><strong>{info.database_driver}</strong></div>
        <div><span>Cache TTL</span><strong>{info.cache_ttl_seconds}s</strong></div>
        <div><span>Rate limit</span><strong>{info.rate_limit_per_minute}/min</strong></div>
        <div><span>Request timeout</span><strong>{info.request_timeout_seconds}s</strong></div>
        <div><span>Tenant header</span><strong className="mono">{info.tenant_header}</strong></div>
        <div><span>Conversation context</span><strong>{info.conversation_context_messages} messages · {info.conversation_context_max_chars} chars</strong></div>
        <div><span>Pricing version</span><strong>{info.pricing_version}</strong></div>
        <div><span>API key configured</span><strong>{info.provider.api_key_configured ? 'Yes (hidden)' : 'No'}</strong></div>
      </div>
    </Card>}
  </div>;
}
