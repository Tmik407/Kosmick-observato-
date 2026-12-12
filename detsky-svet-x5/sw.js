const CACHE='x5-kids-v2';
const ASSETS=['./','./index.html','./manifest.webmanifest','./icon.svg'];

self.addEventListener('install',event=>{
  event.waitUntil((async()=>{
    const cache=await caches.open(CACHE);
    await cache.addAll(ASSETS);
    await self.skipWaiting();
  })());
});

self.addEventListener('activate',event=>{
  event.waitUntil((async()=>{
    const keys=await caches.keys();
    await Promise.all(keys.filter(key=>key.startsWith('x5-kids-')&&key!==CACHE).map(key=>caches.delete(key)));
    await self.clients.claim();
  })());
});

self.addEventListener('fetch',event=>{
  const request=event.request;
  if(request.method!=='GET') return;
  const url=new URL(request.url);
  if(url.origin!==self.location.origin) return;

  // HTML navigations: always try the newest published page first.
  if(request.mode==='navigate' || url.pathname.endsWith('.html') || url.pathname.endsWith('/')){
    event.respondWith((async()=>{
      const cache=await caches.open(CACHE);
      try{
        const response=await fetch(request,{cache:'no-store'});
        if(response.ok) await cache.put(request,response.clone());
        return response;
      }catch(error){
        return (await cache.match(request)) || (await cache.match('./index.html'));
      }
    })());
    return;
  }

  // Static app assets remain available offline.
  event.respondWith((async()=>{
    const cache=await caches.open(CACHE);
    const cached=await cache.match(request);
    if(cached) return cached;
    try{
      const response=await fetch(request);
      if(response.ok) await cache.put(request,response.clone());
      return response;
    }catch(error){
      return Response.error();
    }
  })());
});
