(()=>{'use strict';
const $=id=>document.getElementById(id);
const urls={vortex:'./data/polar-vortex-10hpa-timeline.json',weather:'./data/weather-forecast-x5.json'};
const fmt=(v,d=1)=>Number.isFinite(v)?v.toFixed(d).replace('.',','):'—';
const dateFmt=s=>{const d=new Date(s);return Number.isFinite(d.getTime())?d.toLocaleString('cs-CZ',{timeZone:'Europe/Prague',dateStyle:'short',timeStyle:'short'}):'—';};
const set=(id,value)=>{const e=$(id);if(e)e.textContent=value;};
const mean=a=>a.length?a.reduce((s,v)=>s+v,0)/a.length:NaN;
function ageHours(s){const t=Date.parse(s);return Number.isFinite(t)?(Date.now()-t)/36e5:Infinity;}
function weatherPoint(data,id){return id===0?data.rows[0]:data.rows.find(r=>r.location_id===id);}
function summarizePoint(row){if(!row?.hourly)return null;const h=row.hourly,now=Date.now();const ix=h.time.map((t,i)=>({t,i})).filter(x=>{const n=Date.parse(x.t);return Number.isFinite(n)&&n>=now-3600000&&n<=now+48*3600000;});if(!ix.length)return null;const temps=ix.map(x=>h.temperature_2m[x.i]).filter(Number.isFinite),prec=ix.reduce((s,x)=>s+(Number(h.precipitation?.[x.i])||0),0),snow=ix.reduce((s,x)=>s+(Number(h.snowfall?.[x.i])||0),0);return {min:Math.min(...temps),max:Math.max(...temps),prec,snow,start:ix[0].t,end:ix[ix.length-1].t};}
function renderWeather(data,id,name){const r=weatherPoint(data,id),s=summarizePoint(r);if(!s){set('x5Impact'+name,'Data nedostupná');set('x5Impact'+name+'Detail','V datové sadě není platný časový výhled.');return;}set('x5Impact'+name,fmt(s.min)+' až '+fmt(s.max)+' °C');set('x5Impact'+name+'Detail','Srážky '+fmt(s.prec,1)+' mm · sněžení '+fmt(s.snow,1)+' cm · '+dateFmt(s.start)+' až '+dateFmt(s.end));}
function renderNational(data){
 const grid=data.rows.slice(Number(data.city_count)||15),now=Date.now();
 const times=grid[0]?.hourly?.time||[];
 const indices=times.map((t,i)=>({t,i})).filter(x=>{const n=Date.parse(x.t);return Number.isFinite(n)&&n>=now-3600000&&n<=now+48*3600000;});
 const hourlyMeans=indices.map(x=>mean(grid.map(r=>r.hourly?.temperature_2m?.[x.i]).filter(Number.isFinite))).filter(Number.isFinite);
 if(!hourlyMeans.length){set('x5ImpactCzMean','Data nedostupná');set('x5ImpactCzRange','Národní přehled nelze vypočítat.');return;}
 set('x5ImpactCzMean',fmt(mean(hourlyMeans))+' °C');
 set('x5ImpactCzRange','Průměr modelové sítě: '+fmt(Math.min(...hourlyMeans))+' až '+fmt(Math.max(...hourlyMeans))+' °C během následujících 48 hodin');
 set('x5ImpactCzDetail','Výpočet ze '+grid.length+' gridových bodů ČR · '+indices.length+' hodinových kroků · Open-Meteo');
}
function renderRegions(data){
 const regions=[
  {id:0,name:'Praha',key:'Praha',region:'Střed'},
  {id:5,name:'Karlovy Vary',key:'KarlovyVary',region:'Západ'},
  {id:4,name:'Liberec',key:'Liberec',region:'Sever'},
  {id:7,name:'České Budějovice',key:'CeskeBudejovice',region:'Jih'},
  {id:13,name:'Ostrava',key:'Ostrava',region:'Východ'},
  {id:11,name:'Brno',key:'Brno',region:'Jihovýchod'}
 ];
 for(const c of regions){
  const s=summarizePoint(weatherPoint(data,c.id));
  set('x5Impact'+c.key,s?fmt(s.min)+' až '+fmt(s.max)+' °C':'Data nedostupná');
  set('x5Impact'+c.key+'Detail',s?'Srážky '+fmt(s.prec,1)+' mm · sněžení '+fmt(s.snow,1)+' cm · '+dateFmt(s.start)+' až '+dateFmt(s.end):'V datové sadě není platný časový výhled.');
 }
}
async function load(){const status=$('x5ImpactStatus');if(status)status.textContent='Načítám ECMWF IFS a regionální meteorologická data…';const button=$('x5ImpactRefresh');if(button)button.disabled=true;try{
 const [vr,wr]=await Promise.all([fetch(urls.vortex+'?t='+Date.now(),{cache:'no-store'}),fetch(urls.weather+'?t='+Date.now(),{cache:'no-store'})]);if(!vr.ok)throw Error('ECMWF data: HTTP '+vr.status);if(!wr.ok)throw Error('Meteorologická data: HTTP '+wr.status);const [v,w]=await Promise.all([vr.json(),wr.json()]);
 if(!Array.isArray(v.frames)||!v.frames.length||!Array.isArray(w.rows))throw Error('Neplatná struktura datových souborů.');
 const frames=v.frames.filter(f=>Number.isFinite(f?.diagnostics?.zonal_wind_60N_ms)).sort((a,b)=>a.step_hours-b.step_hours);if(!frames.length)throw Error('Chybí diagnostika zonálního větru ECMWF.');
 const first=frames[0].diagnostics.zonal_wind_60N_ms,last=frames[frames.length-1].diagnostics.zonal_wind_60N_ms,vals=frames.map(f=>f.diagnostics.zonal_wind_60N_ms),avg=mean(vals),delta=last-first;
 set('x5ImpactWind',fmt(first)+' m/s');set('x5ImpactTrend',delta>3?'Zesilování':delta< -3?'Oslabování':'Převážně stabilní');set('x5ImpactTrendDetail','Výhled do '+dateFmt(frames[frames.length-1].valid_time_utc)+' · '+fmt(first)+' → '+fmt(last)+' m/s');
 const reversed=frames.some(f=>f.diagnostics.zonal_wind_60N_ms<=0);set('x5ImpactSsw',reversed?'Signál obratu větru':'Bez signálu obratu'); 
 const vAge=ageHours(v.generated_utc),wAge=ageHours(w.generated_utc),stale=vAge>36||wAge>18;
 set('x5ImpactUpdated','ECMWF '+dateFmt(v.generated_utc)+' · počasí '+dateFmt(w.generated_utc));
 renderWeather(w,1,'Most');renderWeather(w,3,'Chomutov');renderWeather(w,2,'Usti');renderRegions(w);renderNational(w);
 let interpretation='ECMWF předpovídá '+(delta>3?'zesílení':delta< -3?'oslabení':'převážně stabilní stav')+' zonálního větru v 10 hPa. ';
 interpretation+=reversed?'V některém z dostupných kroků se objevuje záporný zonální vítr – vyžaduje kontrolu dalších běhů a celé definice SSW. ':'V dostupných krocích zůstává zonální vítr kladný, takže tento běh neukazuje obrat západního proudění. ';
 interpretation+='Z toho nelze přímo odvodit vpád arktického vzduchu do ČR. Pro regionální výhled sledujeme samostatně hodinovou předpověď teplot a srážek.';
 set('x5ImpactInterpretation',interpretation);
 set('x5ImpactValidity','ECMWF do '+dateFmt(frames[frames.length-1].valid_time_utc)+' · meteorologická data generována '+dateFmt(w.generated_utc));
 if(status)status.innerHTML=(stale?'<b class="warn">Pozor: některá datová sada může být zastaralá.</b> ':'<b class="good">Obě datové sady úspěšně načteny.</b> ')+'ECMWF '+fmt(vAge,1)+' h · počasí '+fmt(wAge,1)+' h od vytvoření.';
 }catch(e){if(status)status.innerHTML='<b class="warn">Analýzu se nepodařilo dokončit:</b> '+String(e.message||e);set('x5ImpactInterpretation','Výsledek není k dispozici. Zkontroluj připojení a dostupnost datových souborů.');}
 finally{if(button)button.disabled=false;}}
const b=$('x5ImpactRefresh');if(b)b.addEventListener('click',load);load();
})();