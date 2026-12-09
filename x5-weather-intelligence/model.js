/* X-5 Prediction Engine v2 — transparent experimental model, not a calibrated forecast. */
(function(g){
 const clamp=(x,a,b)=>Math.max(a,Math.min(b,x));
 const n=x=>(x===null||x===undefined||x===""?null:Number(x));
 function norm(o){return {timestamp:o.timestamp||new Date().toISOString(),station_id:o.station_id||null,station:o.station||null,temperature_c:n(o.temperature_c??o.temperature),pressure_hpa:n(o.pressure_hpa??o.pressure),humidity_pct:n(o.humidity_pct??o.humidity),wind_ms:n(o.wind_ms??o.wind),precipitation_mm:n(o.precipitation_mm??o.precipitation)}}
 function wetBulb(t,rh){const r=clamp(rh,1,100);return t*Math.atan(.151977*Math.sqrt(r+8.313659))+Math.atan(t+r)-Math.atan(r-1.676331)+.00391838*Math.pow(r,1.5)*Math.atan(.023101*r)-4.686035}
 function trend(rows,key,hours){const valid=rows.filter(x=>x[key]!==null);if(valid.length<2)return null;const last=valid[valid.length-1],target=new Date(last.timestamp).getTime()-hours*36e5;let first=valid[0];for(const x of valid){if(new Date(x.timestamp).getTime()<=target)first=x;else break}const dt=(new Date(last.timestamp)-new Date(first.timestamp))/36e5;/* A 3h tendency is only reported when the observations cover at least 2.5h; do not extrapolate a short sample. */if(dt<Math.max(.25,hours-0.5))return null;return (last[key]-first[key])*hours/dt}
 function predict(input){
  const a=input.map(norm).filter(x=>x.temperature_c!==null&&x.pressure_hpa!==null&&x.humidity_pct!==null&&Number.isFinite(new Date(x.timestamp).getTime())).sort((x,y)=>new Date(x.timestamp)-new Date(y.timestamp));
  if(!a.length)throw Error("Chybí teplota, tlak nebo vlhkost.");
  const x=a[a.length-1],dp=trend(a,"pressure_hpa",3),dt=trend(a,"temperature_c",3),dh=trend(a,"humidity_pct",3),tw=wetBulb(x.temperature_c,x.humidity_pct);
  let score=0,reasons=[],features=[];
  function add(name,value,points,reason){score+=points;features.push({name,value,points});if(reason)reasons.push(reason)}
  if(x.humidity_pct>=95)add("Vlhkost",x.humidity_pct,24,"velmi vysoká relativní vlhkost");
  else if(x.humidity_pct>=90)add("Vlhkost",x.humidity_pct,19,"vysoká relativní vlhkost");
  else if(x.humidity_pct>=80)add("Vlhkost",x.humidity_pct,13,"zvýšená relativní vlhkost");
  else if(x.humidity_pct>=70)add("Vlhkost",x.humidity_pct,6,"mírně zvýšená vlhkost");
  if(dp!==null){if(dp<=-2)add("Tlak / 3 h",+dp.toFixed(2),25,"výrazný pokles tlaku");else if(dp<=-1)add("Tlak / 3 h",+dp.toFixed(2),17,"pokles tlaku");else if(dp<-.2)add("Tlak / 3 h",+dp.toFixed(2),8,"mírný pokles tlaku");else if(dp>=1.5)add("Tlak / 3 h",+dp.toFixed(2),-12,"vzestup tlaku");else add("Tlak / 3 h",+dp.toFixed(2),0,"tlak bez výrazné změny")}
  else features.push({name:"Tlaková tendence",value:null,points:0});
  if(dh!==null){if(dh>=8)add("Změna vlhkosti / 3 h",+dh.toFixed(1),12,"rychlý růst vlhkosti");else if(dh>=3)add("Změna vlhkosti / 3 h",+dh.toFixed(1),6,"vlhkost roste");else if(dh<=-8)add("Změna vlhkosti / 3 h",+dh.toFixed(1),-5,"vlhkost výrazně klesá")}
  if(dt!==null&&dt<=-1.5)add("Změna teploty / 3 h",+dt.toFixed(1),5,"výrazné ochlazování");
  if(x.wind_ms!==null&&x.wind_ms>=8)add("Vítr",x.wind_ms,5,"silnější vítr");
  if(x.precipitation_mm!==null&&x.precipitation_mm>0)add("Aktuální srážky",x.precipitation_mm,10,"srážky již byly zaznamenány");
  const score100=clamp(Math.round(score),0,85);
  return {engine_version:"2.0",created_at:new Date().toISOString(),valid_observation:x,pressure_tendency_3h_hpa:dp===null?null:+dp.toFixed(2),temperature_tendency_3h_c:dt===null?null:+dt.toFixed(2),humidity_tendency_3h_pct:dh===null?null:+dh.toFixed(1),wet_bulb_c:+tw.toFixed(1),precipitation_signal_score:score100,precipitation_signal_level:score100>=55?"Zvýšený":score100>=30?"Mírný":"Nízký",precipitation_phase_hint:tw<=-1.5?"Při srážkách spíše sněžení":tw<1.2?"Možný mokrý sníh nebo smíšené srážky":tw>2.5?"Spíše déšť":"Déšť nebo smíšené srážky",features,reasons:reasons.length?reasons:["málo podpůrných signálů"],confidence:"Nízká — experimentální heuristika, nikoli pravděpodobnost",horizon_hours:3};
 }
 function verify(fs,os){const obs=os.map(norm).filter(x=>x.precipitation_mm!==null),pairs=[],used=new Set();for(const f of fs){const target=new Date(new Date(f.created_at).getTime()+3*36e5);let best=-1,delta=Infinity;for(let i=0;i<obs.length;i++){if(used.has(i))continue;if(f.station_id&&obs[i].station_id!==f.station_id)continue;const d=Math.abs(new Date(obs[i].timestamp)-target);if(d<delta){delta=d;best=i}}if(best>=0&&delta<=90*60*1000){used.add(best);pairs.push({f,o:obs[best]})}}
 if(!pairs.length)return {count:0,message:"Zatím nejsou spárovaná ověřená měření do ±90 minut od horizontu 3 h."};
 let tp=0,tn=0,fp=0,fn=0,abs=0;for(const p of pairs){const pred=p.f.precipitation_signal_score>=45,actual=p.o.precipitation_mm>=.1;abs+=Math.abs(p.f.precipitation_signal_score/100-(actual?1:0));if(pred&&actual)tp++;else if(pred&&!actual)fp++;else if(!pred&&actual)fn++;else tn++}
 return {count:pairs.length,threshold_score:45,accuracy_pct:+(100*(tp+tn)/pairs.length).toFixed(1),precision_pct:tp+fp?+(100*tp/(tp+fp)).toFixed(1):null,recall_pct:tp+fn?+(100*tp/(tp+fn)).toFixed(1):null,false_alarm_count:fp,missed_rain_count:fn,brier_like_score:+(abs/pairs.length).toFixed(3),confusion:{hit:tp,correct_no_rain:tn,false_alarm:fp,miss:fn},message:"Orientační ověření proti srážkám ≥0,1 mm; skóre modelu není kalibrovaná pravděpodobnost. Malý vzorek není statisticky průkazný."}
 }
 g.X5WeatherModel={norm,predict,verify,wetBulb};
})(window);