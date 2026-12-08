import { useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { ChevronLeft, ChevronRight, Filter, RefreshCw, Search } from 'lucide-react';
import { api } from '../api/client';
import type { RequestFilters } from '../api/types';
import { ExecutionPanel } from '../components/ExecutionPanel';
import {
  Card, CardHeading, Drawer, EmptyState, ErrorState, LoadingBlock, money, ms, statusTone, StatusBadge, timestamp,
} from '../components/ui';

function RequestDetailDrawer({requestId,onClose}: {requestId: string | null;onClose: () => void}) {
  const query=useQuery({queryKey:['request',requestId],queryFn: () => api.requests.get(requestId!),enabled: !!requestId});
  return <Drawer open={!!requestId} onClose={onClose} title="Request details" subtitle={requestId ? `Request ${requestId}` : undefined}>
    {query.isLoading && <LoadingBlock label="Loading request details" />}
    {query.error && <ErrorState title="Request unavailable" message={query.error instanceof Error ? query.error.message : 'Could not load request.'} onRetry={() => query.refetch()} />}
    {query.data && <ExecutionPanel request={query.data} />}
  </Drawer>;
}

export function RequestsPage() {
  const [filters,setFilters]=useState<RequestFilters>({limit:25,offset:0});
  const [draft,setDraft]=useState<RequestFilters>({limit:25,offset:0});
  const [selected,setSelected]=useState<string | null>(null);
  const optionsQuery=useQuery({queryKey:['request-options'],queryFn:api.requests.options,staleTime:30_000});
  const requestsQuery=useQuery({queryKey:['requests',filters],queryFn: () => api.requests.list(filters),refetchInterval:20_000});
  const requests=requestsQuery.data;
  const page=Math.floor((filters.offset ?? 0)/(filters.limit ?? 25))+1;
  const pages=requests ? Math.max(1,Math.ceil(requests.total/(filters.limit ?? 25))) : 1;
  const activeFilterCount=useMemo(() => Object.entries(filters).filter(([key,value]) => !['limit','offset'].includes(key) && value!==undefined && value!=='').length,[filters]);

  const apply=() => setFilters({...draft,limit:draft.limit ?? 25,offset:0});
  const reset=() => { const empty: RequestFilters={limit:25,offset:0}; setDraft(empty); setFilters(empty); };
  const set=(key: keyof RequestFilters,value: string) => setDraft((current) => ({...current,[key]:value || undefined}));

  return <div className="page">
    <header className="page-heading">
      <div><span className="eyebrow">MONITORING</span><h1>Request History</h1>
        <p>Search persisted request telemetry. Pagination and filters are executed by the backend.</p></div>
      <div className="page-actions">
        <button type="button" className="btn btn-secondary btn-sm" onClick={() => requestsQuery.refetch()} disabled={requestsQuery.isFetching}>
          <RefreshCw size={14} className={requestsQuery.isFetching ? 'spin' : ''} /> Refresh
        </button>
      </div>
    </header>

    <Card className="filter-card">
      <CardHeading title="Filters" subtitle={activeFilterCount ? `${activeFilterCount} active filter${activeFilterCount===1 ? '' : 's'}` : 'No filters applied'}
        action={<span className="filter-icon"><Filter size={15} /></span>} />
      <form className="filter-grid" onSubmit={(event) => { event.preventDefault(); apply(); }}>
        <label className="filter-search"><span>Search</span><div className="input-with-icon"><Search size={14} /><input placeholder="Query, model, provider or request ID" value={draft.search ?? ''} onChange={(event) => set('search',event.target.value)} /></div></label>
        <label><span>Provider</span><select value={draft.provider ?? ''} onChange={(event) => set('provider',event.target.value)}><option value="">All providers</option>{optionsQuery.data?.providers.map((provider) => <option key={provider} value={provider}>{provider==='mock' ? 'MockProvider' : provider}</option>)}</select></label>
        <label><span>Model</span><select value={draft.model ?? ''} onChange={(event) => set('model',event.target.value)}><option value="">All models</option>{optionsQuery.data?.models.map((model) => <option key={model} value={model}>{model}</option>)}</select></label>
        <label><span>Status</span><select value={draft.status ?? ''} onChange={(event) => set('status',event.target.value)}><option value="">All statuses</option>{optionsQuery.data?.statuses.map((status) => <option key={status} value={status}>{status}</option>)}</select></label>
        <label><span>Cache result</span><select value={draft.cache_result ?? ''} onChange={(event) => set('cache_result',event.target.value)}><option value="">Any</option><option value="hit">Hit</option><option value="miss">Miss</option><option value="exact">Exact hit</option><option value="semantic">Semantic hit</option></select></label>
        <label><span>From</span><input type="date" value={draft.date_from ?? ''} onChange={(event) => set('date_from',event.target.value)} /></label>
        <label><span>To</span><input type="date" value={draft.date_to ?? ''} onChange={(event) => set('date_to',event.target.value)} /></label>
        <label><span>Conversation ID</span><input placeholder="Filter by conversation" value={draft.conversation_id ?? ''} onChange={(event) => set('conversation_id',event.target.value)} /></label>
        <div className="filter-actions"><button type="submit" className="btn btn-primary btn-sm">Apply filters</button><button type="button" className="btn btn-ghost btn-sm" onClick={reset}>Reset</button></div>
      </form>
    </Card>

    <Card>
      <CardHeading title="Requests" subtitle={requests ? `${requests.total} matching requests` : 'Loading matching requests'} action={
        requests && <span className="pagination-summary">Page {page} of {pages}</span>} />
      {requestsQuery.isLoading && <LoadingBlock label="Loading request history" />}
      {requestsQuery.error && <ErrorState title="Request history unavailable" message={requestsQuery.error instanceof Error ? requestsQuery.error.message : 'Could not load requests.'} onRetry={() => requestsQuery.refetch()} />}
      {requests && requests.items.length===0 && <EmptyState title="No requests match" description="Change or reset the filters, or ask a question in Chat." />}
      {requests && requests.items.length>0 && <>
        <div className="table-scroll"><table className="data-table requests-table">
          <thead><tr><th>Timestamp</th><th>Query preview</th><th>Provider</th><th>Model</th><th>Cache</th><th>Latency</th><th>Tokens</th><th>Cost</th><th>Status</th></tr></thead>
          <tbody>{requests.items.map((request) => <tr key={request.request_id} className="clickable-row" tabIndex={0}
            onClick={() => setSelected(request.request_id)}
            onKeyDown={(event) => { if (event.key==='Enter' || event.key===' ') setSelected(request.request_id); }}>
            <td className="mono-nowrap">{timestamp(request.timestamp)}</td>
            <td className="truncate-cell" title={request.query_preview ?? undefined}>{request.query_preview ?? 'Not available'}</td>
            <td>{request.provider==='mock' ? 'MockProvider' : (request.provider ?? 'Not available')}</td>
            <td className="mono-nowrap">{request.model ?? 'Not available'}</td>
            <td><StatusBadge label={request.cache_hit ? (request.cache_type ?? 'hit') : 'miss'} tone={request.cache_hit ? 'cyan' : 'neutral'} /></td>
            <td>{ms(request.latency_ms)}</td><td>{request.total_tokens}</td><td>{money(request.estimated_cost_usd)}</td>
            <td><StatusBadge label={request.status} tone={statusTone(request.status)} /></td>
          </tr>)}</tbody>
        </table></div>
        <div className="pagination">
          <button type="button" className="btn btn-secondary btn-sm" disabled={(filters.offset ?? 0)<=0}
            onClick={() => setFilters((current) => ({...current,offset:Math.max(0,(current.offset ?? 0)-(current.limit ?? 25))}))}>
            <ChevronLeft size={14} /> Previous</button>
          <span>{requests.total===0 ? '0' : `${(filters.offset ?? 0)+1}–${Math.min(requests.total,(filters.offset ?? 0)+(filters.limit ?? 25))}`} of {requests.total}</span>
          <button type="button" className="btn btn-secondary btn-sm" disabled={!requests.has_more}
            onClick={() => setFilters((current) => ({...current,offset:(current.offset ?? 0)+(current.limit ?? 25)}))}>
            Next <ChevronRight size={14} /></button>
        </div>
      </>}
    </Card>

    <RequestDetailDrawer requestId={selected} onClose={() => setSelected(null)} />
  </div>;
}
