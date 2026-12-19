'use strict';
(()=>{
const $=id=>document.getElementById(id);
const labels={disconnected:'Terputus',idle:'Cloud siap',starting:'Menyiapkan',preview:'Preview aktif',connecting:'Encoder menghubungkan',sending:'Mengirim video',reconnecting:'Reconnect',stopping:'Menghentikan',error:'Error'};
let session=null,st=null,poll=null,previewPoll=null,previewBusy=false,busy=false,imageURL=null,lastLog='',generation=0,pointer=null;
try{$('apiUrl').value=localStorage.getItem('roguecast-cloud-url')||'';}catch{}
function info(s,kind=''){ $('feedback').textContent=s;$('feedback').className='feedback '+kind;}
function cleanURL(raw){
  const u=new URL(raw.trim());
  if(u.protocol!=='https:'&&!(u.protocol==='http:'&&['localhost','127.0.0.1','[::1]'].includes(u.hostname)))throw Error('Gunakan URL HTTPS.');
  if(u.username||u.password||u.search||u.hash)throw Error('URL tidak boleh mengandung kredensial, query, atau fragment.');
  return u.origin;
}
async function call(path,opts={},s=session){
  if(!s)throw Error('Belum terhubung.');
  const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),opts.timeout||20000);
  try{
    const headers={'Authorization':'Bearer '+s.token};
    if(opts.body!==undefined)headers['Content-Type']='application/json';
    const res=await fetch(s.url+path,{method:opts.method||'GET',headers,body:opts.body===undefined?undefined:JSON.stringify(opts.body),cache:'no-store',signal:controller.signal});
    if(!res.ok){let m='HTTP '+res.status;try{const d=await res.json();if(typeof d.detail==='string')m=d.detail;}catch{}const e=Error(m);e.status=res.status;throw e;}
    return opts.blob?await res.blob():await res.json();
  }catch(e){if(e.name==='AbortError')throw Error('Backend tidak merespons. Jika Render sleep, tunggu sekitar satu menit dan coba lagi.');throw e;}
  finally{clearTimeout(timer);}
}
function showEmpty(message){
  $('previewImage').hidden=true;$('empty').hidden=false;$('emptyText').textContent=message;$('screenBadge').hidden=true;
  if(imageURL){URL.revokeObjectURL(imageURL);imageURL=null;}$('previewImage').removeAttribute('src');
}
function duration(n){n=Math.max(0,Number(n)||0);return [Math.floor(n/3600),Math.floor(n/60)%60,Math.floor(n)%60].map(x=>String(x).padStart(2,'0')).join(':');}
function render(){
  const state=st?.state||'disconnected',active=!!session,ready=!!st?.preview_ready,working=state!=='idle'&&state!=='disconnected';
  $('state').dataset.state=state;$('stateText').textContent=labels[state]||state;
  $('connect').disabled=active||busy;$('disconnect').disabled=!active;
  $('apiUrl').disabled=active||busy;$('token').disabled=active||busy;
  $('preset').disabled=working||busy;
  $('prepare').disabled=!active||busy||working||!st;
  $('start').disabled=!active||busy||!st?.key_configured||!['idle','preview'].includes(state);
  $('pause').disabled=!active||busy||!(st?.desired==='stream')||state==='stopping';
  $('stop').disabled=!active||busy||!working||state==='stopping';
  $('refreshPreview').disabled=!active||!ready||previewBusy;
  $('controlToggle').disabled=!active||!ready;
  $('previewImage').classList.toggle('interactive',ready&&$('controlToggle').checked);
  $('previewStatus').textContent=active?(ready?' · '+st.resolution:' · '+(labels[state]||state)):' · Belum terhubung';
  $('duration').textContent=duration(st?.uptime);
  const fps=Number(st?.stats?.fps);
  $('actualFps').textContent=Number.isFinite(fps)&&st?.stats?.fps!==undefined?fps.toFixed(1):'—';
  $('targetFps').textContent='Target '+(st?.target_fps??'—')+' FPS';
  $('actualBitrate').textContent=st?.stats?.bitrate?.trim()||'—';$('speed').textContent='Encoding '+(st?.stats?.speed?.trim()||'—');
  $('memory').textContent=st?.memory?.used_mb!=null?Math.round(st.memory.used_mb)+' MB':'—';
  $('memoryLimit').textContent=st?.memory?.limit_mb!=null?'Limit '+Math.round(st.memory.limit_mb)+' MB':'Cloud container';
  $('retry').textContent='Reconnect: '+(st?.retry_count??0);
  $('keyCheck').dataset.ready=st?st.key_configured?'yes':'no':'unknown';
  $('keyCheck').lastElementChild.textContent=st?st.key_configured?'Stream key terpasang di Render':'YOUTUBE_STREAM_KEY belum diatur':'Stream key belum diketahui';
  if(st?.source)$('source').textContent=st.source;
  if(st&&working&&$('preset').value!==st.preset)$('preset').value=st.preset;
  const logs=st?.logs||[],sig=JSON.stringify(logs);
  if(sig!==lastLog){lastLog=sig;$('logs').replaceChildren();if(!logs.length){const p=document.createElement('p');p.textContent=active?'Cloud runner belum dimulai.':'Belum ada koneksi backend.';$('logs').append(p);}for(const line of logs){const div=document.createElement('div');div.className='logrow';const time=document.createElement('time'),body=document.createElement('span');time.textContent=new Date(line.time*1000).toLocaleTimeString('id-ID');body.textContent=line.message;div.append(time,body);$('logs').append(div);}$('logs').scrollTop=$('logs').scrollHeight;}
  if(!ready)showEmpty(active?(state==='idle'?'Klik Siapkan simulator cloud atau Mulai stream.':(st?.last_error||labels[state]||state)):'Hubungkan backend Render untuk memulai.');
}
function schedule(s){clearTimeout(poll);if(session===s)poll=setTimeout(()=>update(s),3000);}
async function update(s=session){
  if(session!==s||busy){if(s)schedule(s);return;}
  try{const next=await call('/api/status',{},s);if(session!==s)return;st=next;render();if(st.last_error)info(st.last_error,'error');else info(st.state==='sending'?'Encoder mengirim video. Konfirmasi status Live pada YouTube Studio.':'Cloud terhubung. '+(labels[st.state]||st.state)+'.','ok');}
  catch(e){if(session!==s)return;if(e.status===401){disconnect();info(e.message,'error');return;}info('Koneksi backend: '+e.message,'error');}
  finally{schedule(s);}
}
function schedulePreview(s){clearTimeout(previewPoll);if(session===s)previewPoll=setTimeout(()=>updatePreview(s),5000);}
async function updatePreview(s=session,force=false){
  if(session!==s||!s)return;
  if(previewBusy||(!force&&(!$('previewToggle').checked||document.hidden))||!st?.preview_ready){schedulePreview(s);return;}
  previewBusy=true;render();
  try{const blob=await call('/api/preview',{blob:true,timeout:12000},s);if(session!==s||!st?.preview_ready||!blob.type.startsWith('image/'))return;const next=URL.createObjectURL(blob),old=imageURL;imageURL=next;$('previewImage').src=next;$('previewImage').hidden=false;$('empty').hidden=true;$('screenBadge').hidden=false;if(old)URL.revokeObjectURL(old);}
  catch(e){if(session===s)$('previewStatus').textContent=' · Frame belum tersedia';}
  finally{previewBusy=false;render();schedulePreview(s);}
}
$('connect').onclick=async()=>{
  if(session||busy)return;let url,token=$('token').value.trim();
  try{url=cleanURL($('apiUrl').value);if(token.length<16||token.length>200)throw Error('Token relay tidak valid.');}catch(e){info(e.message,'error');return;}
  busy=true;render();info('Menghubungkan Render… cold start dapat memerlukan sekitar satu menit.');
  const s={url,token,id:++generation};
  try{const next=await call('/api/status',{timeout:95000},s);session=s;st=next;$('token').value='';$('apiUrl').value=url;try{localStorage.setItem('roguecast-cloud-url',url);}catch{}info('Backend terhubung.','ok');}
  catch(e){info('Gagal terhubung: '+e.message,'error');}
  finally{busy=false;render();if(session===s){schedule(s);updatePreview(s);}}
};
function disconnect(){
  session=null;st=null;generation++;clearTimeout(poll);clearTimeout(previewPoll);$('token').value='';$('controlToggle').checked=false;lastLog='';render();info('Dashboard terputus. Runner di server tidak dihentikan.');
}
$('disconnect').onclick=disconnect;
async function command(path,body){
  const s=session;if(!s||busy)return;busy=true;render();info('Mengirim perintah…');
  try{const next=await call(path,{method:'POST',body},s);if(session!==s)return;st=next;info('Perintah diterima.','ok');}
  catch(e){if(session===s)info(e.message,'error');}
  finally{busy=false;render();if(session===s)schedule(s);}
}
$('prepare').onclick=()=>command('/api/prepare',{preset:$('preset').value});
$('start').onclick=()=>command('/api/start',{preset:$('preset').value});
$('pause').onclick=()=>command('/api/pause');
$('stop').onclick=()=>{if(window.confirm('Hentikan encoder dan simulator di cloud?'))return command('/api/stop');};
$('showToken').onclick=()=>{const v=$('token').type==='password';$('token').type=v?'text':'password';$('showToken').textContent=v?'Sembunyikan':'Lihat';};
$('refreshPreview').onclick=()=>updatePreview(session,true);
$('previewToggle').onchange=()=>{if($('previewToggle').checked&&session)updatePreview(session);};
$('controlToggle').onchange=render;
$('fullscreen').onclick=async()=>{try{if(document.fullscreenElement)await document.exitFullscreen();else await $('screen').requestFullscreen();}catch(e){info('Fullscreen tidak tersedia.','error');}};
function point(e){const img=$('previewImage'),r=img.getBoundingClientRect(),iw=img.naturalWidth,ih=img.naturalHeight;if(!iw||!ih)return null;const scale=Math.min(r.width/iw,r.height/ih),w=iw*scale,h=ih*scale,xx=e.clientX-r.left-(r.width-w)/2,yy=e.clientY-r.top-(r.height-h)/2;if(xx<0||xx>w||yy<0||yy>h)return null;return {x:xx/w,y:yy/h};}
function canControl(){return session&&st?.preview_ready&&$('controlToggle').checked&&!$('previewImage').hidden;}
async function action(data){const s=session;if(!s)return;try{await call('/api/action',{method:'POST',body:data},s);if(session===s)updatePreview(s,true);}catch(e){if(session===s)info(e.message,'error');}}
$('previewImage').addEventListener('pointerdown',e=>{if(!canControl())return;pointer=point(e);if(pointer){e.preventDefault();$('previewImage').setPointerCapture(e.pointerId);}});
$('previewImage').addEventListener('pointerup',e=>{if(!pointer)return;const start=pointer;pointer=null;const end=point(e);if(!end||!canControl())return;const drag=Math.hypot(end.x-start.x,end.y-start.y)>.015;action(drag?{kind:'drag',...start,x2:end.x,y2:end.y}:{kind:'click',...end});});
$('previewImage').addEventListener('pointercancel',()=>{pointer=null;});
$('previewImage').addEventListener('wheel',e=>{if(!canControl())return;const p=point(e);if(!p)return;e.preventDefault();action({kind:'wheel',...p,delta:Math.max(-1200,Math.min(1200,Math.round(e.deltaY)))});},{passive:false});
function tick(){const d=new Date(),p=n=>String(n).padStart(2,'0');$('clock').textContent=p(d.getDate())+'-'+p(d.getMonth()+1)+'-'+d.getFullYear()+' '+p(d.getHours())+':'+p(d.getMinutes())+':'+p(d.getSeconds());}
setInterval(tick,1000);tick();render();
// Closing this page never sends a backend stop command; cloud runner is independent.
})();
