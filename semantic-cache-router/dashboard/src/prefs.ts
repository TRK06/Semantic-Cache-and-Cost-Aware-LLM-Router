import { useEffect, useState } from 'react';
import type { Quality, RoutingStrategy } from './api/types';

export interface ChatPreferences {
  quality: Quality;
  routingStrategy: RoutingStrategy;
  useCache: boolean;
}

const DEFAULTS: ChatPreferences={quality:'balanced',routingStrategy:'rules',useCache:true};
const KEY='scr.chat-preferences';
const EVENT='scr-preferences-change';

export function getChatPreferences(): ChatPreferences {
  try {
    const raw=window.localStorage.getItem(KEY);
    if (!raw) return {...DEFAULTS};
    const parsed=JSON.parse(raw) as Partial<ChatPreferences>;
    return {
      quality: parsed.quality==='economy'||parsed.quality==='high' ? parsed.quality : 'balanced',
      routingStrategy: parsed.routingStrategy==='scoring' ? 'scoring' : 'rules',
      useCache: parsed.useCache!==false,
    };
  } catch {
    return {...DEFAULTS};
  }
}

export function saveChatPreferences(next: ChatPreferences) {
  window.localStorage.setItem(KEY,JSON.stringify(next));
  window.dispatchEvent(new CustomEvent<ChatPreferences>(EVENT,{detail:next}));
}

export function useChatPreferences(): [ChatPreferences,(next: ChatPreferences) => void] {
  const [prefs,setPrefs]=useState<ChatPreferences>(() => getChatPreferences());
  useEffect(() => {
    const listener=(event: Event) => {
      if (event instanceof CustomEvent) setPrefs(event.detail as ChatPreferences);
    };
    window.addEventListener(EVENT,listener);
    return () => window.removeEventListener(EVENT,listener);
  },[]);
  return [prefs,(next) => { saveChatPreferences(next); setPrefs(next); }];
}
