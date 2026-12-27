import { lazy, Suspense, useEffect, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Menu, Moon, Sun } from 'lucide-react';
import { api } from './api/client';
import { Sidebar } from './components/Sidebar';
import { StatusBadge, statusTone } from './components/ui';
import { navigate, useHashRoute } from './router';
import { useTheme } from './theme';

// Pages are code-split so the initial bundle only carries the shell and the current page.
const ChatPage=lazy(() => import('./pages/ChatPage').then((m) => ({default:m.ChatPage})));
const DashboardPage=lazy(() => import('./pages/DashboardPage').then((m) => ({default:m.DashboardPage})));
const UsagePage=lazy(() => import('./pages/UsagePage').then((m) => ({default:m.UsagePage})));
const RequestsPage=lazy(() => import('./pages/RequestsPage').then((m) => ({default:m.RequestsPage})));
const CachePage=lazy(() => import('./pages/CachePage').then((m) => ({default:m.CachePage})));
const ModelsPage=lazy(() => import('./pages/ModelsPage').then((m) => ({default:m.ModelsPage})));
const BudgetPage=lazy(() => import('./pages/BudgetPage').then((m) => ({default:m.BudgetPage})));
const HealthPage=lazy(() => import('./pages/HealthPage').then((m) => ({default:m.HealthPage})));
const ComparePage=lazy(() => import('./pages/ComparePage').then((m) => ({default:m.ComparePage})));
const SettingsPage=lazy(() => import('./pages/SettingsPage').then((m) => ({default:m.SettingsPage})));

const pageTitles: Record<string,string>={
  chat:'Chat',compare:'Compare Models',dashboard:'Dashboard',usage:'Usage & Costs',requests:'Request History',cache:'Cache Manager',
  models:'Model & Provider Manager',budget:'Budget Manager',health:'System Health',settings:'Settings',
};

function App() {
  const route=useHashRoute();
  const [theme,setTheme]=useTheme();
  const [collapsed,setCollapsed]=useState(() => window.localStorage.getItem('scr.sidebar.collapsed')==='true');
  const [mobileOpen,setMobileOpen]=useState(false);

  const conversationsQuery=useQuery({queryKey:['conversations'],queryFn:() => api.conversations.list(),staleTime:10_000});
  const healthQuery=useQuery({queryKey:['health'],queryFn:api.health,refetchInterval:30_000,staleTime:15_000});

  useEffect(() => { setMobileOpen(false); },[route.path]);
  useEffect(() => { window.localStorage.setItem('scr.sidebar.collapsed',String(collapsed)); },[collapsed]);
  useEffect(() => { document.title=`${pageTitles[route.page] ?? 'Chat'} · CacheRouter`; },[route.page]);

  const toggleTheme=() => setTheme(theme==='dark' ? 'light' : 'dark');
  const health=healthQuery.data;
  const pageTitle=pageTitles[route.page] ?? 'Chat';

  let content;
  switch (route.page) {
    case 'dashboard': content=<DashboardPage />; break;
    case 'usage': content=<UsagePage />; break;
    case 'requests': content=<RequestsPage />; break;
    case 'cache': content=<CachePage />; break;
    case 'models': content=<ModelsPage />; break;
    case 'budget': content=<BudgetPage />; break;
    case 'health': content=<HealthPage />; break;
    case 'settings': content=<SettingsPage />; break;
    case 'compare': content=<ComparePage />; break;
    case 'chat': content=<ChatPage conversationId={route.id} />; break;
    default: content=<div className="page"><div className="card"><h1>Page not found</h1><p>The requested section does not exist.</p><button type="button" className="btn btn-primary" onClick={() => navigate('/chat')}>Return to chat</button></div></div>;
  }

  return <div className={`app-shell ${collapsed ? 'sidebar-collapsed' : ''} route-${route.page}`}>
    <Sidebar route={route} conversations={conversationsQuery.data?.items ?? []} loading={conversationsQuery.isLoading}
      conversationError={conversationsQuery.error instanceof Error ? conversationsQuery.error.message : null}
      collapsed={collapsed} mobileOpen={mobileOpen} onToggle={() => setCollapsed((value) => !value)}
      onCloseMobile={() => setMobileOpen(false)} theme={theme} onToggleTheme={toggleTheme} health={health} />
    <div className="app-main">
      <header className="topbar">
        <div className="topbar-left">
          <button type="button" className="icon-button mobile-menu-button" onClick={() => setMobileOpen(true)} aria-label="Open navigation"><Menu size={19} /></button>
          <div className="breadcrumbs"><span>CacheRouter</span><span>/</span><strong>{pageTitle}</strong></div>
        </div>
        <div className="topbar-right">
          <button type="button" className="connection-chip" onClick={() => navigate('/health')} title={health?.provider_health?.detail ?? (healthQuery.error instanceof Error ? healthQuery.error.message : undefined)}>
            <span className={`connection-dot ${health ? (health.status==='ok' ? 'online' : 'degraded') : (healthQuery.isError ? 'offline' : 'pending')}`} />
            <span>{health ? (health.status==='ok' ? 'Backend connected' : 'Backend degraded') : (healthQuery.isError ? 'Backend unreachable' : 'Checking backend')}</span>
            {health && <StatusBadge label={health.provider_mode==='mock' ? 'Mock' : health.provider_health.label} tone={statusTone(health.provider_health.status)} dot={false} />}
          </button>
          <button type="button" className="icon-button" onClick={toggleTheme} aria-label={theme==='dark' ? 'Switch to light theme' : 'Switch to dark theme'} title={theme==='dark' ? 'Light theme' : 'Dark theme'}>
            {theme==='dark' ? <Sun size={17} /> : <Moon size={17} />}
          </button>
        </div>
      </header>
      <main className="app-content"><Suspense fallback={<div className="page" aria-busy="true"><p className="fine-print">Loading…</p></div>}>{content}</Suspense></main>
    </div>
  </div>;
}

export default App;
