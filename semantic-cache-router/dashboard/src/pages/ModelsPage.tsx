import { useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { CheckCircle2, Cpu, KeyRound, RefreshCw, Route, ShieldCheck, Terminal } from 'lucide-react';
import { api } from '../api/client';
import type { ProviderHealth } from '../api/types';
import {
  Card, CardHeading, EmptyState, ErrorState, InlineNote, LoadingBlock, money, StatusBadge, statusTone, timestamp,
} from '../components/ui';

export function ModelsPage() {
  const providersQuery=useQuery({queryKey:['providers'],queryFn:api.providers.get,refetchInterval:30_000});
  const [testResult,setTestResult]=useState<ProviderHealth | null>(null);
  const testMutation=useMutation({mutationFn:api.providers.test,onSuccess:(result) => setTestResult(result)});
  const provider=providersQuery.data;
  const health=testResult ?? provider?.health;

  return <div className="page">
    <header className="page-heading">
      <div><span className="eyebrow">MANAGEMENT</span><h1>Model &amp; Provider Manager</h1>
        <p>Safe, read-only provider configuration. API keys stay in the backend and are never returned to this browser.</p></div>
      <div className="page-actions">
        <button type="button" className="btn btn-secondary btn-sm" onClick={() => providersQuery.refetch()} disabled={providersQuery.isFetching}>
          <RefreshCw size={14} className={providersQuery.isFetching ? 'spin' : ''} /> Refresh
        </button>
        <button type="button" className="btn btn-primary btn-sm" onClick={() => testMutation.mutate()} disabled={testMutation.isPending}>
          {testMutation.isPending ? 'Testing…' : 'Test provider connectivity'}
        </button>
      </div>
    </header>

    {providersQuery.isLoading && <LoadingBlock label="Loading provider configuration" />}
    {providersQuery.error && <ErrorState title="Provider configuration unavailable" message={providersQuery.error instanceof Error ? providersQuery.error.message : 'Could not load provider configuration.'} onRetry={() => providersQuery.refetch()} />}
    {testMutation.error && <ErrorState title="Connectivity test failed" message={testMutation.error instanceof Error ? testMutation.error.message : 'Test request failed.'} />}

    {provider && <>
      <Card>
        <CardHeading title="Active provider" subtitle="A provider is only shown as connected after a real health or test operation" />
        <div className="provider-hero">
          <div className="provider-identity"><span className="provider-logo"><Cpu size={22} /></span>
            <div><h2>{provider.provider==='mock' ? 'MockProvider' : provider.provider}</h2><p>{provider.provider_class} · {provider.mode} mode</p></div></div>
          <div className="provider-health-block">
            {health ? <><StatusBadge label={health.label} tone={statusTone(health.status)} /><p>{health.detail}</p>
              <small>Checked {timestamp(health.checked_at)} · {health.authenticated_request ? 'authenticated provider check' : 'no external request'}</small></> : <StatusBadge label="Not checked" tone="neutral" />}
          </div>
        </div>
        <div className="stat-pairs provider-facts">
          <div><span>Provider mode</span><strong>{provider.mode}</strong></div>
          <div><span>API base</span><strong className="mono">{provider.api_base}</strong></div>
          <div><span>API key configured</span><strong>{provider.api_key_configured ? 'Yes (never returned)' : 'No'}</strong></div>
          <div><span>Pricing version</span><strong>{provider.pricing_version}</strong></div>
          <div><span>Default routing</span><strong>{provider.routing.default_strategy}</strong></div>
          <div><span>Fallback model</span><strong>{provider.routing.fallback_model ?? 'Not configured'}</strong></div>
        </div>
        {provider.mode==='mock' && <InlineNote tone="blue"><ShieldCheck size={15} /><span>MockProvider generates local placeholder responses. It does not call an external LLM, and provider-reported actual cost will remain Not available.</span></InlineNote>}
        {!provider.api_key_configured && provider.provider==='openai' && <InlineNote tone="amber"><KeyRound size={15} /><span>An API key is not configured. Set <code>LLM_API_KEY</code> in the backend environment, restart the API, then use the connectivity test.</span></InlineNote>}
      </Card>

      <div className="model-grid">
        {provider.models.length===0 && <EmptyState title="No models configured" description="Configure model identifiers in the backend environment." />}
        {provider.models.map((model) => <Card className="model-card" key={model.name}>
          <div className="model-card-head"><div><span className="model-role">{model.role} model</span><h3>{model.name}</h3></div><StatusBadge label={model.tier} tone={model.tier==='large' ? 'violet' : 'blue'} /></div>
          <div className="model-price-grid">
            <div><span>Input price</span><strong>{money(model.input_price_per_million,4)}</strong><small>per 1M tokens</small></div>
            <div><span>Output price</span><strong>{money(model.output_price_per_million,4)}</strong><small>per 1M tokens</small></div>
          </div>
          <div className="model-card-footer"><span>Capability rank {model.capability_rank}</span><span>{model.pricing_version}</span></div>
        </Card>)}
      </div>

      <div className="content-grid two-one">
        <Card>
          <CardHeading title="Routing policy" subtitle="The backend owns routing decisions; the chat composer only expresses quality" />
          <div className="routing-flow">
            <div><span className="routing-step">1</span><div><strong>Quality request</strong><p>{provider.routing.quality_options.join(' · ')}</p></div></div>
            <div><span className="routing-step">2</span><div><strong>Capability and cost constraints</strong><p>Request max-cost and monthly tenant budget are independent constraints.</p></div></div>
            <div><span className="routing-step">3</span><div><strong>Strategy</strong><p>Rules or scoring chosen per request by the backend router.</p></div></div>
            <div><span className="routing-step">4</span><div><strong>Fallback</strong><p>{provider.routing.fallback_model ? `A bounded fallback to ${provider.routing.fallback_model} may be attempted on failure.` : 'No fallback model is configured.'}</p></div></div>
          </div>
          <div className="routing-meta"><Route size={15} /> Selected model and reason are persisted with every request and shown in “How was this answered?”.</div>
        </Card>

        <Card>
          <CardHeading title="Configuration path" subtitle="Secure backend-only changes" />
          <div className="config-path">
            <Terminal size={18} />
            <p>Provider mode, model identifiers, prices and credentials are backend configuration. The browser can inspect them but cannot read or modify keys.</p>
            <code>LLM_PROVIDER</code><code>SMALL_MODEL</code><code>LARGE_MODEL</code><code>LLM_API_KEY</code><code>PRICING_VERSION</code>
            <p className="fine-print">Change these in the backend environment or deployment secret manager, restart the API, then run the real connectivity test above.</p>
          </div>
        </Card>
      </div>

      <Card>
        <CardHeading title="Connectivity test result" subtitle="Real test, not inferred from configuration" />
        {!health ? <EmptyState icon={<CheckCircle2 size={18} />} title="Not checked" description="Run the connectivity test to verify the provider." /> :
          <div className="test-result">
            <StatusBadge label={health.label} tone={statusTone(health.status)} />
            <p>{health.detail}</p>
            <div className="stat-pairs compact">
              <div><span>Provider</span><strong>{health.provider}</strong></div>
              <div><span>Mode</span><strong>{health.mode}</strong></div>
              <div><span>Authenticated request</span><strong>{health.authenticated_request ? 'Yes' : 'No'}</strong></div>
              <div><span>Checked</span><strong>{timestamp(health.checked_at)}</strong></div>
            </div>
          </div>}
      </Card>
    </>}
  </div>;
}
