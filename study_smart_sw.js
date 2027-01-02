'use strict';
// Cache only this app's static assets. Never cache private content, API calls or launch tokens.
const CACHE='durr-study-static-v1';
const ASSETS=['/study/','/study/style.css?v=1','/study/engine.js?v=1','/study/main.js?v=1','/apps/navigation.css?v=1','/apps/navigation.js?v=1'];
self.addEventListener('install',e=>{e.waitUntil(caches.open(CACHE).then(c=>c.addAll(ASSETS)).then(()=>self.skipWaiting()))});
self.addEventListener('activate',e=>{e.waitUntil(caches.keys().then(keys=>Promise.all(keys.filter(k=>k.startsWith('durr-study-static-')&&k!==CACHE).map(k=>caches.delete(k)))).then(()=>self.clients.claim()))});
self.addEventListener('fetch',e=>{
 if(e.request.method!=='GET')return;const url=new URL(e.request.url);if(url.origin!==self.location.origin)return;
 if(e.request.mode==='navigate'&&url.pathname==='/study/'){e.respondWith(fetch(e.request).catch(()=>caches.match('/study/')));return}
 if(!ASSETS.includes(url.pathname+url.search))return;
 e.respondWith(caches.match(url.pathname+url.search).then(hit=>hit||fetch(e.request)));
});
