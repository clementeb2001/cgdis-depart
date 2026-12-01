// CGDIS Départ – Service Worker. Netzwerk zuerst, Cache nur offline. Neue Version = neue Prüfsumme in V.
const V="cgdis-depart-0d610ba23e";
const CORE=["./","index.html","manifest.webmanifest","icon-192.png","icon-512.png"];
self.addEventListener("install",e=>{self.skipWaiting();e.waitUntil(caches.open(V).then(c=>c.addAll(CORE)).catch(()=>{}));});
self.addEventListener("activate",e=>{e.waitUntil(caches.keys().then(ks=>Promise.all(ks.filter(k=>k!==V&&k!=="cgdis-osm"&&k!=="cgdis-tiles").map(k=>caches.delete(k)))).then(()=>self.clients.claim()));});
self.addEventListener("fetch",e=>{
  if(e.request.method!=="GET")return;
  if(/tile\.openstreetmap\.org/.test(e.request.url)){e.respondWith(caches.open("cgdis-tiles").then(c=>c.match(e.request).then(m=>m||fetch(e.request).then(r=>{if(r&&(r.ok||r.type==="opaque"))c.put(e.request,r.clone());return r;}))));return;}
  if(/osm_(roads|poi)/.test(e.request.url)){e.respondWith(caches.open("cgdis-osm").then(c=>c.match(e.request).then(m=>{const f=fetch(e.request).then(r=>{if(r&&r.ok)c.put(e.request,r.clone());return r;}).catch(()=>m);return m||f;})));return;}
  e.respondWith(fetch(e.request,{cache:"no-store"}).then(r=>{if(r&&r.ok){const c=r.clone();caches.open(V).then(x=>x.put(e.request,c));}return r;})
    .catch(()=>caches.match(e.request).then(r=>r||caches.match("index.html"))));
});
