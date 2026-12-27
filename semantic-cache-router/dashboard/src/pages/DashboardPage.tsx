import { useQuery } from '@tanstack/react-query';
import {
  Activity, ArrowRight, Clock3, Coins, Database, Gauge, RefreshCw, Server, ShieldCheck,
  TrendingDown, TriangleAlert, Users, Zap,
} from 'lucide-react';
import { api } from '../api/client';
import type { Analytics } from '../api/types';
import { navigate } from '../router';
import { SavingsPanel } from '../components/SavingsPanel';
import {
  Card, CardHeading, compactNumber, EmptyState, ErrorState, LoadingBlock, MetricCard, money, ms,
  percent, statusTone, StatusBadge, timeOnly,
} from '../components/ui';

function CostChart({data}: {data: Analytics['daily']}) {
  const points=[...data].reverse();
  const max=Math.max(...points.map((point) => point.estimated_cost_usd),0.000001);
  if (!points.length) return <EmptyState title="No cost history yet" description="Cost points appear after requests are recorded." />;
  return <div className="bar-chart" role="img" aria-label="Estimated cost by day">
    {points.map((point) => <div className="bar-column" key={point.date} title={`${point.date}: ${money(point.estimated_cost_usd)}`}>
      <div className="bar-value">{money(point.estimated_cost_usd)}</div>
      <div className="bar-track"><span style={{height:`${Math.max(3,(point.estimated_cost_usd/max)*100)}%`}} /></div>
      <div className="bar-label">{new Date(`${point.date}T00:00:00`).toLocaleDateString(undefined,{month:'short',day:'numeric'})}</div>
    </div>)}
  </div>;
}

function ModelList({analytics}: {analytics: Analytics}) {
  const entries=Object.entries(analytics.model_usage).sort((a,b) => b[1].requests-a[1].requests);
  const total=entries.reduce((sum,[,value]) => sum+value.requests,0) || 1;
  if (!entries.length) return <EmptyState title="No model usage yet" description="Generated answers will appear here. Cache hits do not call a model." />;
  return <div className="model-usage-list">
    {entries.map(([model,value]) => <div className="model-usage-row" key={model}>
      <div className="model-usage-info">
        <div><strong>{model}</strong><span>{numberText(value.requests)} requests · {money(value.estimated_cost_usd)}</span></div>
        <div className="bar-line"><span style={{width:`${Math.max(2,(value.requests/total)*100)}%`}} /></div>
      </div>
      <span className="model-usage-share">{percent(value.requests/total)}</span>
    </div>)}
  </div>;
}

function numberText(value: number) {
  return new Intl.NumberFormat(undefined,{maximumFractionDigits:0}).format(value);
}

export function DashboardPage() {
  const analyticsQuery=useQuery({queryKey:['analytics'],queryFn:api.analytics,refetchInterval:15_000});
  const analytics=analyticsQuery.data;
  return <div className="page">
    <header className="page-heading">
      <div><span className="eyebrow">MONITORING</span><h1>Dashboard</h1>
        <p>Usage, cache, routing and cost telemetry from the same backend that serves Chat.</p></div>
      <div className="page-actions">
        <span className="live-label"><span />Auto-refresh 15s</span>
        <button type="button" className="btn btn-secondary btn-sm" onClick={() => analyticsQuery.refetch()} disabled={analyticsQuery.isFetching}>
          <RefreshCw size={14} className={analyticsQuery.isFetching ? 'spin' : ''} /> Refresh
        </button>
      </div>
    </header>

    {analyticsQuery.isLoading && <LoadingBlock label="Loading platform analytics" />}
    {analyticsQuery.error && <ErrorState title="Analytics unavailable" message={analyticsQuery.error instanceof Error ? analyticsQuery.error.message : 'Could not load analytics.'} onRetry={() => analyticsQuery.refetch()} />}

    {analytics && <>
      <SavingsPanel summary={analytics.savings} daily={analytics.daily} />
      <div className="metrics-grid-wide">
        <MetricCard label="Total requests" value={compactNumber(analytics.total_requests)} note={`${compactNumber(analytics.successful_requests)} successful`} icon={<Activity size={16} />} tone="blue" />
        <MetricCard label="Failed requests" value={compactNumber(analytics.failed_requests)} note={`${percent(analytics.error_rate)} error rate`} icon={<TriangleAlert size={16} />} tone={analytics.failed_requests ? 'red' : 'green'} />
        <MetricCard label="Estimated cost" value={money(analytics.estimated_cost_usd)} note="Configured price estimate for generated answers" icon={<Coins size={16} />} tone="violet" />
        <MetricCard label="Provider-reported cost" value={analytics.actual_cost_usd===null ? 'Not available' : money(analytics.actual_cost_usd)} note={`${analytics.actual_cost_coverage_requests} requests with explicit USD`} icon={<Server size={16} />} tone="cyan" />
        <MetricCard label="Estimated savings" value={money(analytics.estimated_savings_usd)} note="Estimate vs configured large-model baseline" icon={<TrendingDown size={16} />} tone="green" />
        <MetricCard label="Cache hit rate" value={percent(analytics.cache_hit_rate)} note={`${compactNumber(analytics.cache_hits)} hits · ${compactNumber(analytics.cache_misses)} misses`} icon={<Database size={16} />} tone="cyan" />
        <MetricCard label="Average latency" value={ms(analytics.avg_latency_ms)} note="Successful requests" icon={<Clock3 size={16} />} tone="amber" />
        <MetricCard label="P95 latency" value={ms(analytics.p95_latency_ms)} note="Successful requests" icon={<Gauge size={16} />} tone="amber" />
        <MetricCard label="Input tokens" value={compactNumber(analytics.total_input_tokens)} note="All recorded requests" icon={<Zap size={16} />} tone="blue" />
        <MetricCard label="Output tokens" value={compactNumber(analytics.total_output_tokens)} note="All recorded requests" icon={<Zap size={16} />} tone="violet" />
        <MetricCard label="Cache entries" value={compactNumber(analytics.cache_analytics.entries)} note={`${analytics.cache_analytics.backend} cache backend`} icon={<Database size={16} />} tone="green" />
        <MetricCard label="Budget remaining" value={analytics.budget_accounting.available_usd===null ? 'Uncapped' : money(analytics.budget_accounting.available_usd)} note={`Period ${analytics.budget_accounting.period}`} icon={<ShieldCheck size={16} />} tone="green" />
      </div>

      <div className="content-grid two-one">
        <Card>
          <CardHeading title="Model usage" subtitle="Only requests that generated a new answer call a model." />
          <ModelList analytics={analytics} />
        </Card>
        <Card>
          <CardHeading title="Cache analytics" subtitle="Cache outcomes and safety counters" />
          <div className="stat-pairs">
            <div><span>Exact hits</span><strong>{numberText(analytics.cache_analytics.exact_hits)}</strong></div>
            <div><span>Semantic hits</span><strong>{numberText(analytics.cache_analytics.semantic_hits)}</strong></div>
            <div><span>Misses</span><strong>{numberText(analytics.cache_analytics.cache_misses)}</strong></div>
            <div><span>Hit rate</span><strong>{percent(analytics.cache_analytics.cache_hit_rate)}</strong></div>
            <div><span>Entries</span><strong>{numberText(analytics.cache_analytics.entries)}</strong></div>
            <div><span>Backend</span><strong>{analytics.cache_analytics.backend}</strong></div>
          </div>
          <div className="policy-note">
            <StatusBadge label={analytics.semantic_cache_policy?.mode ?? 'Unknown policy'} tone={analytics.semantic_cache_policy?.mode==='exact_only' ? 'neutral' : 'blue'} />
            <p>{analytics.semantic_cache_policy?.mode==='exact_only'
              ? 'Exact normalized matches are enabled. Experimental semantic reuse is disabled by configuration.'
              : 'Experimental semantic reuse is enabled. Similarity thresholds and validation rules are applied by the backend.'}</p>
          </div>
        </Card>
      </div>

      <div className="content-grid two-one">
        <Card>
          <CardHeading title="Estimated cost over time" subtitle="Daily estimated generation cost, newest day on the right" />
          <CostChart data={analytics.daily} />
        </Card>
        <Card>
          <CardHeading title="Provider distribution" subtitle="Requests that generated a new answer" />
          {Object.keys(analytics.provider_usage).length===0
            ? <EmptyState title="No provider activity" description="Generate an answer to see provider distribution." />
            : <div className="provider-list">{Object.entries(analytics.provider_usage).map(([provider,value]) =>
              <div className="provider-row" key={provider}><span className="provider-avatar">{provider==='mock' ? 'M' : provider.slice(0,1).toUpperCase()}</span>
                <div><strong>{provider==='mock' ? 'MockProvider' : provider}</strong><small>{numberText(value.requests)} generated answers · {money(value.estimated_cost_usd)}</small></div>
                <span className="provider-tag">{provider==='mock' ? 'no external call' : 'external'}</span></div>)}
            </div>}
        </Card>
      </div>

      <Card>
        <CardHeading title="Recent requests" subtitle="Latest persisted telemetry, newest first"
          action={<button type="button" className="text-button" onClick={() => navigate('/requests')}>Open request history <ArrowRight size={14} /></button>} />
        {analytics.recent_requests.length===0
          ? <EmptyState icon={<Users size={18} />} title="No requests recorded" description="Ask a question in Chat to populate the dashboard." />
          : <div className="table-scroll"><table className="data-table">
            <thead><tr><th>Time</th><th>Query</th><th>Provider</th><th>Model</th><th>Cache</th><th>Latency</th><th>Cost</th><th>Status</th></tr></thead>
            <tbody>{analytics.recent_requests.map((request) => <tr key={request.request_id} onClick={() => navigate('/requests')} className="clickable-row">
              <td className="mono-nowrap">{timeOnly(request.timestamp)}</td>
              <td className="truncate-cell" title={request.query_preview ?? undefined}>{request.query_preview ?? 'Not available'}</td>
              <td>{request.provider==='mock' ? 'MockProvider' : (request.provider ?? 'Not available')}</td>
              <td className="mono-nowrap">{request.model ?? 'Not available'}</td>
              <td><StatusBadge label={request.cache_hit ? (request.cache_type ?? 'hit') : 'miss'} tone={request.cache_hit ? 'cyan' : 'neutral'} /></td>
              <td>{ms(request.latency_ms)}</td>
              <td>{money(request.estimated_cost_usd)}</td>
              <td><StatusBadge label={request.status} tone={statusTone(request.status)} /></td>
            </tr>)}</tbody>
          </table></div>}
      </Card>
    </>}
  </div>;
}
