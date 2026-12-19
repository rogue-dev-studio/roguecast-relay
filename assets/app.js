'use strict';
(() => {
  const $ = id => document.getElementById(id);
  const DEFAULT_SOURCE = 'https://rogue-dev-studio.github.io/ecosystem-simulator/';
  const STORE = 'roguecast-settings-v1';
  const defaults = { sourceUrl: DEFAULT_SOURCE, relayUrl: '', quality: '1080', fps: '30', bitrate: '6000', includeAudio: true, showClock: true, showLabel: true, sceneTitle: 'RoguePond · Living Ecosystem' };
  let saved = {};
  try { saved = JSON.parse(localStorage.getItem(STORE) || '{}') || {}; } catch {}
  for (const [id, value] of Object.entries(defaults)) {
    const el = $(id), next = typeof saved[id] === typeof value ? saved[id] : value;
    if (typeof value === 'boolean') el.checked = next; else el.value = next;
    el.addEventListener('change', save);
  }
  function save() {
    try { localStorage.setItem(STORE, JSON.stringify(Object.fromEntries(Object.keys(defaults).map(id => [id, $(id).type === 'checkbox' ? $(id).checked : $(id).value])))); } catch {}
  }
  function sourceURL() {
    const u = new URL($('sourceUrl').value.trim());
    if (u.protocol !== 'https:' && !(u.protocol === 'http:' && ['localhost','127.0.0.1','[::1]'].includes(u.hostname))) throw Error('Gunakan URL HTTPS (HTTP hanya untuk localhost).');
    if (u.username || u.password) throw Error('URL sumber tidak boleh berisi kredensial.');
    return u;
  }
  function stageURL() {
    const url = new URL('stage.html', location.href);
    url.searchParams.set('source', sourceURL().href);
    url.searchParams.set('clock', $('showClock').checked ? '1':'0');
    url.searchParams.set('label', $('showLabel').checked ? '1':'0');
    url.searchParams.set('title', $('sceneTitle').value.trim() || defaults.sceneTitle);
    return url.href;
  }
  let media = null, busy = false, session = null, streamingSince = 0, bytes = 0, rateBytes = 0, rateTime = performance.now();
  function log(message, kind='') {
    const row = document.createElement('div'); row.className = 'logentry ' + kind;
    const time = document.createElement('time'); time.textContent = new Date().toLocaleTimeString('id-ID');
    const body = document.createElement('span'); body.textContent = message;
    row.append(time,body); $('logList').append(row);
    while ($('logList').children.length > 100) $('logList').firstChild.remove();
    $('logList').scrollTop = $('logList').scrollHeight;
  }
  function feedback(message, kind='') { $('feedback').textContent=message; $('feedback').className='feedback '+kind; }
  function report(message, kind='') { feedback(message,kind); log(message,kind); }
  function refreshControls() {
    const active = !!media, locked = !!session || busy;
    $('captureBtn').disabled = active || locked;
    $('stopCaptureBtn').disabled = !active || busy;
    $('startBtn').disabled = !active || locked;
    $('stopBtn').disabled = !session || session.stopping;
    for (const id of ['sourceUrl','applySource','quality','fps','bitrate','includeAudio','relayUrl','relayToken','streamKey']) $(id).disabled = locked || (active && ['quality','fps','includeAudio','sourceUrl','applySource'].includes(id));
    const state = session ? session.stopping ? 'connecting' : session.ready ? 'sending' : 'connecting' : active ? 'capture' : 'idle';
    const labels = {idle:'Standby',capture:'Capture aktif',connecting:session?.stopping?'Menghentikan…':'Menghubungkan…',sending:'Mengirim video'};
    $('statePill').dataset.state=state; $('stateLabel').textContent=labels[state];
    $('encoderMetric').textContent = session ? session.ready?'Aktif':'Connecting' : 'Offline';
    $('encoderHint').textContent = session?.ready ? 'Relay online · cek YouTube Studio' : 'Relay belum terhubung';
  }
  function loadSource() { const u=sourceURL(); if (!media) $('sourceFrame').src=u.href; save(); }
  try { loadSource(); } catch { $('sourceUrl').value=DEFAULT_SOURCE; loadSource(); }
  $('applySource').onclick=()=>{ try{loadSource();report('Sumber diperbarui.','ok');}catch(e){report(e.message,'error');}};
  $('openSource').onclick=()=>{try{window.open(sourceURL().href,'_blank','noopener,noreferrer');}catch(e){report(e.message,'error');}};
  $('openStage').onclick=()=>{try{window.open(stageURL(),'_blank','noopener,noreferrer');}catch(e){report(e.message,'error');}};
  async function copyStage() { try { const url=stageURL(); if (navigator.clipboard && window.isSecureContext) await navigator.clipboard.writeText(url); else { const f=document.createElement('textarea');f.value=url;document.body.append(f);f.select();const ok=document.execCommand('copy');f.remove();if(!ok) throw Error('Clipboard tidak tersedia. Buka scene dan salin URL dari address bar.'); } report('URL broadcast scene disalin.','ok'); } catch(e) { report(e.message,'error'); } }
  $('copyStage').onclick=$('copyObs').onclick=copyStage;
  $('toggleKey').onclick=()=>{const el=$('streamKey'),show=el.type==='password';el.type=show?'text':'password';$('toggleKey').textContent=show?'Sembunyikan':'Lihat';$('toggleKey').setAttribute('aria-label',show?'Sembunyikan stream key':'Tampilkan stream key');};
  $('fullscreen').onclick=async()=>{try{if(document.fullscreenElement) await document.exitFullscreen();else await $('screen').requestFullscreen();}catch(e){report('Fullscreen tidak tersedia: '+e.message,'error');}};
  $('clearLog').onclick=()=>{$('logList').replaceChildren();};
  $('quality').addEventListener('change',()=>{ $('bitrate').value=$('quality').value==='720'?($('fps').value==='60'?'4500':'3000'):($('fps').value==='60'?'9000':'6000');save(); });
  $('fps').addEventListener('change',()=>{ $('bitrate').value=$('quality').value==='720'?($('fps').value==='60'?'4500':'3000'):($('fps').value==='60'?'9000':'6000');save(); });

  function clearCapture() {
    const old=media;media=null;
    if(old) old.getTracks().forEach(t=>t.stop());
    $('captureVideo').srcObject=null;$('captureVideo').hidden=true; $('sourceFrame').hidden=false;
    $('previewMode').textContent='/ Sumber web';$('screenLabel').lastChild.textContent=' SOURCE · ROGUEPOND';
    $('captureInfo').textContent='Pilih tab sumber untuk memulai capture.';$('resolutionReadout').textContent='—';
    try{loadSource();}catch{}
    refreshControls();
  }
  $('captureBtn').onclick=async()=>{
    if (!navigator.mediaDevices?.getDisplayMedia) {report('Browser tidak mendukung tab capture. Gunakan Chrome/Edge desktop melalui HTTPS atau localhost.','error');return;}
    busy=true;refreshControls();
    try{
      const h=Number($('quality').value),fps=Number($('fps').value);
      media=await navigator.mediaDevices.getDisplayMedia({ video:{width:{ideal:Math.round(h*16/9)},height:{ideal:h},frameRate:{ideal:fps,max:fps},displaySurface:'browser'}, audio:$('includeAudio').checked, preferCurrentTab:false, selfBrowserSurface:'exclude', surfaceSwitching:'exclude' });
      const track=media.getVideoTracks()[0]; if(!track) throw Error('Tidak ada video pada capture.');
      track.addEventListener('ended',()=>{if(media?.getVideoTracks()[0]===track){report('Capture dihentikan oleh browser.'); if(session) stopStream();clearCapture();}});
      $('sourceFrame').src='about:blank';$('sourceFrame').hidden=true;
      $('captureVideo').srcObject=media; $('captureVideo').hidden=false; $('captureVideo').play().catch(()=>{});
      $('previewMode').textContent='/ Capture';$('screenLabel').lastChild.textContent=' CAPTURE · PROGRAM';
      const s=track.getSettings();$('resolutionReadout').textContent=(s.width&&s.height?s.width+'×'+s.height:'Capture')+(s.frameRate?' · '+Math.round(s.frameRate)+' fps':'');
      const audio=media.getAudioTracks().length>0;
      $('captureInfo').textContent=audio?'Video + audio tab aktif.':'Capture video aktif · relay akan menambah audio diam.';
      report('Capture siap. Isi alamat relay, token dan stream key.','ok');
    }catch(e){if(media)clearCapture();report(e.name==='NotAllowedError'?'Capture dibatalkan atau izin ditolak.':e.message,'error');}
    finally{busy=false;refreshControls();}
  };
  $('stopCaptureBtn').onclick=()=>{if(session)stopStream();clearCapture();report('Capture dihentikan.');};

  function relayConfig() {
    const address = new URL($('relayUrl').value.trim());
    if(!['wss:','ws:'].includes(address.protocol)) throw Error('Alamat relay harus menggunakan wss:// atau ws://.');
    if(address.username || address.password || address.search || address.hash) throw Error('URL relay tidak boleh berisi kredensial, query atau fragment.');
    if(address.protocol==='ws:' && !['localhost','127.0.0.1','[::1]'].includes(address.hostname)) throw Error('Untuk relay online wajib gunakan wss://.');
    if(address.protocol==='ws:' && location.protocol==='https:') throw Error('GitHub Pages HTTPS memerlukan WSS; gunakan relay HTTPS atau buka studio di localhost.');
    const token=$('relayToken').value.trim(), key=$('streamKey').value.trim(), bitrate=Number($('bitrate').value), height=Number($('quality').value), fps=Number($('fps').value);
    if(token.length<16||token.length>200) throw Error('Token relay harus 16–200 karakter.');
    if(!/^[A-Za-z0-9_-]{8,120}$/.test(key)) throw Error('Masukkan YouTube stream key yang valid.');
    if(!Number.isInteger(bitrate)||bitrate<1000||bitrate>12000) throw Error('Bitrate harus 1000–12000 kbps.');
    if(![720,1080].includes(height)||![30,60].includes(fps)) throw Error('Resolusi/FPS tidak valid.');
    if(typeof MediaRecorder==='undefined') throw Error('MediaRecorder tidak didukung browser ini.');
    const types=['video/webm;codecs=vp8,opus','video/webm;codecs=vp9,opus','video/webm'];
    const mime=types.find(t=>MediaRecorder.isTypeSupported(t));
    if(!mime) throw Error('Gunakan browser desktop yang mendukung MediaRecorder WebM.');
    return {address:address.href, token, key, bitrate, height, fps, mime, hasAudio:media.getAudioTracks().length>0};
  }
  function endSession(s,message,kind='') {
    if(session!==s)return;
    session=null;clearTimeout(s.timeout);clearTimeout(s.stopTimeout);
    if(s.recorder?.state!=='inactive' && s.recorder) {try{s.recorder.stop();}catch{}}
    if(s.ws.readyState<2) {try{s.ws.close();}catch{}}
    streamingSince=0;rateBytes=bytes;rateTime=performance.now();$('rateMetric').textContent='0 kbps · browser → relay';
    report(message,kind);refreshControls();
  }
  function startRecorder(s,cfg){
    if(session!==s || !media || s.stopping)return;
    try {
      s.recorder=new MediaRecorder(media,{mimeType:cfg.mime,videoBitsPerSecond:Math.min(cfg.bitrate*1000,12000000),audioBitsPerSecond:128000});
      s.recorder.ondataavailable=event=>{
        if(session!==s || !event.data.size || s.ws.readyState!==WebSocket.OPEN)return;
        if(s.ws.bufferedAmount+event.data.size>16*1024*1024){endSession(s,'Koneksi terlalu lambat; stream dihentikan agar buffer tidak menumpuk.','error');return;}
        try{s.ws.send(event.data);bytes+=event.data.size; if(!streamingSince)streamingSince=Date.now();}catch{endSession(s,'Gagal mengirim data video.','error');}
      };
      s.recorder.onerror=()=>endSession(s,'MediaRecorder gagal merekam capture.','error');
      s.recorder.onstop=()=>{if(session===s&&s.ws.readyState===WebSocket.OPEN){try{s.ws.send(JSON.stringify({type:'stop'}));}catch{endSession(s,'Koneksi relay telah ditutup.','error');}}};
      s.recorder.start(500);s.ready=true;clearTimeout(s.timeout);
      report('Relay menerima capture. Pastikan preview muncul di YouTube Studio, kemudian mulai live jika diperlukan.','ok');refreshControls();
    }catch(e){endSession(s,'Encoder browser gagal dimulai: '+e.message,'error');}
  }
  $('startBtn').onclick=()=>{
    if(session||!media)return;
    let cfg,ws;try{cfg=relayConfig();ws=new WebSocket(cfg.address);}catch(e){report(e.message,'error');return;}
    const s={ws,ready:false,recorder:null,stopping:false};session=s;bytes=0;rateBytes=0;rateTime=performance.now();streamingSince=0;$('timer').textContent='00:00:00';$('dataMetric').textContent='0 MB';
    s.timeout=setTimeout(()=>endSession(s,'Relay tidak merespons. Periksa URL, TLS, token dan server.','error'),15000);
    ws.onopen=()=>{if(session!==s)return;ws.send(JSON.stringify({type:'start', token:cfg.token, key:cfg.key,height:cfg.height,fps:cfg.fps,bitrate:cfg.bitrate,hasAudio:cfg.hasAudio}));cfg.token='';cfg.key='';};
    ws.onmessage=e=>{if(session!==s||typeof e.data!=='string')return;let m;try{m=JSON.parse(e.data);}catch{endSession(s,'Respons relay tidak valid.','error');return;}
      if(m.type==='ready'&&!s.ready)startRecorder(s,cfg);
      else if(m.type==='publishing')report('FFmpeg mengirim video. Status publik/Live harus dikonfirmasi di YouTube Studio.','ok');
      else if(m.type==='stopped')endSession(s,'Stream dihentikan.','ok');
      else if(m.type==='error')endSession(s,typeof m.message==='string'?m.message:'Relay gagal.','error');
    };
    ws.onerror=()=>endSession(s,'Tidak dapat terhubung ke relay. Periksa jaringan, alamat WSS dan origin.','error');
    ws.onclose=()=>{if(session===s)endSession(s,s.stopping?'Stream dihentikan.':'Koneksi relay terputus.',s.stopping?'ok':'error');};
    report('Menghubungkan ke relay…');refreshControls();
  };
  function stopStream(){
    const s=session;if(!s||s.stopping)return;s.stopping=true;refreshControls();
    s.stopTimeout=setTimeout(()=>endSession(s,'Stream dihentikan (koneksi relay ditutup).'),15000);
    if(s.recorder&&s.recorder.state!=='inactive'){try{s.recorder.stop();}catch{endSession(s,'Stream dihentikan.');}}
    else if(s.ws.readyState===WebSocket.OPEN){try{s.ws.send(JSON.stringify({type:'stop'}));}catch{endSession(s,'Stream dihentikan.');}}
    else endSession(s,'Stream dihentikan.');
    if(session===s)feedback('Menutup stream…');
  }
  $('stopBtn').onclick=stopStream;
  function clock(){const d=new Date(),pad=n=>String(n).padStart(2,'0');$('clock').textContent=pad(d.getDate())+'-'+pad(d.getMonth()+1)+'-'+d.getFullYear()+' '+pad(d.getHours())+':'+pad(d.getMinutes())+':'+pad(d.getSeconds());}
  function metrics(){clock(); if(streamingSince){const elapsed=Math.floor((Date.now()-streamingSince)/1000);$('timer').textContent=[Math.floor(elapsed/3600),Math.floor(elapsed/60)%60,elapsed%60].map(n=>String(n).padStart(2,'0')).join(':');} $('dataMetric').textContent=(bytes/1000000).toFixed(1)+' MB';const now=performance.now(), delta=now-rateTime;if(delta>=900){const kbps=Math.round((bytes-rateBytes)*8/delta);$('rateMetric').textContent=kbps.toLocaleString('id-ID')+' kbps · browser → relay';rateBytes=bytes;rateTime=now;}}
  setInterval(metrics,1000);metrics();refreshControls();log('Studio siap. Sumber default RoguePond.');
  window.addEventListener('pagehide',()=>{if(session)session.ws.close();if(media)media.getTracks().forEach(t=>t.stop());});
})();
