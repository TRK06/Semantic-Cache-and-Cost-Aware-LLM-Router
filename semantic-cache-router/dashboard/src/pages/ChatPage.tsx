import { useEffect, useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  ArrowUp, Bot, ChevronDown, CircleStop, Copy, Info, RefreshCw, Sparkles, User, Zap,
} from 'lucide-react';
import { api, ApiError, type StreamEvent } from '../api/client';
import type { ChatMessage, ConversationDetail, Execution, Quality, RoutingStrategy, SendMessageInput } from '../api/types';
import { useChatPreferences } from '../prefs';
import { navigate } from '../router';
import { Markdown } from '../components/Markdown';
import { ExecutionPanel } from '../components/ExecutionPanel';
import { Drawer, EmptyState, ErrorState, InlineNote, LoadingBlock, StatusBadge, timeOnly, timestamp } from '../components/ui';

function isExecution(value: ChatMessage['execution']): value is Execution {
  return !!value && typeof value==='object' && 'request_id' in value;
}

function AssistantMeta({message,onInspect}: {message: ChatMessage;onInspect: () => void}) {
  const execution=isExecution(message.execution) ? message.execution : null;
  return <div className="assistant-meta-line">
    <span className="assistant-meta-item"><Bot size={13} />{execution?.model ?? 'Model not available'}</span>
    <span className="assistant-meta-item">{execution?.provider==='mock' ? 'MockProvider' : (execution?.provider ?? 'Provider not available')}</span>
    {execution && <StatusBadge label={
      execution.cache_hit ? (execution.cache_type==='semantic' ? 'Semantic cache hit' : 'Exact cache hit') : (execution.provider==='mock' ? 'Demo placeholder' : 'Model generated')
    } tone={execution.cache_hit ? 'cyan' : 'blue'} />}
    {execution && <span className="assistant-meta-item">{Math.round(execution.latency_ms)} ms</span>}
    <button type="button" className="inspect-button" onClick={onInspect}><Info size={13} /> How was this answered?</button>
  </div>;
}

function ChatBubble({message,onRetry,onInspect,retryDisabled}: {
  message: ChatMessage;onRetry: (query: string) => void;onInspect: () => void;retryDisabled: boolean;
}) {
  const assistant=message.role==='assistant';
  const execution=isExecution(message.execution) ? message.execution : null;
  // Surface the real answer text in the chat bubble where the response is generated.
  // Prefer the stored message content, fall back to the execution answer, and show a
  // clear placeholder if neither is available so the answer is never silently missing.
  const answerText=(message.content || '').trim()
    ? message.content
    : (execution?.answer?.trim() ? execution.answer : '');
  const hasAnswer=answerText.length>0;
  return <article className={`message-row ${assistant ? 'assistant' : 'user'}`}>
    <div className="message-avatar" aria-hidden="true">{assistant ? <Sparkles size={16} /> : <User size={15} />}</div>
    <div className="message-column">
      <div className="message-bubble">
        {assistant
          ? hasAnswer
            ? <Markdown content={answerText} />
            : <p className="user-text" style={{color:'var(--faint)'}}>(No answer text captured for this response.)</p>
          : <p className="user-text">{message.content}</p>}
      </div>
      {assistant ? <AssistantMeta message={message} onInspect={onInspect} /> : <div className="message-time">{timeOnly(message.created_at)}</div>}
      {assistant && <div className="message-actions">
        <button type="button" className="message-action" onClick={() => navigator.clipboard?.writeText(message.content).catch(() => undefined)}>
          <Copy size={13} /> Copy
        </button>
        <button type="button" className="message-action" onClick={() => onRetry('')} disabled={retryDisabled}>
          <RefreshCw size={13} /> Retry
        </button>
      </div>}
    </div>
  </article>;
}

function ExecutionDrawer({open,onClose,requestId,execution,at}: {
  open: boolean;onClose: () => void;requestId: string | null;execution?: Execution | null;at?: string | null;
}) {
  const requestQuery=useQuery({
    queryKey:['request',requestId],
    queryFn: () => api.requests.get(requestId!),
    enabled: open && !!requestId,
    retry: 1,
  });
  return <Drawer open={open} onClose={onClose} title="Execution details" subtitle="Sourced from the persisted backend response and telemetry.">
    {requestQuery.isLoading && <LoadingBlock label="Loading request telemetry" />}
    {requestQuery.error && !execution && <ErrorState title="Request telemetry unavailable" message={requestQuery.error instanceof Error ? requestQuery.error.message : 'Could not load request details.'} onRetry={() => requestQuery.refetch()} />}
    <ExecutionPanel execution={execution} request={requestQuery.data ?? null} timestamp={at} />
  </Drawer>;
}

function Composer({onSend,busy,onStop}: {
  onSend: (input: SendMessageInput) => void;busy: boolean;onStop: () => void;
}) {
  const [prefs,setPrefs]=useChatPreferences();
  const [text,setText]=useState('');
  const [advanced,setAdvanced]=useState(false);
  const [maxCost,setMaxCost]=useState('');
  const textareaRef=useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    const element=textareaRef.current;
    if (!element) return;
    element.style.height='0px';
    element.style.height=`${Math.min(220,Math.max(40,element.scrollHeight))}px`;
  },[text]);

  const submit=() => {
    const query=text.trim();
    if (!query || busy) return;
    const parsed=maxCost.trim()==='' ? null : Number(maxCost);
    if (parsed!==null && (!Number.isFinite(parsed) || parsed<=0)) return;
    onSend({query,quality:prefs.quality,routing_strategy:prefs.routingStrategy,use_cache:prefs.useCache,max_cost_usd:parsed});
    setText('');
  };

  return <div className="composer-wrap">
    <div className="composer">
      <div className="composer-selector-row">
        <div className="quality-selector" role="group" aria-label="Answer quality">
          {(['economy','balanced','high'] as Quality[]).map((quality) => <button key={quality} type="button"
            className={prefs.quality===quality ? 'active' : ''}
            aria-pressed={prefs.quality===quality}
            onClick={() => setPrefs({...prefs,quality})}>{quality}</button>)}
        </div>
        <button type="button" className="advanced-toggle" aria-expanded={advanced} onClick={() => setAdvanced((value) => !value)}>
          Advanced <ChevronDown size={13} className={advanced ? 'rotated' : ''} />
        </button>
      </div>
      {advanced && <div className="advanced-composer">
        <label>Routing strategy
          <select value={prefs.routingStrategy} aria-label="Routing strategy" onChange={(event) => setPrefs({...prefs,routingStrategy:event.target.value as RoutingStrategy})}>
            <option value="rules">Rules</option><option value="scoring">Scoring</option>
          </select>
        </label>
        <label className="checkbox-label"><input type="checkbox" checked={prefs.useCache} onChange={(event) => setPrefs({...prefs,useCache:event.target.checked})} /> Use cache</label>
        <label>Max cost per request (USD)
          <input inputMode="decimal" placeholder="No limit" value={maxCost} onChange={(event) => setMaxCost(event.target.value)} />
        </label>
        <p>Routing is decided by the backend. These controls only express the request policy.</p>
      </div>}
      <div className="composer-input-row">
        <textarea ref={textareaRef} value={text} rows={1} placeholder="Message the router…"
          aria-label="Chat message" onChange={(event) => setText(event.target.value)}
          onKeyDown={(event) => {
            if (event.key==='Enter' && !event.shiftKey) { event.preventDefault(); submit(); }
          }} />
        {busy
          ? <button type="button" className="send-button stop" onClick={onStop} aria-label="Stop generation"><CircleStop size={18} /></button>
          : <button type="button" className="send-button" onClick={submit} disabled={!text.trim()} aria-label="Send message"><ArrowUp size={19} /></button>}
      </div>
    </div>
    <p className="composer-hint">Enter to send · Shift+Enter for a new line · Answers come from the LLM provider configured in the backend.</p>
  </div>;
}

function ProviderNotice() {
  const healthQuery=useQuery({queryKey:['health'],queryFn:api.health,staleTime:15_000});
  const health=healthQuery.data;
  if (!health) return null;
  if (health.provider_mode==='mock') {
    return <div className="chat-provider-notice"><InlineNote tone="amber">
      <span><strong>Demo mode: replies are placeholders, not real answers.</strong> No AI model is connected. In the backend
      <code>.env</code> set <code>LLM_PROVIDER=openai</code> plus <code>LLM_API_KEY</code>, or point <code>LLM_API_BASE</code> at a
      local server such as Ollama (<code>http://localhost:11434/v1</code>), then restart the API.</span>
    </InlineNote></div>;
  }
  if (health.provider_health.status!=='connected') {
    return <div className="chat-provider-notice"><InlineNote tone="amber">
      <span><strong>The AI model can't answer right now ({health.provider_health.label}).</strong> {health.provider_health.detail}</span>
    </InlineNote></div>;
  }
  return null;
}

export function ChatPage({conversationId}: {conversationId: string | null}) {
  const queryClient=useQueryClient();
  const [pendingQuery,setPendingQuery]=useState<string | null>(null);
  const [live,setLive]=useState<{text: string;model: string | null}>({text:'',model:null});
  const onStreamEvent=(event: StreamEvent) => {
    if (event.type==='token') setLive((current) => ({...current,text:current.text+event.text}));
    else if (event.type==='model') setLive((current) => ({...current,model:event.model}));
    else if (event.type==='reset') setLive((current) => ({...current,text:''}));
  };
  const [error,setError]=useState<string | null>(null);
  const [cancelled,setCancelled]=useState(false);
  const [inspect,setInspect]=useState<{requestId: string | null;execution?: Execution | null;at?: string | null} | null>(null);
  const controllerRef=useRef<AbortController | null>(null);
  const scrollRef=useRef<HTMLDivElement>(null);

  const conversationQuery=useQuery({
    queryKey:['conversation',conversationId],
    queryFn: () => api.conversations.get(conversationId!),
    enabled: !!conversationId,
    retry: 1,
  });

  const invalidateShared=() => {
    queryClient.invalidateQueries({queryKey:['conversations']});
    queryClient.invalidateQueries({queryKey:['analytics']});
    queryClient.invalidateQueries({queryKey:['metrics']});
    queryClient.invalidateQueries({queryKey:['requests']});
    queryClient.invalidateQueries({queryKey:['request-options']});
    queryClient.invalidateQueries({queryKey:['cache-stats']});
    queryClient.invalidateQueries({queryKey:['cache-entries']});
    queryClient.invalidateQueries({queryKey:['budget']});
    queryClient.invalidateQueries({queryKey:['health']});
  };

  const existingMutation=useMutation({
    mutationFn: ({id,input,signal}: {id: string;input: SendMessageInput;signal: AbortSignal}) => api.conversations.stream(id,input,onStreamEvent,signal),
    onMutate: ({input}) => { setError(null); setCancelled(false); setPendingQuery(input.query); setLive({text:'',model:null}); },
    onSuccess: (response,{id}) => {
      setPendingQuery(null);
      queryClient.setQueryData<ConversationDetail>(['conversation',id],(old) => {
        if (!old) return old;
        return {...old,...response.conversation,messages:[...old.messages,response.user_message,response.assistant_message]};
      });
      invalidateShared();
    },
    onError: (mutationError,{id}) => {
      setPendingQuery(null);
      if (mutationError instanceof ApiError && mutationError.status===0) {
        setCancelled(true);
        setError('Request cancelled in the browser. The backend may still finish and record telemetry.');
      } else {
        setError(mutationError instanceof Error ? mutationError.message : 'The request failed.');
      }
      queryClient.invalidateQueries({queryKey:['conversation',id]});
      invalidateShared();
    },
    onSettled: () => { controllerRef.current=null; setLive({text:'',model:null}); },
  });

  const newMutation=useMutation({
    mutationFn: async ({input,signal}: {input: SendMessageInput;signal: AbortSignal}) => {
      const conversation=await api.conversations.create();
      return api.conversations.stream(conversation.id,input,onStreamEvent,signal);
    },
    onMutate: ({input}) => { setError(null); setCancelled(false); setPendingQuery(input.query); setLive({text:'',model:null}); },
    onSuccess: (response) => {
      setPendingQuery(null);
      const detail: ConversationDetail={...response.conversation,messages:[response.user_message,response.assistant_message]};
      queryClient.setQueryData(['conversation',response.conversation.id],detail);
      invalidateShared();
      navigate(`/chat/${encodeURIComponent(response.conversation.id)}`);
    },
    onError: (mutationError) => {
      setPendingQuery(null);
      if (mutationError instanceof ApiError && mutationError.status===0) setCancelled(true);
      setError(mutationError instanceof Error ? mutationError.message : 'The request failed.');
      invalidateShared();
    },
    onSettled: () => { controllerRef.current=null; setLive({text:'',model:null}); },
  });

  useEffect(() => {
    const node=scrollRef.current;
    if (node) node.scrollTo({top:node.scrollHeight,behavior:'smooth'});
  },[conversationQuery.data?.messages.length,pendingQuery,live.text.length]);

  useEffect(() => { setError(null); setCancelled(false); setPendingQuery(null); },[conversationId]);

  const send=(input: SendMessageInput) => {
    const controller=new AbortController(); controllerRef.current=controller;
    if (conversationId) existingMutation.mutate({id:conversationId,input,signal:controller.signal});
    else newMutation.mutate({input,signal:controller.signal});
  };
  const stop=() => { controllerRef.current?.abort(new DOMException('Cancelled by user','AbortError')); };
  const busy=existingMutation.isPending || newMutation.isPending;
  const messages=conversationQuery.data?.messages ?? [];

  const retry=(index: number) => {
    const query=messages.slice(0,index).reverse().find((message) => message.role==='user')?.content;
    if (query) send({query,quality:'balanced',routing_strategy:'rules',use_cache:true,max_cost_usd:null});
  };

  if (conversationId && conversationQuery.isLoading) {
    return <div className="chat-page"><div className="chat-scroll"><LoadingBlock label="Loading conversation" /></div></div>;
  }
  if (conversationId && conversationQuery.error) {
    return <div className="chat-page"><div className="chat-scroll">
      <ErrorState title="Conversation unavailable" message={conversationQuery.error instanceof Error ? conversationQuery.error.message : 'Could not load this conversation.'} onRetry={() => conversationQuery.refetch()} />
      <div className="center-actions"><button type="button" className="btn btn-primary" onClick={() => navigate('/chat')}>Start a new chat</button></div>
    </div></div>;
  }

  return <div className="chat-page">
    <div className="chat-header">
      <div>
        <h1>{conversationId ? (conversationQuery.data?.title || 'Conversation') : 'New chat'}</h1>
        <p>{conversationId ? `${conversationQuery.data?.message_count ?? 0} messages · ${conversationQuery.data?.updated_at ? timestamp(conversationQuery.data.updated_at) : 'not yet updated'}` : 'Ask anything. The router chooses the provider, model and cache path.'}</p>
      </div>
      {conversationId && <button type="button" className="btn btn-secondary btn-sm" onClick={() => navigate('/chat')}><Zap size={14} /> New chat</button>}
    </div>

    <ProviderNotice />

    <div className="chat-scroll" ref={scrollRef}>
      {!conversationId && messages.length===0 && !pendingQuery ? <div className="welcome">
        <div className="welcome-mark"><Sparkles size={24} /></div>
        <h2>How can I help you today?</h2>
        <p>Your question goes to the real FastAPI backend. Use “How was this answered?” under a response to inspect routing, cache and usage telemetry.</p>
        <div className="prompt-grid">
          {[
            'Explain semantic caching in simple terms.',
            'When should a cost-aware router choose a smaller model?',
            'Write a short Python function that normalizes whitespace.',
            'Compare exact and semantic cache hits.',
          ].map((prompt) => <button type="button" key={prompt} className="prompt-card" onClick={() => send({query:prompt,quality:'balanced',routing_strategy:'rules',use_cache:true,max_cost_usd:null})}>
            <span>{prompt}</span><ArrowUp size={14} />
          </button>)}
        </div>
      </div> : <div className="messages">
        {messages.map((message,index) => <ChatBubble key={message.id} message={message}
          retryDisabled={busy}
          onRetry={() => retry(index)}
          onInspect={() => setInspect({requestId:message.request_id,execution:isExecution(message.execution) ? message.execution : null,at:message.created_at})} />)}
        {pendingQuery && <>
          <article className="message-row user pending-message"><div className="message-avatar"><User size={15} /></div>
            <div className="message-column"><div className="message-bubble"><p className="user-text">{pendingQuery}</p></div></div></article>
          <article className="message-row assistant"><div className="message-avatar"><Sparkles size={16} /></div>
            <div className="message-column">{live.text
              ? <div className="message-bubble streaming-bubble" aria-live="polite"><Markdown content={live.text} /><span className="stream-cursor" aria-hidden="true" /></div>
              : <div className="message-bubble typing-bubble" aria-label="Generating response">
                  <span /><span /><span /><small>{live.model ? `Routed to ${live.model} · generating…` : 'Routing and generating…'}</small>
                </div>}
              {live.text && live.model && <div className="assistant-meta-line"><span className="assistant-meta-item">{live.model}</span><span className="assistant-meta-item">streaming…</span></div>}
            </div></article>
        </>}
      </div>}

      {error && <div className="messages"><div className={`chat-error ${cancelled ? 'warning' : ''}`} role="alert">
        <div><strong>{cancelled ? 'Request cancelled' : 'Request failed'}</strong><p>{error}</p></div>
        <button type="button" className="icon-button" onClick={() => setError(null)} aria-label="Dismiss error">×</button>
      </div></div>}

      {messages.length===0 && conversationId && !pendingQuery && <EmptyState title="This conversation is empty" description="Send the first message below." />}
    </div>

    <Composer onSend={send} busy={busy} onStop={stop} />

    <ExecutionDrawer open={!!inspect} onClose={() => setInspect(null)} requestId={inspect?.requestId ?? null}
      execution={inspect?.execution} at={inspect?.at} />
  </div>;
}
