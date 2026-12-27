import type {
  Analytics, BudgetData, CompareResponse, CacheEntryList, CachePolicy, CacheSearchResult, CacheStats, ChatResponse,
  ConversationDetail, ConversationList, ConversationSummary, HealthComponent, Metrics, ProviderHealth,
  ProviderInfo, Quality, RequestFilters, RequestList, RequestOptions, RequestRecord, RoutingStrategy,
  SendMessageInput, SystemHealth, SystemInfo,
} from './types';

const configuredBase=(import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000').replace(/\/$/,'');
export const API_BASE=configuredBase.endsWith('/api/v1') ? configuredBase : `${configuredBase}/api/v1`;
export const TENANT_ID=import.meta.env.VITE_TENANT_ID || 'default';
// Optional key for a backend with API_KEYS enabled. It is visible to anyone who can load the bundle,
// so only use it for internal/self-hosted dashboards; never commit a real value.
const API_KEY=import.meta.env.VITE_API_KEY || '';
export const API_KEY_CONFIGURED=Boolean(API_KEY);
export const DEFAULT_REQUEST_TIMEOUT_MS=45_000;

export class ApiError extends Error {
  status: number;
  code?: string;
  detail?: unknown;
  constructor(message: string, status: number, detail?: unknown) {
    super(message);
    this.name='ApiError';
    this.status=status;
    this.detail=detail;
    if (detail && typeof detail==='object' && 'code' in detail) {
      this.code=String((detail as Record<string, unknown>).code);
    }
  }
}

function readableDetail(detail: unknown): string {
  if (!detail) return '';
  if (typeof detail==='string') return detail;
  if (Array.isArray(detail)) {
    return detail.map((item) => {
      if (item && typeof item==='object' && 'msg' in item) return String((item as Record<string, unknown>).msg);
      return String(item);
    }).join('; ');
  }
  if (typeof detail==='object') {
    const record=detail as Record<string, unknown>;
    return String(record.message ?? record.msg ?? record.detail ?? JSON.stringify(record));
  }
  return String(detail);
}

export async function apiRequest<T>(path: string, init: RequestInit = {}, timeoutMs=DEFAULT_REQUEST_TIMEOUT_MS): Promise<T> {
  const controller=new AbortController();
  const timeout=window.setTimeout(() => controller.abort(new DOMException('Request timed out','TimeoutError')),timeoutMs);
  const outerSignal=init.signal;
  const onAbort=() => controller.abort(outerSignal?.reason);
  if (outerSignal) {
    if (outerSignal.aborted) controller.abort(outerSignal.reason);
    else outerSignal.addEventListener('abort',onAbort,{once:true});
  }
  try {
    const response=await fetch(`${API_BASE}${path}`,{
      ...init,
      signal: controller.signal,
      headers: {
        Accept: 'application/json',
        'X-Tenant-ID': TENANT_ID,
        ...(API_KEY ? {'X-API-Key': API_KEY} : {}),
        ...(init.body ? {'Content-Type': 'application/json'} : {}),
        ...(init.headers || {}),
      },
    });
    let payload: unknown=null;
    const text=await response.text();
    if (text) {
      try { payload=JSON.parse(text); } catch { payload=text; }
    }
    if (!response.ok) {
      const detail=(payload && typeof payload==='object' && 'detail' in payload)
        ? (payload as Record<string, unknown>).detail : payload;
      const message=readableDetail(detail) || `Request failed (${response.status} ${response.statusText})`.trim();
      throw new ApiError(message,response.status,detail);
    }
    return payload as T;
  } catch (error) {
    if (error instanceof ApiError) throw error;
    if (error instanceof DOMException && error.name==='AbortError') {
      throw new ApiError('Request cancelled.',0,error.message);
    }
    if (error instanceof DOMException && error.name==='TimeoutError') {
      throw new ApiError('The backend did not respond before the timeout.',0);
    }
    if (error instanceof TypeError) {
      throw new ApiError(`Cannot reach backend at ${API_BASE}. Make sure the FastAPI server is running (uvicorn app.main:app --reload).`,0);
    }
    throw new ApiError(error instanceof Error ? error.message : 'Unable to reach the backend.',0);
  } finally {
    window.clearTimeout(timeout);
    if (outerSignal) outerSignal.removeEventListener('abort',onAbort);
  }
}

export type StreamEvent =
  | {type:'model';model:string;attempt:number}
  | {type:'token';text:string}
  | {type:'reset';reason:string};

/** POST that consumes Server-Sent Events; resolves with the `done` payload, rejects with ApiError. */
export async function streamRequest<T>(path: string, body: unknown, onEvent: (event: StreamEvent) => void, signal?: AbortSignal): Promise<T> {
  let response: Response;
  try {
    response=await fetch(`${API_BASE}${path}`,{
      method:'POST',signal,body:JSON.stringify(body),
      headers:{Accept:'text/event-stream','Content-Type':'application/json','X-Tenant-ID':TENANT_ID,
        ...(API_KEY ? {'X-API-Key': API_KEY} : {})},
    });
  } catch (error) {
    if (error instanceof DOMException && error.name==='AbortError') throw new ApiError('Request cancelled.',0,error.message);
    throw new ApiError(`Cannot reach backend at ${API_BASE}. Make sure the FastAPI server is running (uvicorn app.main:app --reload).`,0);
  }
  if (!response.ok || !response.body) {
    let detail: unknown=null;
    try { const payload=await response.json(); detail=payload?.detail ?? payload; } catch { /* non-JSON error body */ }
    throw new ApiError(readableDetail(detail) || `Request failed (${response.status})`,response.status,detail);
  }
  const reader=response.body.getReader();
  const decoder=new TextDecoder();
  let buffer='';
  try {
    for (;;) {
      const {value,done}=await reader.read();
      if (done) break;
      buffer+=decoder.decode(value,{stream:true});
      let boundary;
      while ((boundary=buffer.indexOf('\n\n'))>=0) {
        const block=buffer.slice(0,boundary); buffer=buffer.slice(boundary+2);
        let event='message'; const data: string[]=[];
        for (const line of block.split('\n')) {
          if (line.startsWith('event:')) event=line.slice(6).trim();
          else if (line.startsWith('data:')) data.push(line.slice(5).replace(/^ /,''));
        }
        if (!data.length) continue;
        const payload=JSON.parse(data.join('\n'));
        if (event==='done') return payload as T;
        if (event==='error') throw new ApiError(readableDetail(payload.detail) || 'The request failed.',payload.status ?? 500,payload.detail);
        onEvent({type:event,...payload} as StreamEvent);
      }
    }
  } catch (error) {
    if (error instanceof ApiError) throw error;
    if (error instanceof DOMException && error.name==='AbortError') throw new ApiError('Request cancelled.',0,error.message);
    throw new ApiError(error instanceof Error ? error.message : 'The stream was interrupted.',0);
  } finally {
    reader.releaseLock();
  }
  throw new ApiError('The stream ended before the answer was complete.',0);
}

function queryString(params: Record<string, unknown>): string {
  const search=new URLSearchParams();
  for (const [key,value] of Object.entries(params)) {
    if (value===undefined || value===null || value==='') continue;
    search.set(key,String(value));
  }
  const text=search.toString();
  return text ? `?${text}` : '';
}

export const api={
  conversations: {
    list: (search?: string) => apiRequest<ConversationList>(`/conversations${queryString({search,limit:100})}`),
    create: (title?: string) => apiRequest<ConversationSummary>('/conversations',{method:'POST',body:JSON.stringify(title ? {title} : {})}),
    get: (id: string) => apiRequest<ConversationDetail>(`/conversations/${encodeURIComponent(id)}`),
    rename: (id: string,title: string) => apiRequest<ConversationSummary>(`/conversations/${encodeURIComponent(id)}`,{method:'PATCH',body:JSON.stringify({title})}),
    delete: (id: string) => apiRequest<{deleted: boolean}>(`/conversations/${encodeURIComponent(id)}`,{method:'DELETE'}),
    send: (id: string,input: SendMessageInput,signal?: AbortSignal) => apiRequest<ChatResponse>(`/conversations/${encodeURIComponent(id)}/messages`,{
      method:'POST',
      body:JSON.stringify({
        query:input.query,
        quality:input.quality,
        routing_strategy:input.routing_strategy,
        use_cache:input.use_cache,
        max_cost_usd:input.max_cost_usd ?? null,
      }),
      signal,
    },120_000),
    stream: (id: string,input: SendMessageInput,onEvent: (event: StreamEvent) => void,signal?: AbortSignal) =>
      streamRequest<ChatResponse>(`/conversations/${encodeURIComponent(id)}/messages/stream`,{
        query:input.query,quality:input.quality,routing_strategy:input.routing_strategy,
        use_cache:input.use_cache,max_cost_usd:input.max_cost_usd ?? null,
      },onEvent,signal),
    sendNew: async (input: SendMessageInput,signal?: AbortSignal) => {
      const conversation=await api.conversations.create();
      const response=await api.conversations.send(conversation.id,input,signal);
      return response;
    },
  },
  compare: (query: string,signal?: AbortSignal) => apiRequest<CompareResponse>('/compare',{method:'POST',body:JSON.stringify({query}),signal},120_000),
  requests: {
    list: (filters: RequestFilters) => apiRequest<RequestList>(`/requests${queryString({...filters})}`),
    get: (id: string) => apiRequest<RequestRecord>(`/requests/${encodeURIComponent(id)}`),
    options: () => apiRequest<RequestOptions>('/requests/options'),
  },
  analytics: () => apiRequest<Analytics>('/analytics'),
  metrics: () => apiRequest<Metrics>('/metrics'),
  cache: {
    stats: () => apiRequest<CacheStats>('/cache/stats'),
    policy: () => apiRequest<CachePolicy>('/cache/policy'),
    entries: (search: string,limit: number,offset: number) => apiRequest<CacheEntryList>(`/cache/entries${queryString({search,limit,offset})}`),
    search: (query: string,quality: Quality='balanced') => apiRequest<CacheSearchResult>('/cache/search',{method:'POST',body:JSON.stringify({query,quality})}),
    invalidate: (id: string) => apiRequest<{invalidated: boolean}>(`/cache/${encodeURIComponent(id)}`,{method:'DELETE'}),
  },
  providers: {
    get: () => apiRequest<ProviderInfo>('/providers'),
    test: () => apiRequest<ProviderHealth>('/providers/test',{method:'POST'}),
  },
  budget: {
    get: () => apiRequest<BudgetData>('/budget'),
    update: (input: {budget_enabled: boolean; monthly_budget_usd: number | null; max_cost_usd_per_request: number | null}) =>
      apiRequest<BudgetData>('/budget/config',{method:'PUT',body:JSON.stringify(input)}),
  },
  health: () => apiRequest<SystemHealth>('/health'),
  systemInfo: () => apiRequest<SystemInfo>('/system/info'),
};

export type { Quality, RoutingStrategy, HealthComponent };
