// Modo demo opt-in (v4 — 10/05/2026).
// Quando ligado, a UI envia header `X-Demo-Mode: 1` em toda chamada e
// o backend libera fallback para `mock_data.py`, marcando `fonte: mock_demo`
// no response. O front exibe selo "DEMO MODE — dados sintéticos" no topo.

const STORAGE_KEY = 'radar.demoMode';
const EVENT_NAME = 'radar:demoMode:change';

export function getDemoMode(): boolean {
  if (typeof window === 'undefined') return false;
  return window.localStorage.getItem(STORAGE_KEY) === '1';
}

export function setDemoMode(value: boolean): void {
  if (typeof window === 'undefined') return;
  if (value) window.localStorage.setItem(STORAGE_KEY, '1');
  else window.localStorage.removeItem(STORAGE_KEY);
  window.dispatchEvent(new CustomEvent(EVENT_NAME, { detail: { value } }));
}

export function onDemoModeChange(handler: (value: boolean) => void): () => void {
  if (typeof window === 'undefined') return () => {};
  const listener = (e: Event) => handler((e as CustomEvent<{ value: boolean }>).detail.value);
  window.addEventListener(EVENT_NAME, listener);
  return () => window.removeEventListener(EVENT_NAME, listener);
}
