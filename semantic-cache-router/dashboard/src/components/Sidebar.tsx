import { useMemo, useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import {
  ChevronLeft, ChevronRight, Cpu, Database, GitCompareArrows, HeartPulse, History, LayoutDashboard, MessageSquare,
  MessageSquarePlus, MoreHorizontal, Moon, Pencil, PiggyBank, Search, Settings, Sun, Trash2, Wallet, X,
} from 'lucide-react';
import { api, ApiError } from '../api/client';
import type { ConversationSummary, SystemHealth } from '../api/types';
import { navigate, type RouteState } from '../router';
import type { Theme } from '../theme';
import { ConfirmDialog, Modal, StatusBadge, statusTone, timeOnly } from './ui';

const sections=[
  {
    label: 'Workspace',
    items: [
      {key:'new',label:'New Chat',icon:MessageSquarePlus,path:'/chat'},
      {key:'history',label:'Conversation History',icon:History,path:'/chat'},
      {key:'compare',label:'Compare Models',icon:GitCompareArrows,path:'/compare'},
    ],
  },
  {
    label: 'Monitoring',
    items: [
      {key:'dashboard',label:'Dashboard',icon:LayoutDashboard,path:'/dashboard'},
      {key:'usage',label:'Usage & Costs',icon:Wallet,path:'/usage'},
      {key:'requests',label:'Request History',icon:History,path:'/requests'},
    ],
  },
  {
    label: 'Management',
    items: [
      {key:'cache',label:'Cache Manager',icon:Database,path:'/cache'},
      {key:'models',label:'Model & Provider',icon:Cpu,path:'/models'},
      {key:'budget',label:'Budget Manager',icon:PiggyBank,path:'/budget'},
    ],
  },
  {
    label: 'System',
    items: [
      {key:'health',label:'System Health',icon:HeartPulse,path:'/health'},
      {key:'settings',label:'Settings',icon:Settings,path:'/settings'},
    ],
  },
];

function ConversationRow({conversation,active,collapsed,onSelect,onRename,onDelete}: {
  conversation: ConversationSummary;active: boolean;collapsed: boolean;
  onSelect: (id: string) => void;onRename: (conversation: ConversationSummary) => void;onDelete: (conversation: ConversationSummary) => void;
}) {
  const [menuOpen,setMenuOpen]=useState(false);
  if (collapsed) {
    return <button type="button" className={`conversation-rail ${active ? 'active' : ''}`} title={conversation.title} onClick={() => onSelect(conversation.id)}>
      <MessageSquare size={16} />
    </button>;
  }
  return <div className={`conversation-row ${active ? 'active' : ''}`}>
    <button type="button" className="conversation-main" onClick={() => onSelect(conversation.id)}>
      <span className="conversation-title">{conversation.title || 'New chat'}</span>
      <span className="conversation-meta">{conversation.message_count} messages{conversation.updated_at ? ` · ${timeOnly(conversation.updated_at)}` : ''}</span>
    </button>
    <button type="button" className="conversation-menu-button" aria-label={`Actions for ${conversation.title}`}
      aria-expanded={menuOpen} onClick={() => setMenuOpen((value) => !value)}>
      <MoreHorizontal size={15} />
    </button>
    {menuOpen && <div className="conversation-menu" role="menu">
      <button type="button" role="menuitem" onClick={() => { setMenuOpen(false); onRename(conversation); }}><Pencil size={13} /> Rename</button>
      <button type="button" role="menuitem" className="danger" onClick={() => { setMenuOpen(false); onDelete(conversation); }}><Trash2 size={13} /> Delete</button>
    </div>}
  </div>;
}

export function Sidebar({route,conversations,loading,conversationError,collapsed,mobileOpen,onToggle,onCloseMobile,theme,onToggleTheme,health}: {
  route: RouteState;
  conversations: ConversationSummary[];
  loading: boolean;
  conversationError: string | null;
  collapsed: boolean;
  mobileOpen: boolean;
  onToggle: () => void;
  onCloseMobile: () => void;
  theme: Theme;
  onToggleTheme: () => void;
  health?: SystemHealth;
}) {
  const queryClient=useQueryClient();
  const [search,setSearch]=useState('');
  const [renameTarget,setRenameTarget]=useState<ConversationSummary | null>(null);
  const [renameValue,setRenameValue]=useState('');
  const [deleteTarget,setDeleteTarget]=useState<ConversationSummary | null>(null);

  const renameMutation=useMutation({
    mutationFn: ({id,title}: {id: string;title: string}) => api.conversations.rename(id,title),
    onSuccess: () => {
      queryClient.invalidateQueries({queryKey:['conversations']});
      queryClient.invalidateQueries({queryKey:['conversation']});
      setRenameTarget(null);
    },
  });
  const deleteMutation=useMutation({
    mutationFn: (id: string) => api.conversations.delete(id),
    onSuccess: (_data,variables) => {
      queryClient.invalidateQueries({queryKey:['conversations']});
      queryClient.removeQueries({queryKey:['conversation',variables]});
      if (route.id===variables) navigate('/chat');
      setDeleteTarget(null);
    },
  });

  const filtered=useMemo(() => {
    const needle=search.trim().toLowerCase();
    if (!needle) return conversations;
    return conversations.filter((conversation) =>
      conversation.title.toLowerCase().includes(needle) || (conversation.preview || '').toLowerCase().includes(needle));
  },[conversations,search]);

  const activePage=route.page==='chat' ? 'chat' : route.page;
  const healthTone=health ? statusTone(health.status) : 'neutral';
  const healthLabel=health ? (health.status==='ok' ? 'Backend connected' : 'Backend degraded') : 'Checking backend';

  const go=(path: string) => { navigate(path); onCloseMobile(); };
  const startRename=(conversation: ConversationSummary) => { setRenameTarget(conversation); setRenameValue(conversation.title); };
  const submitRename=() => {
    if (!renameTarget) return;
    const title=renameValue.trim();
    if (!title) return;
    renameMutation.mutate({id:renameTarget.id,title});
  };

  return <>
    {mobileOpen && <button type="button" className="sidebar-scrim" aria-label="Close navigation" onClick={onCloseMobile} />}
    <aside className={`sidebar ${collapsed ? 'collapsed' : ''} ${mobileOpen ? 'mobile-open' : ''}`} aria-label="Primary navigation">
      <div className="sidebar-top">
        <button type="button" className="brand" onClick={() => go('/chat')} aria-label="CacheRouter home">
          <span className="brand-mark" aria-hidden="true"><span /><span /><span /><span /></span>
          <span className="brand-copy"><strong>cache<span>router</span></strong><small>LLM platform</small></span>
        </button>
        <button type="button" className="sidebar-close-mobile icon-button" onClick={onCloseMobile} aria-label="Close sidebar"><X size={17} /></button>
      </div>

      <button type="button" className="new-chat-button" onClick={() => go('/chat')}>
        <MessageSquarePlus size={17} /><span>New chat</span>
      </button>

      <div className="sidebar-scroll">
        <div className="sidebar-section">
          <div className="sidebar-section-label"><span>Workspace</span>
            <button type="button" className="collapse-button" onClick={onToggle}
              aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'} title={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}>
              {collapsed ? <ChevronRight size={14} /> : <ChevronLeft size={14} />}
            </button>
          </div>
          <div className="conversation-search">
            <Search size={14} />
            <input aria-label="Search conversations" placeholder="Search conversations" value={search} onChange={(event) => setSearch(event.target.value)} />
          </div>
          <div className="conversation-list" aria-busy={loading}>
            {loading && <div className="sidebar-hint">Loading conversations…</div>}
            {!loading && conversationError && <div className="sidebar-hint error">{conversationError}</div>}
            {!loading && !conversationError && filtered.length===0 && <div className="sidebar-hint">{search ? 'No matching conversations.' : 'No conversations yet.'}</div>}
            {filtered.map((conversation) => <ConversationRow key={conversation.id} conversation={conversation}
              active={route.page==='chat' && route.id===conversation.id} collapsed={collapsed}
              onSelect={(id) => go(`/chat/${encodeURIComponent(id)}`)} onRename={startRename}
              onDelete={(target) => setDeleteTarget(target)} />)}
          </div>
        </div>

        {sections.filter((section) => section.label!=='Workspace').map((section) => <div className="sidebar-section nav-section" key={section.label}>
          <div className="sidebar-section-label"><span>{section.label}</span></div>
          <nav aria-label={section.label}>
            {section.items.map((item) => {
              const Icon=item.icon;
              return <button type="button" key={item.key} className={`nav-entry ${activePage===item.key ? 'active' : ''}`}
                onClick={() => go(item.path!)} title={collapsed ? item.label : undefined}>
                <Icon size={17} /><span>{item.label}</span>
              </button>;
            })}
          </nav>
        </div>)}
      </div>

      <div className="sidebar-footer">
        <button type="button" className="footer-action" onClick={onToggleTheme} title={theme==='dark' ? 'Switch to light theme' : 'Switch to dark theme'}>
          {theme==='dark' ? <Sun size={16} /> : <Moon size={16} />}<span>{theme==='dark' ? 'Light theme' : 'Dark theme'}</span>
        </button>
        <a className="footer-health" href="#/health" onClick={onCloseMobile} title={health?.provider_health?.detail}>
          <StatusBadge label={collapsed ? '' : healthLabel} tone={healthTone} />
          {!collapsed && <small>{health?.provider_mode==='mock' ? 'Mock provider' : health?.provider_health?.label || 'Provider status'}</small>}
        </a>
      </div>
    </aside>

    <Modal open={!!renameTarget} title="Rename conversation" onClose={() => setRenameTarget(null)} footer={
      <>
        <button type="button" className="btn btn-secondary" onClick={() => setRenameTarget(null)}>Cancel</button>
        <button type="button" className="btn btn-primary" onClick={submitRename} disabled={!renameValue.trim() || renameMutation.isPending}>
          {renameMutation.isPending ? 'Saving…' : 'Save name'}
        </button>
      </>
    }>
      <label className="field-label" htmlFor="rename-conversation">Conversation title</label>
      <input id="rename-conversation" className="text-input" value={renameValue} maxLength={200}
        onChange={(event) => setRenameValue(event.target.value)}
        onKeyDown={(event) => { if (event.key==='Enter') submitRename(); }} autoFocus />
      {renameMutation.error && <p className="form-error">{renameMutation.error instanceof ApiError ? renameMutation.error.message : 'Rename failed.'}</p>}
    </Modal>

    <ConfirmDialog open={!!deleteTarget} title="Delete conversation?"
      description={`“${deleteTarget?.title ?? ''}” and its stored messages will be removed. Request telemetry remains in the analytics database.`}
      confirmLabel="Delete conversation" danger busy={deleteMutation.isPending}
      onCancel={() => setDeleteTarget(null)}
      onConfirm={() => { if (deleteTarget) deleteMutation.mutate(deleteTarget.id); }} />
  </>;
}
