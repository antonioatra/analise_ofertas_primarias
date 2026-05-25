// Aceite do disclaimer regulatório (D17 — 17/05/2026).
// Texto baseado em CVM Resoluções 19 (consultoria) e 20 (análise de VM).
// Persistência: cookie + localStorage. O cookie atende o requisito ("cookie
// de aceite") e sobrevive a navegação entre subdomínios; o localStorage é
// usado pelo render no client para evitar piscar o modal antes da hidratação.

const STORAGE_KEY = 'radar.disclaimerAceite';
const COOKIE_NAME = 'radar_disclaimer_aceite';
const COOKIE_MAX_AGE = 60 * 60 * 24 * 365; // 1 ano
const EVENT_NAME = 'radar:disclaimerAceite:change';

export const DISCLAIMER_TEXTO = [
  'Material de caráter exclusivamente informativo, elaborado para fins ilustrativos.',
  'Não constitui recomendação de investimento, análise de valor mobiliário (CVM Res. 20)',
  'ou consultoria (CVM Res. 19). Investimentos em ofertas primárias envolvem riscos de',
  'crédito, liquidez e prazo. Consulte sempre o prospecto da oferta e seu assessor de',
  'investimentos.',
].join(' ');

export const DISCLAIMER_RESUMO =
  'Material informativo — não constitui recomendação (CVM Res. 19/20). Consulte o prospecto e seu assessor.';

function getCookie(name: string): string | null {
  if (typeof document === 'undefined') return null;
  const match = document.cookie.match(new RegExp('(?:^|; )' + name + '=([^;]*)'));
  return match ? decodeURIComponent(match[1]) : null;
}

function setCookie(name: string, value: string, maxAgeSeconds: number): void {
  if (typeof document === 'undefined') return;
  document.cookie = `${name}=${encodeURIComponent(value)}; path=/; max-age=${maxAgeSeconds}; SameSite=Lax`;
}

export function getDisclaimerAceite(): boolean {
  if (typeof window === 'undefined') return false;
  if (window.localStorage.getItem(STORAGE_KEY) === '1') return true;
  if (getCookie(COOKIE_NAME) === '1') {
    window.localStorage.setItem(STORAGE_KEY, '1');
    return true;
  }
  return false;
}

export function setDisclaimerAceite(value: boolean): void {
  if (typeof window === 'undefined') return;
  if (value) {
    window.localStorage.setItem(STORAGE_KEY, '1');
    setCookie(COOKIE_NAME, '1', COOKIE_MAX_AGE);
  } else {
    window.localStorage.removeItem(STORAGE_KEY);
    setCookie(COOKIE_NAME, '', 0);
  }
  window.dispatchEvent(new CustomEvent(EVENT_NAME, { detail: { value } }));
}

export function onDisclaimerAceiteChange(handler: (value: boolean) => void): () => void {
  if (typeof window === 'undefined') return () => {};
  const listener = (e: Event) => handler((e as CustomEvent<{ value: boolean }>).detail.value);
  window.addEventListener(EVENT_NAME, listener);
  return () => window.removeEventListener(EVENT_NAME, listener);
}

// Evento usado pelo footer para reabrir o modal "ver texto completo".
const OPEN_EVENT = 'radar:disclaimer:open';

export function abrirDisclaimerModal(): void {
  if (typeof window === 'undefined') return;
  window.dispatchEvent(new CustomEvent(OPEN_EVENT));
}

export function onAbrirDisclaimerModal(handler: () => void): () => void {
  if (typeof window === 'undefined') return () => {};
  const listener = () => handler();
  window.addEventListener(OPEN_EVENT, listener);
  return () => window.removeEventListener(OPEN_EVENT, listener);
}
