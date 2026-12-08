import { useEffect, useState } from 'react';

export interface RouteState {
  path: string;
  page: string;
  id: string | null;
}

export function parsePath(raw: string): RouteState {
  const clean=(raw || '#/chat').replace(/^#/,'') || '/chat';
  const parts=clean.split('/').filter(Boolean);
  const page=parts[0] || 'chat';
  const id=parts[1] ? decodeURIComponent(parts[1]) : null;
  return {path: clean,page,id};
}

export function useHashRoute(): RouteState {
  const [route,setRoute]=useState<RouteState>(() => parsePath(window.location.hash));
  useEffect(() => {
    const update=() => setRoute(parsePath(window.location.hash));
    window.addEventListener('hashchange',update);
    if (!window.location.hash) window.history.replaceState(null,'','#/chat');
    return () => window.removeEventListener('hashchange',update);
  },[]);
  return route;
}

export function navigate(path: string) {
  const next=path.startsWith('#') ? path : `#${path.startsWith('/') ? path : `/${path}`}`;
  if (window.location.hash===next) {
    window.dispatchEvent(new HashChangeEvent('hashchange'));
    return;
  }
  window.location.hash=next;
}

export const navigation={
  chat: () => '/chat',
  conversation: (id: string) => `/chat/${encodeURIComponent(id)}`,
  dashboard: () => '/dashboard',
  usage: () => '/usage',
  requests: () => '/requests',
  cache: () => '/cache',
  models: () => '/models',
  budget: () => '/budget',
  health: () => '/health',
  settings: () => '/settings',
};
