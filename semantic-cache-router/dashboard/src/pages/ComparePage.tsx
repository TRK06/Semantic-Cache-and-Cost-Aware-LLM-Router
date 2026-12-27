import { useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Coins, GitCompareArrows, Timer, Trophy, Zap } from 'lucide-react';
import { api } from '../api/client';
import type { CompareResult } from '../api/types';
import { Markdown } from '../components/Markdown';
import { Card, ErrorState, InlineNote, money, ms, numberText, StatusBadge } from '../components/ui';

const EXAMPLES=[
  'Explain the difference between a process and a thread.',
  'Write a haiku about caching.',
  'What are three risks of serving cached LLM answers?',
];

function ResultCard({result,cheapest,fastest}: {result: CompareResult;cheapest: boolean;fastest: boolean}) {
  return <Card className="compare-card">
    <div className="compare-card-head">
      <div><span className="eyebrow">MODEL</span><h2 className="mono">{result.model}</h2></div>
      <div className="compare-badges">
        {cheapest && <StatusBadge label="Cheapest" tone="green" />}
        {fastest && <StatusBadge label="Fastest" tone="cyan" />}
        {result.status!=='success' && <StatusBadge label={result.status==='budget_exceeded' ? 'Over budget' : 'Failed'} tone="red" />}
      </div>
    </div>
    {result.status==='success' ? <>
      <div className="compare-stats">
        <div><Coins size={14} /><span>Est. cost</span><strong>{money(result.estimated_cost_usd,6)}</strong></div>
        <div><Timer size={14} /><span>Latency</span><strong>{ms(result.latency_ms)}</strong></div>
        <div><Zap size={14} /><span>Tokens in/out</span><strong>{numberText(result.input_tokens)} / {numberText(result.output_tokens)}</strong></div>
      </div>
      <div className="compare-answer"><Markdown content={result.answer ?? ''} /></div>
      {result.provider==='mock' && <p className="fine-print">Demo mode: this is a placeholder, not a real model answer.</p>}
    </> : <InlineNote tone="amber"><span>{result.error}</span></InlineNote>}
  </Card>;
}

export function ComparePage() {
  const [query,setQuery]=useState('');
  const queryClient=useQueryClient();
  const mutation=useMutation({
    mutationFn: (q: string) => api.compare(q),
    onSuccess: () => { queryClient.invalidateQueries({queryKey:['analytics']}); queryClient.invalidateQueries({queryKey:['budget']}); },
  });
  const data=mutation.data;
  const summary=data?.summary;
  const submit=(q: string) => { const text=q.trim(); if (text && !mutation.isPending) { setQuery(text); mutation.mutate(text); } };

  return <div className="page">
    <header className="page-heading">
      <div><span className="eyebrow">WORKSPACE</span><h1>Compare Models</h1>
        <p>Ask one question and see each configured model's answer, cost and speed side by side. Every call is budgeted and appears in Request History.</p></div>
    </header>

    <Card>
      <form className="compare-form" onSubmit={(event) => { event.preventDefault(); submit(query); }}>
        <textarea value={query} onChange={(event) => setQuery(event.target.value)} rows={3} maxLength={12000}
          placeholder="Ask a question to send to every model…" aria-label="Question to compare"
          onKeyDown={(event) => { if (event.key==='Enter' && !event.shiftKey) { event.preventDefault(); submit(query); } }} />
        <div className="compare-form-row">
          <div className="compare-examples">{EXAMPLES.map((example) =>
            <button type="button" key={example} className="chip-button" onClick={() => submit(example)} disabled={mutation.isPending}>{example}</button>)}</div>
          <button type="submit" className="btn btn-primary" disabled={!query.trim() || mutation.isPending}>
            <GitCompareArrows size={15} /> {mutation.isPending ? 'Comparing…' : 'Compare'}
          </button>
        </div>
      </form>
    </Card>

    {mutation.error && <ErrorState title="Comparison failed" message={mutation.error instanceof Error ? mutation.error.message : 'The comparison failed.'} />}

    {summary && <div className="compare-summary">
      <Trophy size={20} />
      <div><strong>Routing this question to <span className="mono">{summary.cheapest_model}</span> saves {summary.savings_percent.toFixed(1)}%</strong>
        <p>{money(summary.cost_difference_usd,6)} less per request{summary.cost_ratio ? ` · the most expensive model costs ${summary.cost_ratio}× as much` : ''}. Compare the answers below to judge whether the quality difference is worth it.</p></div>
    </div>}

    {mutation.isPending && <div className="compare-grid">{[0,1].map((i) => <Card key={i} className="compare-card skeleton-card"><div className="skeleton-line wide" /><div className="skeleton-line" /><div className="skeleton-line" /></Card>)}</div>}

    {data && !mutation.isPending && <div className="compare-grid">
      {data.results.map((result) => <ResultCard key={result.model} result={result}
        cheapest={summary?.cheapest_model===result.model && data.results.length>1}
        fastest={summary?.fastest_model===result.model && data.results.length>1} />)}
    </div>}
  </div>;
}
