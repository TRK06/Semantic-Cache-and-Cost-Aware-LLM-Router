export interface ConversationSummary {
  id: string;
  title: string;
  preview: string | null;
  message_count: number;
  created_at: string | null;
  updated_at: string | null;
}

export interface ConversationList {
  items: ConversationSummary[];
  total: number;
  limit: number;
  offset: number;
}

export interface RoutingInfo {
  selected_model?: string;
  reason?: string;
  complexity?: string;
  estimated_cost_usd?: number;
  fallback_model?: string | null;
  strategy?: string;
  budget_type?: string;
  max_cost_usd?: number;
  minimum_estimated_cost_usd?: number;
  [key: string]: unknown;
}

export interface ConversationContext {
  included: boolean;
  message_count: number;
  cache_bypassed_for_context: boolean;
  context_max_chars?: number;
}

export interface Execution {
  request_id: string;
  answer?: string;
  model: string | null;
  provider?: string | null;
  cache_hit: boolean;
  cache_type: string | null;
  cache_entry_id?: string | null;
  similarity?: number | null;
  semantic_validation_score?: number | null;
  input_tokens: number;
  output_tokens: number;
  estimated_cost_usd: number;
  actual_cost_usd: number | null;
  estimated_savings_usd: number;
  pricing_version?: string | null;
  pricing_rule?: string | null;
  usage_source?: string | null;
  latency_ms: number;
  routing?: RoutingInfo;
  status: string;
  conversation_context?: ConversationContext;
}

export interface ChatMessage {
  id: string;
  conversation_id: string;
  role: 'user' | 'assistant';
  content: string;
  request_id: string | null;
  execution: Execution | Record<string, never>;
  created_at: string | null;
}

export interface ConversationDetail extends ConversationSummary {
  messages: ChatMessage[];
}

export interface ChatResponse {
  conversation: ConversationSummary;
  user_message: ChatMessage;
  assistant_message: ChatMessage;
  execution: Execution;
}

export interface RequestRecord {
  request_id: string;
  id: string;
  timestamp: string | null;
  status: string;
  error: string | null;
  query_preview: string | null;
  provider: string | null;
  model: string | null;
  selected_model: string | null;
  routing_strategy: string | null;
  routing_reason: string | null;
  routing: RoutingInfo;
  fallback_model: string | null;
  cache_hit: boolean;
  cache_type: string | null;
  cache_entry_id: string | null;
  similarity: number | null;
  semantic_validation_score: number | null;
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
  usage_source: string | null;
  estimated_cost_usd: number;
  actual_cost_usd: number | null;
  estimated_savings_usd: number;
  pricing_version: string | null;
  pricing_rule: string | null;
  latency_ms: number;
  embedding_ms: number;
  cache_lookup_ms: number;
  llm_ms: number;
  conversation_id: string | null;
  cache_explanation: string;
}

export interface RequestList {
  items: RequestRecord[];
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
}

export interface RequestOptions {
  models: string[];
  providers: string[];
  statuses: string[];
}

export interface ModelUsage {
  requests: number;
  cost_usd: number;
  estimated_cost_usd: number;
  actual_cost_usd?: number;
  avg_latency_ms: number;
}

export interface ProviderUsage {
  requests: number;
  estimated_cost_usd: number;
}

export interface DailyPoint {
  date: string;
  requests: number;
  cache_hits: number;
  estimated_cost_usd: number;
  cache_hit_rate: number;
  avg_latency_ms: number;
  input_tokens: number;
  output_tokens: number;
  estimated_savings_usd: number;
  cache_savings_usd: number;
  routing_savings_usd: number;
}

export interface SavingsSummary {
  baseline_model: string;
  baseline_cost_usd: number;
  actual_estimated_cost_usd: number;
  total_savings_usd: number;
  cache_savings_usd: number;
  routing_savings_usd: number;
  savings_percent: number;
}

export interface CacheSafetyCounters {
  exact_hits: number;
  semantic_hits: number;
  intent_rejected: number;
  validator_rejected: number;
  validator_errors: number;
  semantic_disabled: number;
}

export interface SemanticPolicy {
  mode: string;
  configured_enabled: boolean;
  effective_semantic_enabled: boolean;
  status: string;
  failure_policy: string;
  intent_conflict_guard?: string;
  validator_required: boolean;
  semantic_threshold: number;
  semantic_validator: {
    enabled?: boolean;
    available?: boolean | null;
    model?: string;
    failure_policy?: string;
    error?: string | null;
  };
}

export interface Analytics {
  savings: SavingsSummary;
  total_requests: number;
  successful_requests: number;
  failed_requests: number;
  status_counts: Record<string, number>;
  total_llm_cost_usd: number;
  estimated_cost_usd: number;
  actual_cost_usd: number | null;
  actual_cost_coverage_requests: number;
  estimated_savings_usd: number;
  savings_label: string;
  cache_hits: number;
  cache_misses: number;
  cache_hit_rate: number;
  cache_precision?: number | null;
  cache_precision_note?: string;
  avg_latency_ms: number;
  p50_latency_ms: number;
  p95_latency_ms: number;
  error_rate: number;
  total_input_tokens: number;
  total_output_tokens: number;
  total_tokens: number;
  model_usage: Record<string, ModelUsage>;
  provider_usage: Record<string, ProviderUsage>;
  latest_aggregates: Array<{
    timestamp: string;
    requests: number;
    cache_hits: number;
    estimated_cost_usd: number;
    cache_hit_rate: number;
    avg_latency_ms: number;
  }>;
  daily: DailyPoint[];
  recent_requests: RequestRecord[];
  semantic_cache_policy: SemanticPolicy | null;
  cache_safety_counters: CacheSafetyCounters;
  cache_analytics: CacheSafetyCounters & {
    cache_hits: number;
    cache_misses: number;
    cache_hit_rate: number;
    entries: number;
    backend: string;
    redis_state?: string | null;
    scope?: string;
    semantic_cache_policy?: SemanticPolicy | null;
  };
  budget_accounting: BudgetStats;
  unknown_model_pricing_requests: number;
  missing_or_partial_provider_usage_requests: number;
  measurement: string;
}

export interface Metrics {
  requests: number;
  estimated_cost_usd: number;
  actual_cost_usd: number | null;
  actual_cost_coverage_requests: number;
  estimated_savings_usd: number;
  cache_hits: number;
  cache_misses: number;
  hit_rate: number;
  avg_latency_ms: number;
  p95_latency_ms: number;
  error_rate: number;
  measurement: string;
}

export interface BudgetStats {
  period: string;
  spent_estimated_usd: number;
  outstanding_reserved_usd: number;
  outstanding_reservations: number;
  expired_reservations: number;
  expired_reserved_usd: number;
  available_usd: number | null;
}

export interface BudgetConfig {
  tenant_id: string;
  budget_enabled: boolean;
  monthly_budget_usd: number | null;
  max_cost_usd_per_request: number | null;
  source: string;
}

export interface BudgetData extends BudgetStats {
  config: BudgetConfig;
  effective_monthly_cap_usd: number | null;
  per_request_max_cost_usd: number | null;
  utilization: number | null;
  remaining_estimated_usd: number | null;
  budget_rejection_events: number;
  recent_budget_rejections: RequestRecord[];
  reconciliation_failures_process_total: number;
}

export interface CacheStats {
  hits: number;
  misses: number;
  exact_hits: number;
  semantic_hits: number;
  hit_rate: number;
  entries: number;
  redis_available: boolean;
  statistics_scope: string;
  global_complete: boolean;
  redis_state: string;
  redis_error: string | null;
  embedding_backend: string;
  embedding_error: string | null;
  threshold: number;
  semantic_validator: SemanticPolicy['semantic_validator'];
  semantic_cache_policy: SemanticPolicy;
  intent_rejected: number;
  validator_rejected: number;
  validator_errors: number;
  semantic_disabled: number;
}

export interface CacheEntry {
  cache_id: string;
  query: string;
  response_preview: string;
  model: string | null;
  quality: string;
  provider: string;
  metadata: Record<string, unknown>;
  cache_type: 'exact' | 'semantic';
  semantic_eligible: boolean;
  created_at: string;
  expires_at: string;
  ttl_remaining_seconds: number;
  source: string;
}

export interface CacheEntryList {
  items: CacheEntry[];
  total: number;
  limit: number;
  offset: number;
  redis_available: boolean;
  redis_state: string;
  semantic_cache_policy: SemanticPolicy;
}

export interface CacheCandidate {
  cache_id: string;
  query: string;
  response?: string;
  model: string | null;
  similarity: number;
  cache_type?: string;
  created_at?: number;
  expires_at?: number;
}

export interface CacheSearchResult {
  matches: CacheCandidate[];
  threshold: number;
  mode: string;
}

export interface CachePolicy {
  mode: string;
  configured_enabled: boolean;
  effective_semantic_enabled: boolean;
  status: string;
  failure_policy: string;
  intent_conflict_guard: string;
  validator_required: boolean;
  semantic_threshold: number;
  semantic_validator: SemanticPolicy['semantic_validator'];
  cache_enabled: boolean;
  ttl_seconds: number;
  redis_enabled: boolean;
  redis_state: string;
  exact_cache_available: boolean;
  semantic_cache_available: boolean;
}

export interface ProviderModel {
  name: string;
  tier: string;
  capability_rank: number;
  input_price_per_million: number;
  output_price_per_million: number;
  pricing_version: string;
  role: string;
}

export interface ProviderHealth {
  provider: string;
  provider_class: string;
  mode: string;
  status: 'connected' | 'configuration_required' | 'unavailable';
  label: string;
  detail: string;
  authenticated_request: boolean;
  checked_at: number;
}

export interface ProviderInfo {
  provider: string;
  provider_class: string;
  mode: string;
  api_base: string;
  api_key_configured: boolean;
  models: ProviderModel[];
  routing: {
    default_strategy: string;
    quality_options: string[];
    fallback_model: string | null;
    request_quality_controls_router: boolean;
  };
  pricing_version: string;
  semantic_cache_policy: SemanticPolicy;
  note: string;
  health: ProviderHealth;
}

export interface HealthComponent {
  component: string;
  status: string;
  label: string;
  detail: string;
  provider?: string;
  mode?: string;
}

export interface SystemHealth {
  status: string;
  database: string;
  database_status: string;
  redis: string;
  embedding_backend: string;
  embedding: {
    backend: string;
    provider_configured: string;
    model: string;
    dimensions: number;
    available: boolean;
    error: string | null;
  };
  embedding_error: string | null;
  provider: string;
  provider_mode: string;
  provider_health: ProviderHealth;
  semantic_cache_policy: SemanticPolicy;
  semantic_validator: SemanticPolicy['semantic_validator'];
  components: HealthComponent[];
  analytics_api: string;
  checked_at: number;
}

export interface SystemInfo {
  app_name: string;
  environment: string;
  database_driver: string;
  redis_enabled: boolean;
  cache_enabled: boolean;
  cache_ttl_seconds: number;
  semantic_threshold: number;
  semantic_cache_policy: SemanticPolicy;
  embedding: SystemHealth['embedding'];
  pricing_version: string;
  rate_limit_per_minute: number;
  request_timeout_seconds: number;
  conversation_context_messages: number;
  conversation_context_max_chars: number;
  tenant_header: string;
  provider: {
    provider: string;
    provider_class: string;
    mode: string;
    api_key_configured: boolean;
  };
}

export type Quality = 'economy' | 'balanced' | 'high';
export type RoutingStrategy = 'rules' | 'scoring';

export interface SendMessageInput {
  query: string;
  quality: Quality;
  routing_strategy: RoutingStrategy;
  use_cache: boolean;
  max_cost_usd?: number | null;
}

export interface RequestFilters {
  search?: string;
  model?: string;
  provider?: string;
  status?: string;
  cache_result?: string;
  date_from?: string;
  date_to?: string;
  conversation_id?: string;
  limit?: number;
  offset?: number;
}

export interface CompareResult {
  model: string;
  status: 'success' | 'error' | 'budget_exceeded';
  error?: string;
  answer?: string;
  returned_model?: string;
  provider?: string;
  request_id?: string;
  input_tokens?: number;
  output_tokens?: number;
  estimated_cost_usd?: number;
  actual_cost_usd?: number | null;
  usage_source?: string;
  latency_ms?: number;
}

export interface CompareResponse {
  query: string;
  results: CompareResult[];
  summary: {
    cheapest_model: string;
    fastest_model: string;
    cost_difference_usd: number;
    savings_percent: number;
    cost_ratio: number | null;
  } | null;
}
