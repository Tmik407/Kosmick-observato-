/* X-5 experimental, explainable baseline. Not a calibrated forecast. */
(function(g){
 const clamp=(x,a,b)=>Math.max(a,Math.min(b,x));
 const n=x=>(x===null||x===undefined||x===""?null:Number(x));
 function norm(o){return {timestamp:o.timestamp||new Date().toISOString(),temperature_c:n(o.temperature_c??o.temperature),pressure_hpa:n(o.pressure_hpa??o.pressure),humidity_pct:n(o.humidity_pct??o.humidity),wind_ms:n(o.wind_ms??o.wind),precipitation_mm:n(o.precipitation_mm??o.precipitation)}}
 function wetBulb(t,rh){const r=clamp(rh,1,100);return t*Math.atan(.151977*Math.sqrt(r+8.313659))+Math.atan(t+r)-Math.atan(r-1.676331)+.00391838*Math.pow(r,1.5)*Math.atan(.023101*r)-4.686035}
 function predict(input){
  const a=input.map(norm).filter(x=>x.temperature_c!==null&&x.pressure_hpa!==null&&x.humidity_pct!==null).sort((x,y)=>new Date(x.timestamp)-new Date(y.timestamp));
  if(!a.length)throw Error("Chybí teplota, tlak nebo vlhkost.");
  const x=a[a.length-1],p=a.length>1?a[a.length-2]:null,h=p?Math.max(.25,(new Date(x.timestamp)-new Date(p.timestamp))/36e5):null;
  const dp=h===null?null:(x.pressure_hpa-p.pressure_hpa)*3/h,dt=h===null?null:(x.temperature_c-p.temperature_c)*3/h;
  let s=0,r=[];if(x.humidity_pct>=90){s+=28;r.push("velmi vysoká vlhkost")}else if(x.humidity_pct>=80){s+=18;r.push("vysoká vlhkost")}else if(x.humidity_pct>=70){s+=9;r.push("zvýšená vlhkost")}
  if(dp!==null){if(dp<=-2){s+=28;r.push("výrazný pokles tlaku")}else if(dp<=-1){s+=18;r.push("pokles tlaku")}else if(dp<0){s+=8;r.push("mírný pokles tlaku")}else if(dp>=1.5){s-=12;r.push("vzestup tlaku")}}
  if(x.wind_ms!==null&&x.wind_ms>=8){s+=8;r.push("silnější vítr")}
  const score=clamp(Math.round(s),5,85),tw=wetBulb(x.temperature_c,x.humidity_pct);
  return {created_at:new Date().toISOString(),valid_observation:x,pressure_tendency_3h_hpa:dp===null?null:+dp.toFixed(2),temperature_tendency_3h_c:dt===null?null:+dt.toFixed(2),wet_bulb_c:+tw.toFixed(1),precipitation_signal_score:score,precipitation_signal_level:score>=60?"Zvýšený":score>=35?"Mírný":"Nízký",precipitation_phase_hint:tw<=-1.5?"Při srážkách spíše sněžení":tw<1.2?"Možný mokrý sníh nebo smíšené srážky":tw>2.5?"Spíše déšť":"Déšť nebo smíšené srážky",reasons:r.length?r:["málo podpůrných signálů"],confidence:"Nízká — experimentální heuristika",horizon_hours:3};
 }
 function verify(fs,os){const obs=os.map(norm).filter(x=>x.precipitation_mm!==null),pairs=[];for(const f of fs){const target=new Date(new Date(f.created_at).getTime()+10800000);let best=null,dmin=Infinity;for(const o of obs){const d=Math.abs(new Date(o.timestamp)-target);if(d<dmin){dmin=d;best=o}}if(best&&dmin<=5400000)pairs.push([f,best])}if(!pairs.length)return {count:0,message:"Zatím nejsou spárovaná ověřená měření do ±90 minut od horizontu 3 h."};let hit=0;for(const [f,o] of pairs)if((f.precipitation_signal_score>=50)===(o.precipitation_mm>=.1))hit++;return {count:pairs.length,hit_rate_pct:+(100*hit/pairs.length).toFixed(1),message:"Orientační ověření; malý vzorek není statisticky průkazný."}}
 g.X5WeatherModel={norm,predict,verify};
})(window);