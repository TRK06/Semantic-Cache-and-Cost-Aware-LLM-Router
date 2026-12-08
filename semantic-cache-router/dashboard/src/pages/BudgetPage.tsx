import { useEffect, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { AlertTriangle, PiggyBank, RefreshCw, Save, Wallet } from 'lucide-react';
import { api } from '../api/client';
import {
  Card, CardHeading, compactNumber, EmptyState, ErrorState, InlineNote, LoadingBlock, MetricCard, money,
  percent, statusTone, StatusBadge, timestamp,
} from '../components/ui';

export function BudgetPage() {
  const queryClient=useQueryClient();
  const budgetQuery=useQuery({queryKey:['budget'],queryFn:api.budget.get,refetchInterval:30_000});
  const budget=budgetQuery.data;
  const [enabled,setEnabled]=useState(true);
  const [monthly,setMonthly]=useState('');
  const [perRequest,setPerRequest]=useState('');
  const [dirty,setDirty]=useState(false);
  const [saved,setSaved]=useState(false);

  useEffect(() => {
    if (!budget || dirty) return;
    setEnabled(budget.config.budget_enabled);
    setMonthly(budget.config.monthly_budget_usd===null ? '' : String(budget.config.monthly_budget_usd));
    setPerRequest(budget.config.max_cost_usd_per_request===null ? '' : String(budget.config.max_cost_usd_per_request));
  },[budget?.config.budget_enabled,budget?.config.monthly_budget_usd,budget?.config.max_cost_usd_per_request,dirty]);

  const saveMutation=useMutation({
    mutationFn: () => api.budget.update({
      budget_enabled:enabled,
      monthly_budget_usd:monthly.trim()==='' ? null : Number(monthly),
      max_cost_usd_per_request:perRequest.trim()==='' ? null : Number(perRequest),
    }),
    onSuccess: () => {
      setDirty(false); setSaved(true); window.setTimeout(() => setSaved(false),3000);
      queryClient.invalidateQueries({queryKey:['budget']});
      queryClient.invalidateQueries({queryKey:['analytics']});
    },
  });

  const change=(setter: (value: string) => void) => (value: string) => { setter(value); setDirty(true); setSaved(false); };
  const invalid=saveMutation.error instanceof Error ? saveMutation.error.message : null;

  return <div className="page">
    <header className="page-heading">
      <div><span className="eyebrow">MANAGEMENT</span><h1>Budget Manager</h1>
        <p>Tenant monthly budget, per-request cost limits and rejection telemetry from the backend ledger.</p></div>
      <div className="page-actions">
        <button type="button" className="btn btn-secondary btn-sm" onClick={() => budgetQuery.refetch()} disabled={budgetQuery.isFetching}>
          <RefreshCw size={14} className={budgetQuery.isFetching ? 'spin' : ''} /> Refresh
        </button>
      </div>
    </header>

    {budgetQuery.isLoading && <LoadingBlock label="Loading budget data" />}
    {budgetQuery.error && <ErrorState title="Budget unavailable" message={budgetQuery.error instanceof Error ? budgetQuery.error.message : 'Could not load budget data.'} onRetry={() => budgetQuery.refetch()} />}

    {budget && <>
      <div className="metrics-grid">
        <MetricCard label="Monthly budget" value={budget.effective_monthly_cap_usd===null ? 'Uncapped' : money(budget.effective_monthly_cap_usd)} note={`Period ${budget.period}`} icon={<PiggyBank size={16} />} tone="violet" />
        <MetricCard label="Estimated spending" value={money(budget.spent_estimated_usd)} note="Estimated from configured prices" icon={<Wallet size={16} />} tone="blue" />
        <MetricCard label="Remaining estimate" value={budget.remaining_estimated_usd===null ? 'Uncapped' : money(budget.remaining_estimated_usd)} note={`${money(budget.outstanding_reserved_usd)} actively reserved`} icon={<Wallet size={16} />} tone="green" />
        <MetricCard label="Budget rejections" value={compactNumber(budget.budget_rejection_events)} note={`${budget.reconciliation_failures_process_total} reconciliation failures`} icon={<AlertTriangle size={16} />} tone={budget.budget_rejection_events ? 'amber' : 'green'} />
      </div>

      <div className="content-grid two-one">
        <Card>
          <CardHeading title="Budget configuration" subtitle="Changes are applied atomically through the backend budget policy" />
          <form className="settings-form" onSubmit={(event) => { event.preventDefault(); setDirty(true); saveMutation.mutate(); }}>
            <label className="checkbox-row"><input type="checkbox" checked={enabled} onChange={(event) => { setEnabled(event.target.checked); setDirty(true); setSaved(false); }} />
              <span><strong>Enforce a monthly tenant budget</strong><small>When disabled, the monthly cap is unlimited. Per-request limits can still apply.</small></span></label>
            <label className="form-field"><span>Monthly budget (USD)</span>
              <input type="number" min="0" step="0.01" placeholder={enabled ? 'Blank uses deployment default' : 'Ignored while budget is disabled'} value={monthly} disabled={!enabled} onChange={(event) => change(setMonthly)(event.target.value)} />
              <small>Blank with enforcement enabled falls back to the deployment default ({budget.effective_monthly_cap_usd===null ? 'not set' : money(budget.effective_monthly_cap_usd)} effective).</small></label>
            <label className="form-field"><span>Per-request max estimated cost (USD)</span>
              <input type="number" min="0.000001" step="0.000001" placeholder="No default per-request limit" value={perRequest} onChange={(event) => change(setPerRequest)(event.target.value)} />
              <small>This is independent from the monthly budget. The backend routes or rejects using both constraints.</small></label>
            {invalid && <p className="form-error">{invalid}</p>}
            <div className="form-actions">
              <button type="submit" className="btn btn-primary" disabled={saveMutation.isPending}>
                <Save size={15} /> {saveMutation.isPending ? 'Saving…' : 'Save budget policy'}
              </button>
              {saved && <span className="saved-label">Saved and enforced by the backend.</span>}
            </div>
          </form>
          <InlineNote tone="blue"><span>Budget accounting uses <strong>estimated</strong> cost. Provider-reported actual cost is displayed separately in Usage &amp; Costs when the provider supplies it.</span></InlineNote>
        </Card>

        <Card>
          <CardHeading title="Utilization" subtitle={`Tenant ${budget.config.tenant_id}`} />
          <div className="budget-summary">
            <div className="budget-number"><span>Estimated spent</span><strong>{money(budget.spent_estimated_usd)}</strong><small>of {budget.effective_monthly_cap_usd===null ? 'unlimited' : money(budget.effective_monthly_cap_usd)}</small></div>
            <div className="budget-meter"><span style={{width:`${Math.min(100,Math.max(0,(budget.utilization ?? 0)*100))}%`}} /></div>
            <div className="stat-pairs compact">
              <div><span>Utilization</span><strong>{budget.utilization===null ? 'Not applicable' : percent(budget.utilization)}</strong></div>
              <div><span>Source</span><strong>{budget.config.source.replaceAll('_',' ')}</strong></div>
              <div><span>Outstanding reservations</span><strong>{budget.outstanding_reservations}</strong></div>
              <div><span>Expired reservations</span><strong>{budget.expired_reservations}</strong></div>
              <div><span>Per-request limit</span><strong>{budget.per_request_max_cost_usd===null ? 'None' : money(budget.per_request_max_cost_usd)}</strong></div>
              <div><span>Period</span><strong>{budget.period}</strong></div>
            </div>
          </div>
        </Card>
      </div>

      <Card>
        <CardHeading title="Recent budget rejection events" subtitle="Requests rejected before provider generation" />
        {budget.recent_budget_rejections.length===0 ? <EmptyState title="No budget rejections" description="Rejected requests will appear here with their request IDs and routing reason." /> :
          <div className="table-scroll"><table className="data-table">
            <thead><tr><th>Timestamp</th><th>Query preview</th><th>Status</th><th>Reason</th><th>Limit</th><th>Minimum estimate</th></tr></thead>
            <tbody>{budget.recent_budget_rejections.map((request) => <tr key={request.request_id}>
              <td className="mono-nowrap">{timestamp(request.timestamp)}</td>
              <td className="truncate-cell">{request.query_preview ?? 'Not available'}</td>
              <td><StatusBadge label={request.status} tone={statusTone(request.status)} /></td>
              <td className="truncate-cell" title={request.routing_reason ?? undefined}>{request.routing_reason ?? 'Not available'}</td>
              <td>{request.routing.max_cost_usd===undefined ? 'Not available' : money(Number(request.routing.max_cost_usd))}</td>
              <td>{request.routing.minimum_estimated_cost_usd===undefined ? 'Not available' : money(Number(request.routing.minimum_estimated_cost_usd))}</td>
            </tr>)}</tbody>
          </table></div>}
      </Card>
    </>}
  </div>;
}
