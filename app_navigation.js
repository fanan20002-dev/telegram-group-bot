/* Shared return to the apps hub, without closing the Telegram web view. */
'use strict';
(() => {
  const links = [...document.querySelectorAll('[data-apps-back]')];
  const telegram = window.Telegram?.WebApp;
  const supports = version => telegram?.isVersionAtLeast?.(version) === true;
  function updateSafeArea() {
    const root = document.documentElement;
    const fullscreen = telegram?.isFullscreen === true;
    root.classList.toggle('tg-fullscreen', fullscreen);
    root.classList.toggle('tg-ios', telegram?.platform === 'ios');
    for (const side of ['top', 'right', 'bottom', 'left']) {
      const total = [telegram?.safeAreaInset?.[side], telegram?.contentSafeAreaInset?.[side]]
        .filter(value => Number.isFinite(value) && value > 0)
        .reduce((sum, value) => sum + value, 0);
      root.style.setProperty('--apps-inset-' + side, Math.min(total, 300) + 'px');
    }
  }
  function maximize() {
    if (!telegram?.initData) return;
    try {
      if (supports('7.7')) telegram.disableVerticalSwipes?.();
      if (supports('8.0') && typeof telegram.requestFullscreen === 'function') {
        for (const name of ['fullscreenChanged', 'safeAreaChanged', 'contentSafeAreaChanged']) {
          telegram.onEvent?.(name, updateSafeArea);
        }
        telegram.onEvent?.('fullscreenFailed', () => {
          updateSafeArea();
          if (!telegram.isFullscreen) telegram.expand?.();
        });
        updateSafeArea();
        if (!telegram.isFullscreen) telegram.requestFullscreen();
      } else telegram.expand?.();
    } catch { telegram.expand?.(); }
  }
  // Once per page, after other deferred scripts have set the header colors
  // and finished requesting the regular expanded state.
  if (document.readyState === 'loading' || document.readyState === 'interactive') {
    document.addEventListener('DOMContentLoaded', maximize, {once:true});
  } else maximize();
  if (!links.length) return;
  const fragment = location.hash.startsWith('#tgWebApp') ? location.hash : '';
  const destination = '/apps/' + fragment;
  const guards = [];
  let leaving = false;

  function confirm(message) {
    if (telegram?.showConfirm && telegram.isVersionAtLeast?.('6.2')) {
      return new Promise(resolve => {
        try { telegram.showConfirm(message, resolve); }
        catch { resolve(window.confirm(message)); }
      });
    }
    return Promise.resolve(window.confirm(message));
  }
  async function go() {
    if (leaving) return;
    leaving = true;
    try {
      for (const guard of guards) {
        if (await guard() === false) return;
      }
      location.replace(destination);
    } catch {
      // Keep the current page (and any unsaved changes) when a guard fails.
    } finally {
      leaving = false;
    }
  }
  window.AppsNavigation = Object.freeze({
    beforeLeave(guard) { if (typeof guard === 'function') guards.push(guard); },
    confirm
  });
  for (const link of links) {
    // Keep the Telegram launch context in this same-origin page, never in URLs
    // sent to an external site. Do not copy this page's query parameters.
    link.setAttribute('href', destination);
    link.addEventListener('click', event => { event.preventDefault(); void go(); });
  }
  function show() {
    if (!links.some(link => !link.closest('[hidden]'))) return;
    try { telegram?.BackButton?.show?.(); } catch {}
  }
  try { telegram?.BackButton?.onClick?.(go); } catch {}
  show();
  window.addEventListener('pageshow', show);
})();
