import { useQuery } from '@tanstack/react-query';
import { Coins, Database, RefreshCw, TrendingDown, Wallet } from 'lucide-react';
import { api } from '../api/client';
import {
  Card, CardHeading, compactNumber, EmptyState, ErrorState, LoadingBlock, MetricCard, money, ms, percent,
} from '../components/ui';

export function UsagePage() {
  const analyticsQuery=useQuery({queryKey:['analytics'],queryFn:api.analytics,refetchInterval:20_000});
  const budgetQuery=useQuery({queryKey:['budget'],queryFn:api.budget.get,refetchInterval:20_000});
  const analytics=analyticsQuery.data; const budget=budgetQuery.data;
  const maxDaily=Math.max(...(analytics?.daily.map((point) => point.estimated_cost_usd) ?? [0]),0.000001);
  return <div className="page">
    <header className="page-heading">
      <div><span className="eyebrow">MONITORING</span><h1>Usage &amp; Costs</h1>
        <p>Estimated costs, provider-reported amounts, tokens and budget utilization from backend telemetry.</p></div>
      <div className="page-actions">
        <button type="button" className="btn btn-secondary btn-sm" onClick={() => { analyticsQuery.refetch(); budgetQuery.refetch(); }}>
          <RefreshCw size={14} className={analyticsQuery.isFetching ? 'spin' : ''} /> Refresh
        </button>
      </div>
    </header>

    {analyticsQuery.isLoading && <LoadingBlock label="Loading usage data" />}
    {analyticsQuery.error && <ErrorState title="Usage data unavailable" message={analyticsQuery.error instanceof Error ? analyticsQuery.error.message : 'Could not load usage data.'} onRetry={() => analyticsQuery.refetch()} />}

    {analytics && <>
      <div className="metrics-grid">
        <MetricCard label="Estimated cost" value={money(analytics.estimated_cost_usd)} note="Configured price estimate" icon={<Coins size={16} />} tone="violet" />
        <MetricCard label="Actual provider cost" value={analytics.actual_cost_usd===null ? 'Not available' : money(analytics.actual_cost_usd)} note={`${analytics.actual_cost_coverage_requests} requests reported USD`} icon={<Wallet size={16} />} tone="cyan" />
        <MetricCard label="Estimated savings" value={money(analytics.estimated_savings_usd)} note="Versus configured large-model baseline" icon={<TrendingDown size={16} />} tone="green" />
        <MetricCard label="Tokens" value={compactNumber(analytics.total_tokens)} note={`${compactNumber(analytics.total_input_tokens)} input · ${compactNumber(analytics.total_output_tokens)} output`} icon={<Database size={16} />} tone="blue" />
      </div>

      <div className="content-grid two-one">
        <Card>
          <CardHeading title="Estimated cost and tokens by day" subtitle="Only successful requests are included in usage totals" />
          {analytics.daily.length===0 ? <EmptyState title="No daily usage yet" description="Usage points appear after requests are recorded." /> :
            <div className="usage-days">{analytics.daily.map((point) => <div className="usage-day" key={point.date}>
              <div className="usage-day-head"><strong>{new Date(`${point.date}T00:00:00`).toLocaleDateString(undefined,{month:'short',day:'numeric'})}</strong>
                <span>{point.requests} req · {percent(point.cache_hit_rate)} cached</span></div>
              <div className="usage-bar"><span style={{width:`${Math.max(2,(point.estimated_cost_usd/maxDaily)*100)}%`}} /></div>
              <div className="usage-day-meta"><span>{money(point.estimated_cost_usd)} estimated</span><span>{compactNumber(point.input_tokens+point.output_tokens)} tokens</span><span>{ms(point.avg_latency_ms)} avg</span></div>
            </div>)}</div>}
        </Card>

        <Card>
          <CardHeading title="Budget utilization" subtitle={budget ? `Period ${budget.period}` : undefined} />
          {budgetQuery.isLoading && <LoadingBlock label="Loading budget" />}
          {budgetQuery.error && <ErrorState title="Budget unavailable" message={budgetQuery.error instanceof Error ? budgetQuery.error.message : 'Could not load budget.'} onRetry={() => budgetQuery.refetch()} />}
          {budget && <div className="budget-summary">
            <div className="budget-number"><span>Estimated spent</span><strong>{money(budget.spent_estimated_usd)}</strong><small>of {budget.effective_monthly_cap_usd===null ? 'unlimited budget' : money(budget.effective_monthly_cap_usd)}</small></div>
            <div className="budget-meter"><span style={{width:`${Math.min(100,Math.max(0,(budget.utilization ?? 0)*100))}%`}} /></div>
            <div className="stat-pairs compact">
              <div><span>Remaining</span><strong>{budget.remaining_estimated_usd===null ? 'Uncapped' : money(budget.remaining_estimated_usd)}</strong></div>
              <div><span>Reserved</span><strong>{money(budget.outstanding_reserved_usd)}</strong></div>
              <div><span>Utilization</span><strong>{budget.utilization===null ? 'Not applicable' : percent(budget.utilization)}</strong></div>
              <div><span>Per-request limit</span><strong>{budget.per_request_max_cost_usd===null ? 'No default' : money(budget.per_request_max_cost_usd)}</strong></div>
              <div><span>Budget rejections</span><strong>{budget.budget_rejection_events}</strong></div>
              <div><span>Reconciliation failures</span><strong>{budget.reconciliation_failures_process_total}</strong></div>
            </div>
            <p className="fine-print">Estimated cost uses configured prices. Actual provider cost remains unavailable unless the provider returns an explicit USD amount. A per-request cap and the monthly tenant budget are separate constraints.</p>
          </div>}
        </Card>
      </div>

      <Card>
        <CardHeading title="Cost per model" subtitle="Generation cost only; cache hits have zero generation cost" />
        {Object.keys(analytics.model_usage).length===0 ? <EmptyState title="No model cost yet" description="Model cost appears after the first generated answer." /> :
          <div className="table-scroll"><table className="data-table">
            <thead><tr><th>Model</th><th>Requests</th><th>Estimated cost</th><th>Actual cost</th><th>Avg latency</th><th>Share of generated answers</th></tr></thead>
            <tbody>{Object.entries(analytics.model_usage).sort((a,b) => b[1].estimated_cost_usd-a[1].estimated_cost_usd).map(([model,value]) => {
              const total=Object.values(analytics.model_usage).reduce((sum,item) => sum+item.requests,0) || 1;
              return <tr key={model}><td className="mono-nowrap">{model}</td><td>{compactNumber(value.requests)}</td><td>{money(value.estimated_cost_usd)}</td>
                <td>{value.actual_cost_usd===undefined ? 'Not available' : money(value.actual_cost_usd)}</td><td>{ms(value.avg_latency_ms)}</td><td>{percent(value.requests/total)}</td></tr>;
            })}</tbody>
          </table></div>}
      </Card>

      {Object.keys(analytics.provider_usage).length>0 && <Card>
        <CardHeading title="Cost by provider" subtitle="Provider-reported actual cost is not available for the mock provider" />
        <div className="provider-costs">{Object.entries(analytics.provider_usage).map(([provider,value]) => <div key={provider}>
          <span>{provider==='mock' ? 'MockProvider' : provider}</span><strong>{money(value.estimated_cost_usd)}</strong><small>{compactNumber(value.requests)} generated answers</small>
        </div>)}</div>
      </Card>}
    </>}
  </div>;
}
