import { useState, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Database, RefreshCw, Search, ShieldAlert, Trash2 } from 'lucide-react';
import { api } from '../api/client';
import type { CacheCandidate, CacheEntry } from '../api/types';
import {
  Card, CardHeading, compactNumber, ConfirmDialog, EmptyState, ErrorState, InlineNote, LoadingBlock,
  MetricCard, percent, StatusBadge, statusTone, timestamp,
} from '../components/ui';

export function CachePage() {
  const queryClient=useQueryClient();
  const [searchDraft,setSearchDraft]=useState('');
  const [search,setSearch]=useState('');
  const [offset,setOffset]=useState(0);
  const [candidateQuery,setCandidateQuery]=useState('');
  const [candidates,setCandidates]=useState<CacheCandidate[] | null>(null);
  const [candidateMode,setCandidateMode]=useState<string | null>(null);
  const [invalidateTarget,setInvalidateTarget]=useState<CacheEntry | null>(null);
  const limit=25;

  const statsQuery=useQuery({queryKey:['cache-stats'],queryFn:api.cache.stats,refetchInterval:15_000});
  const policyQuery=useQuery({queryKey:['cache-policy'],queryFn:api.cache.policy,refetchInterval:30_000});
  const entriesQuery=useQuery({queryKey:['cache-entries',search,offset],queryFn: () => api.cache.entries(search,limit,offset),refetchInterval:20_000});
  const stats=statsQuery.data; const policy=policyQuery.data; const entries=entriesQuery.data;

  const searchMutation=useMutation({
    mutationFn: (query: string) => api.cache.search(query,'balanced'),
    onSuccess: (result) => { setCandidates(result.matches); setCandidateMode(result.mode); },
  });
  const invalidateMutation=useMutation({
    mutationFn: (id: string) => api.cache.invalidate(id),
    onSuccess: () => {
      setInvalidateTarget(null);
      queryClient.invalidateQueries({queryKey:['cache-entries']});
      queryClient.invalidateQueries({queryKey:['cache-stats']});
      queryClient.invalidateQueries({queryKey:['analytics']});
    },
  });

  const submitSearch=(event: FormEvent) => { event.preventDefault(); setOffset(0); setSearch(searchDraft.trim()); };
  const pages=entries ? Math.max(1,Math.ceil(entries.total/limit)) : 1;

  return <div className="page">
    <header className="page-heading">
      <div><span className="eyebrow">MANAGEMENT</span><h1>Cache Manager</h1>
        <p>Live cache-policy, entries and candidate matches. In-process counters and entries reset when the backend restarts; invalidation is tenant-scoped and requires confirmation.</p></div>
      <div className="page-actions">
        <button type="button" className="btn btn-secondary btn-sm" onClick={() => { statsQuery.refetch(); entriesQuery.refetch(); policyQuery.refetch(); }}>
          <RefreshCw size={14} className={entriesQuery.isFetching ? 'spin' : ''} /> Refresh
        </button>
      </div>
    </header>

    {statsQuery.isLoading && <LoadingBlock label="Loading cache statistics" />}
    {statsQuery.error && <ErrorState title="Cache statistics unavailable" message={statsQuery.error instanceof Error ? statsQuery.error.message : 'Could not load cache statistics.'} onRetry={() => statsQuery.refetch()} />}

    {stats && <>
      <div className="metrics-grid">
        <MetricCard label="Live cache hits" value={compactNumber(stats.hits)} note={`${compactNumber(stats.exact_hits)} exact · ${compactNumber(stats.semantic_hits)} semantic`} icon={<Database size={16} />} tone="cyan" />
        <MetricCard label="Live cache misses" value={compactNumber(stats.misses)} note="Requests that proceeded to routing" icon={<Search size={16} />} tone="blue" />
        <MetricCard label="Live hit rate" value={percent(stats.hit_rate)} note={`${compactNumber(stats.entries)} live entries`} icon={<Database size={16} />} tone="green" />
        <MetricCard label="Cache backend" value={stats.redis_available ? 'Redis' : 'In-process'} note={stats.statistics_scope.replaceAll('_',' ')} icon={<Database size={16} />} tone="violet" />
      </div>

      <div className="content-grid two-one">
        <Card>
          <CardHeading title="Semantic cache configuration" subtitle="The actual policy reported by the backend" />
          {policyQuery.isLoading && <LoadingBlock label="Loading cache policy" />}
          {policy && <div className="policy-detail">
            <div className="policy-hero">
              <StatusBadge label={policy.mode} tone={policy.mode==='exact_only' ? 'neutral' : 'blue'} />
              <StatusBadge label={policy.status.replaceAll('_',' ')} tone={statusTone(policy.status)} />
            </div>
            <div className="stat-pairs">
              <div><span>Exact cache</span><strong>{policy.exact_cache_available ? 'Enabled' : 'Disabled'}</strong></div>
              <div><span>Semantic cache</span><strong>{policy.semantic_cache_available ? 'Enabled' : 'Disabled'}</strong></div>
              <div><span>Configured experimental</span><strong>{policy.configured_enabled ? 'Yes' : 'No'}</strong></div>
              <div><span>Similarity threshold</span><strong>{policy.semantic_threshold}</strong></div>
              <div><span>TTL</span><strong>{compactNumber(policy.ttl_seconds)} seconds</strong></div>
              <div><span>Failure policy</span><strong>{policy.failure_policy.replaceAll('_',' ')}</strong></div>
              <div><span>Validator</span><strong>{policy.semantic_validator?.available===null || policy.semantic_validator?.available===undefined ? 'Disabled' : (policy.semantic_validator.available ? 'Available' : 'Unavailable')}</strong></div>
              <div><span>Redis</span><strong>{policy.redis_enabled ? policy.redis_state : 'Disabled'}</strong></div>
            </div>
            {!policy.configured_enabled && <InlineNote tone="amber"><ShieldAlert size={15} /><span>Experimental semantic reuse is disabled. Only exact normalized matches can be returned. This is not a failure; it is the configured safety policy.</span></InlineNote>}
            {policy.configured_enabled && !policy.semantic_cache_available && <InlineNote tone="amber"><ShieldAlert size={15} /><span>Semantic reuse is configured but not effective. Exact matching remains available. Check the embedding and validator status on System Health.</span></InlineNote>}
          </div>}
        </Card>

        <Card>
          <CardHeading title="Candidate preview" subtitle="Use the existing cache search API; results never fabricate a hit" />
          <form className="inline-form" onSubmit={(event) => { event.preventDefault(); if (candidateQuery.trim()) searchMutation.mutate(candidateQuery.trim()); }}>
            <input className="text-input" placeholder="Enter a query to inspect cache candidates" value={candidateQuery} onChange={(event) => setCandidateQuery(event.target.value)} />
            <button type="submit" className="btn btn-primary btn-sm" disabled={!candidateQuery.trim() || searchMutation.isPending}>{searchMutation.isPending ? 'Searching…' : 'Search'}</button>
          </form>
          {searchMutation.error && <p className="form-error">{searchMutation.error instanceof Error ? searchMutation.error.message : 'Cache search failed.'}</p>}
          {candidates && <div className="candidate-list">
            <p className="fine-print">Mode: <strong>{candidateMode ?? 'unknown'}</strong> · {candidates.length} candidate(s)</p>
            {candidates.length===0 ? <EmptyState title="No cache candidates" description="No stored entry matched the shown query policy." /> :
              candidates.map((candidate) => <div className="candidate-row" key={candidate.cache_id}>
                <div><strong>{candidate.query}</strong><small>{candidate.model ?? 'Model not available'} · similarity {Number(candidate.similarity).toFixed(4)}</small></div>
                <span className="badge-soft">{candidate.cache_type ?? 'exact'}</span>
              </div>)}
          </div>}
        </Card>
      </div>
    </>}

    <Card>
      <CardHeading title="Cache entries" subtitle={entries ? `${entries.total} tenant-scoped entries` : 'Tenant-scoped entries'} action={
        <form className="inline-form compact" onSubmit={submitSearch}>
          <input className="text-input" placeholder="Search entries" value={searchDraft} onChange={(event) => setSearchDraft(event.target.value)} aria-label="Search cache entries" />
          <button type="submit" className="btn btn-secondary btn-sm"><Search size={14} /> Search</button>
        </form>} />
      {entriesQuery.isLoading && <LoadingBlock label="Loading cache entries" />}
      {entriesQuery.error && <ErrorState title="Cache entries unavailable" message={entriesQuery.error instanceof Error ? entriesQuery.error.message : 'Could not load cache entries.'} onRetry={() => entriesQuery.refetch()} />}
      {entries && entries.items.length===0 && <EmptyState title={search ? 'No matching entries' : 'No cache entries yet'} description={search ? 'Try a different entry search.' : 'A generated answer is stored after a successful, cache-safe request.'} />}
      {entries && entries.items.length>0 && <>
        <div className="table-scroll"><table className="data-table">
          <thead><tr><th>Query</th><th>Type</th><th>Model</th><th>Quality</th><th>Provider</th><th>Metadata</th><th>Created</th><th>Expires</th><th>Action</th></tr></thead>
          <tbody>{entries.items.map((entry) => <tr key={entry.cache_id}>
            <td className="truncate-cell" title={entry.query}><strong>{entry.query}</strong><small className="cell-subtitle">{entry.response_preview}</small></td>
            <td><StatusBadge label={entry.cache_type==='semantic' ? 'Semantic-eligible' : 'Exact only'} tone={entry.cache_type==='semantic' ? 'cyan' : 'neutral'} /></td>
            <td className="mono-nowrap">{entry.model ?? 'Not available'}</td><td>{entry.quality}</td><td>{entry.provider==='mock' ? 'MockProvider' : entry.provider}</td>
            <td className="mono-nowrap">{Object.keys(entry.metadata).length ? JSON.stringify(entry.metadata) : '{}'}</td>
            <td className="mono-nowrap">{timestamp(entry.created_at)}</td>
            <td className="mono-nowrap">{timestamp(entry.expires_at)}<small className="cell-subtitle">{Math.round(entry.ttl_remaining_seconds/60)} min left</small></td>
            <td><button type="button" className="icon-button danger" title="Invalidate entry" aria-label={`Invalidate cache entry ${entry.cache_id}`} onClick={() => setInvalidateTarget(entry)}><Trash2 size={14} /></button></td>
          </tr>)}</tbody>
        </table></div>
        <div className="pagination">
          <button type="button" className="btn btn-secondary btn-sm" disabled={offset<=0} onClick={() => setOffset(Math.max(0,offset-limit))}>Previous</button>
          <span>Page {Math.floor(offset/limit)+1} of {pages}</span>
          <button type="button" className="btn btn-secondary btn-sm" disabled={offset+limit>=entries.total} onClick={() => setOffset(offset+limit)}>Next</button>
        </div>
      </>}
      {entries && <p className="fine-print">Entries are tenant-scoped. The “semantic-eligible” label means an embedding exists for that entry; it does not mean a semantic hit has occurred. Exact cache hits are always labelled by the backend response.</p>}
    </Card>

    <ConfirmDialog open={!!invalidateTarget} title="Invalidate cache entry?"
      description={`Remove the entry for “${invalidateTarget?.query ?? ''}”? Future identical queries will miss the cache and may call a model.`}
      confirmLabel="Invalidate entry" danger busy={invalidateMutation.isPending}
      onCancel={() => setInvalidateTarget(null)}
      onConfirm={() => { if (invalidateTarget) invalidateMutation.mutate(invalidateTarget.cache_id); }} />
  </div>;
}
