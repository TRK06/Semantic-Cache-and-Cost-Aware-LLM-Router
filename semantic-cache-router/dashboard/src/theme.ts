import { useEffect, useState } from 'react';

export type Theme='light' | 'dark';
const THEME_KEY='scr.theme';
const EVENT='scr-theme-change';

export function getStoredTheme(): Theme {
  const stored=window.localStorage.getItem(THEME_KEY);
  if (stored==='light' || stored==='dark') return stored;
  return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
}

export function applyTheme(theme: Theme) {
  document.documentElement.dataset.theme=theme;
  document.documentElement.style.colorScheme=theme;
}

export function setTheme(theme: Theme) {
  window.localStorage.setItem(THEME_KEY,theme);
  applyTheme(theme);
  window.dispatchEvent(new CustomEvent<Theme>(EVENT,{detail:theme}));
}

export function useTheme(): [Theme,(theme: Theme) => void] {
  const [theme,setThemeState]=useState<Theme>(() => getStoredTheme());
  useEffect(() => {
    applyTheme(theme);
    const listener=(event: Event) => {
      if (event instanceof CustomEvent) setThemeState(event.detail as Theme);
    };
    window.addEventListener(EVENT,listener);
    return () => window.removeEventListener(EVENT,listener);
  },[theme]);
  return [theme,setTheme];
}
