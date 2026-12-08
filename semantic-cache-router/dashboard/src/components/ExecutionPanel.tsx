import type { ReactNode } from 'react';
import type { Execution, RequestRecord } from '../api/types';
import { money, ms, numberText, statusTone, StatusBadge, timestamp } from './ui';

function Field({label,children,mono=false}: {label: string;children: ReactNode;mono?: boolean}) {
  return <div className="detail-field">
    <span>{label}</span>
    <strong className={mono ? 'mono' : ''}>{children ?? 'Not available'}</strong>
  </div>;
}

function Section({title,children,tag}: {title: string;children: ReactNode;tag?: string}) {
  return <section className="detail-section">
    <div className="detail-section-heading"><h3>{title}</h3>{tag && <span>{tag}</span>}</div>
    <div className="detail-grid">{children}</div>
  </section>;
}

function valueOr(value: string | number | null | undefined): string {
  return value===null || value===undefined || value==='' ? 'Not available' : String(value);
}

export function ExecutionPanel({execution,request,timestamp:at}: {
  execution?: Execution | null;
  request?: RequestRecord | null;
  timestamp?: string | null;
}) {
  const data: Partial<Execution> = execution ?? (request ? {
    request_id: request.request_id,
    model: request.model,
    provider: request.provider,
    cache_hit: request.cache_hit,
    cache_type: request.cache_type,
    cache_entry_id: request.cache_entry_id,
    similarity: request.similarity,
    semantic_validation_score: request.semantic_validation_score,
    input_tokens: request.input_tokens,
    output_tokens: request.output_tokens,
    estimated_cost_usd: request.estimated_cost_usd,
    actual_cost_usd: request.actual_cost_usd,
    estimated_savings_usd: request.estimated_savings_usd,
    pricing_version: request.pricing_version,
    pricing_rule: request.pricing_rule,
    usage_source: request.usage_source,
    latency_ms: request.latency_ms,
    routing: request.routing,
    status: request.status,
  } : {});
  const requestId=data.request_id ?? request?.request_id;
  const atValue=at ?? request?.timestamp ?? null;
  const isMock=data.provider==='mock';
  const reason=data.routing?.reason ?? request?.routing_reason ?? null;
  const strategy=data.routing?.strategy ?? request?.routing_strategy ?? null;
  const fallback=data.routing?.fallback_model ?? request?.fallback_model ?? null;
  const semanticNote=data.cache_hit
    ? `No new model generation occurred. The answer was served from the ${data.cache_type ?? 'cache'} cache.`
    : 'A new model generation was performed for this request.';
  return <div className="execution-panel">
    <div className={`execution-summary ${data.cache_hit ? 'cache-hit' : 'generated'}`}>
      <div>
        <span className="execution-kicker">{data.cache_hit ? 'CACHE RESPONSE' : 'MODEL GENERATION'}</span>
        <strong>{data.cache_hit ? 'No new tokens or generation cost' : `${valueOr(data.model)} generated this answer`}</strong>
      </div>
      {request && <StatusBadge label={request.status} tone={statusTone(request.status)} />}
    </div>

    <Section title="Request">
      <Field label="Request ID" mono>{valueOr(requestId)}</Field>
      <Field label="Timestamp">{timestamp(atValue)}</Field>
      <Field label="Status">{valueOr(data.status ?? request?.status)}</Field>
      <Field label="Conversation">{valueOr(request?.conversation_id ?? (execution?.conversation_context?.included ? 'Context included' : null))}</Field>
    </Section>

    <Section title="Provider and model">
      <Field label="Provider">
        {isMock ? 'MockProvider' : valueOr(data.provider)}
        {isMock && <small className="field-note">Mock responses only; no real external LLM call.</small>}
      </Field>
      <Field label="Selected model" mono>{valueOr(data.model)}</Field>
      <Field label="Routing strategy">{valueOr(strategy)}</Field>
      <Field label="Routing reason">{valueOr(reason)}</Field>
      <Field label="Fallback model">{fallback ? String(fallback) : 'Not used'}</Field>
      <Field label="Complexity">{valueOr(data.routing?.complexity)}</Field>
    </Section>

    <Section title="Cache">
      <Field label="Result">{data.cache_hit ? 'Hit' : 'Miss'}</Field>
      <Field label="Cache type">{data.cache_hit ? valueOr(data.cache_type) : 'Not available (miss)'}</Field>
      <Field label="Cache entry ID" mono>{data.cache_entry_id ? String(data.cache_entry_id) : 'Not available'}</Field>
      <Field label="Similarity score">{data.similarity===null || data.similarity===undefined ? 'Not applicable' : Number(data.similarity).toFixed(4)}</Field>
      <Field label="Semantic validation score">{data.semantic_validation_score===null || data.semantic_validation_score===undefined ? 'Not available' : Number(data.semantic_validation_score).toFixed(4)}</Field>
      <Field label="Meaning">{semanticNote}</Field>
    </Section>

    <Section title="Usage">
      <Field label="Input tokens">{numberText(data.input_tokens)}</Field>
      <Field label="Output tokens">{numberText(data.output_tokens)}</Field>
      <Field label="Total tokens">{numberText((data.input_tokens ?? 0)+(data.output_tokens ?? 0))}</Field>
      <Field label="Usage source">{valueOr(data.usage_source)}</Field>
      <Field label="Estimated cost">{money(data.estimated_cost_usd ?? null)}</Field>
      <Field label="Provider-reported actual cost">
        {data.actual_cost_usd===null || data.actual_cost_usd===undefined
          ? <span>Not available <small className="field-note">Provider did not return an explicit USD amount.</small></span>
          : money(data.actual_cost_usd)}
      </Field>
      <Field label="Estimated savings">{money(data.estimated_savings_usd ?? null)}</Field>
      <Field label="Latency">{ms(data.latency_ms ?? null)}</Field>
      <Field label="Pricing provenance">{valueOr(data.pricing_rule)} <small className="field-note">Version {valueOr(data.pricing_version)}</small></Field>
    </Section>

    {execution?.conversation_context && <Section title="Conversation context" tag={execution.conversation_context.included ? 'INCLUDED' : 'FIRST TURN'}>
      <Field label="Prior messages used">{numberText(execution.conversation_context.message_count)}</Field>
      <Field label="Cache handling">{execution.conversation_context.cache_bypassed_for_context
        ? 'Cache bypassed for this contextual follow-up.'
        : 'Normal cache policy applied.'}</Field>
      <Field label="Context limit">{execution.conversation_context.context_max_chars ? `${numberText(execution.conversation_context.context_max_chars)} characters` : 'Not available'}</Field>
    </Section>}

    {request && <Section title="Timing breakdown">
      <Field label="Embedding">{ms(request.embedding_ms)}</Field>
      <Field label="Cache lookup">{ms(request.cache_lookup_ms)}</Field>
      <Field label="Model call">{ms(request.llm_ms)}</Field>
      <Field label="Total">{ms(request.latency_ms)}</Field>
    </Section>}

    {!execution && !request && <p className="detail-empty">No execution telemetry is available for this message.</p>}
  </div>;
}
