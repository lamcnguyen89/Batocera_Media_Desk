// Chiptune collection views and a queue shared by browser and Kodi playback.
const Chiptunes=(()=>{
'use strict'
const el=id=>document.getElementById(id), audio=new Audio()
const fmtTime=t=>Number.isFinite(t)&&t>0?Math.floor(t/60)+':'+String(Math.floor(t%60)).padStart(2,'0'):'0:00'
const compare=new Intl.Collator(undefined,{numeric:true,sensitivity:'base'}).compare
const units=t=>t.seconds?fmtTime(t.seconds):'–'
const short=t=>t.path.split('/').pop().replace(/\.[^.]+$/,'')
let records=[],lookup=new Map(),mixes=[],unsupported=[],selected=new Set()
let currentView='Songs',group='',mixId=0,visibleRows=[],scanTimer,serial=0,active=false
let order=[],cursor=-1,now=null,cycle=0,shuffled=false,repeat=0,busy=false,playing=false
let kodi={},remoteFile='',remoteSeen=false,failedCycle=-1,seekHeld=false,recorded=false
let kodiCommand=Promise.resolve(),openedFile=''
let context,analyser,spectrum,raf,prepared=0,manualEnd=-1
const remote=()=>el('chPlace').value==='kodi'
const usable=t=>t&&!t.reason&&!unsupported.includes(t.fmt)
const mix=()=>mixes.find(m=>m.id===mixId)
// Rebuild a select while preserving its current value when that option still exists.
const options=(select,entries,value)=>{
 select.replaceChildren()
 for(const [id,label] of entries)select.add(new Option(label,id))
 select.value=value
 if(select.selectedIndex<0)select.selectedIndex=0
}
// Add a Chiptunes action with an optional tooltip and accessible name.
function act(parent,label,fn,hint){
 const b=button(parent,label,fn)
 if(hint){b.title=hint;b.setAttribute('aria-label',hint)}
 return b
}
// Switch the Chiptunes panels and visualizer as the browser enters or leaves the view.
function visible(on){
 active=on
 document.body.classList.toggle('chipping',on)
 el('chips').hidden=el('chipDock').hidden=!on
 if(!on)clearTimeout(scanTimer)
 if(on)meter()
 const back=el('chipBack')
 if(back)back.hidden=on||!now
}
// Bind controls once, draw the current view and fetch updated catalog data.
async function open(){
 if(!el('chSearch').dataset.ready)init()
 draw()
 await refresh()
}
// Replace catalog data, reconcile selections and queue IDs, then redraw.
async function refresh(){
 const seq=++serial
 const data=await api('chips')
 if(seq!==serial||!data)return
 records=data.tracks
 lookup=new Map(records.map(t=>[t.id,t]))
 mixes=data.mixes;unsupported=data.unsupported
 for(const id of selected)if(!lookup.has(id))selected.delete(id)
 const at=order.slice(0,cursor+1).filter(id=>usable(lookup.get(id))).length
 order=order.filter(id=>usable(lookup.get(id)));cursor=at-1
 if(now)now=lookup.get(now.id)||now
 const formats=[...new Set(records.map(t=>t.fmt))].sort()
 options(el('chFormat'),[['','All formats'],['ready','Playable formats'],...formats.map(f=>[f,f.toUpperCase()])],el('chFormat').value)
 if(mixId&&!mix())mixId=0
 updateDock()
 draw()
 progress(data.state)
}
// Show scan state and poll it until a final catalog refresh is needed.
function progress(state){
 clearTimeout(scanTimer)
 el('chRescan').disabled=state.busy
 el('chRescan').textContent=state.busy?'Indexing…':'Rescan'
 if(state.error)notice('Scan failed. Check the music folder.')
 if(state.busy&&active)scanTimer=setTimeout(async()=>{
   const next=await api('chips/scan')
   if(next.busy)progress(next);else await refresh()
 },1800)
}
// Select a Chiptunes view and reset its local search, filter and default sort.
function view(v,band='',id=0){
 currentView=v;group=band;mixId=id
 el('chSearch').value='';el('chFormat').value=''
 el('chSort').value=['Queue','Playlists'].includes(v)?'original':v==='Recent'?'recent':'title'
 draw()
}
// Apply the selected chiptune ordering while retaining the original order when requested.
function sortTracks(rows){
 const key=el('chSort').value
 if(key==='original')return rows
 const field=key==='reverse'?'title':key.replace(/-desc$/,'')
 const direction=key==='reverse'||key.endsWith('-desc')?-1:1
 return rows.sort((a,b)=>{
   if(key==='seconds')return (a.seconds||Infinity)-(b.seconds||Infinity)
   if(key==='plays'||key==='recent')return b[key]-a[key]
   if(!a[field]!==!b[field])return a[field]?-1:1
   return direction*compare(a[field],b[field])||compare(a.title,b.title)
 })
}
// Build the current collection or track view. Queue positions remain tied to the underlying order after filtering.
function draw(){
 if(!active)return
 const nav=el('chNav'),line=el('chLine'),list=el('chList'),meta=el('chMeta')
 trackWindow=null
 nav.replaceChildren();line.replaceChildren();list.replaceChildren();meta.replaceChildren()
 for(const name of ['Songs','Groups','Playlists','Favorites','Recent','Queue'])
   act(nav,name,()=>view(name)).className=currentView===name?'active':''
 const queueView=currentView==='Queue',collection=currentView==='Playlists'&&!mixId
 const cards=collection||currentView==='Groups'&&!group
 el('chSort').hidden=cards||queueView
 el('chFormat').hidden=collection||queueView
 const q=el('chSearch').value.trim().toLowerCase().split(/\s+/)
 const match=s=>q.every(w=>s.toLowerCase().includes(w))
 const format=el('chFormat').value
 const filter=t=>(!format||format==='ready'&&usable(t)||format===t.fmt)&&match([t.title,t.author,t.path,t.fmt].join(' '))
 const hint=el('chHint');hint.textContent=''
 if(group||mixId){
   act(line,'← '+currentView,()=>view(currentView))
   add(line,'h2',group||mix().title)
 }
 if(mixId){
   act(line,'Rename',async()=>{const title=prompt('Playlist name',mix().title);if(title?.trim())await updateMix({...mix(),title})})
   act(line,'Delete',async()=>{if(confirm('Delete this playlist? Audio files will stay in your library.')){await api('chips/mix',{id:mixId,remove:true});view('Playlists');await refresh()}})
 }
 if(cards){
   visibleRows=[]
   const box=add(list,'div','');box.id='chCards'
   if(collection){
     const found=mixes.filter(m=>match(m.title))
     add(meta,'span',found.length+' playlists')
     act(meta,'+ New playlist',()=>showMix([]))
     for(const m of found){
       const b=act(box,'',()=>view('Playlists','',m.id))
       add(b,'b',m.title);add(b,'small',m.tracks.filter(i=>lookup.has(i)).length+' tracks')
     }
     if(!mixes.length)hint.textContent='Select tracks in Songs to build your first playlist.'
   }else{
     const groups=new Map()
     for(const t of records.filter(filter))groups.set(t.band,(groups.get(t.band)||0)+1)
     add(meta,'span',groups.size+' groups')
     for(const [band,n] of [...groups].sort((a,b)=>compare(a[0],b[0]))){
       const b=act(box,'',()=>view('Groups',band))
       add(b,'b',band);add(b,'small',n+' tracks')
     }
   }
   return
 }
 let tracks=queueView?order.map(id=>lookup.get(id)):mixId?mix().tracks.map(id=>lookup.get(id)):records
 tracks=tracks.filter(t=>t&&(!group||t.band===group)&&(currentView!=='Favorites'||t.fav)&&(currentView!=='Recent'||t.plays))
 if(!queueView)sortTracks(tracks)
 visibleRows=tracks.map((t,index)=>({t,index})).filter(o=>queueView?match(o.t.path+' '+o.t.title):filter(o.t))
 const ids=visibleRows.map(o=>o.t.id)
 const ready=visibleRows.filter(o=>usable(o.t))
 const playable=ready.map(o=>o.t.id)
 add(meta,'span',ids.length.toLocaleString()+' tracks'+(selected.size?' · '+selected.size+' selected':''))
 const actions=add(meta,'div','');actions.className='bar'
 if(!queueView){
   const playAll=act(actions,'▶ Play all',()=>start(playable,0));playAll.className='primary';playAll.disabled=!playable.length
   act(actions,'Shuffle play',()=>{shuffled=true;start(playable,Math.floor(Math.random()*playable.length))}).disabled=!playable.length
 }else{
   act(actions,'Clear queue',()=>{order=[];cursor=-1;manualEnd=-1;stop()})
 }
 act(actions,selected.size?'Save selection':queueView?'Save queue':'+ Playlist',()=>showMix(selected.size?[...selected]:queueView?order:[]))
 if(selected.size){
   act(actions,'Queue selected',()=>{append([...selected]);selected.clear();draw()})
   act(actions,'Clear',()=>{selected.clear();draw()})
   if(mixId)act(actions,'Remove selected',async()=>{const m=mix();await updateMix({...m,tracks:m.tracks.filter(k=>!selected.has(k))});selected.clear();draw()})
 }
 if(ids.length!==playable.length)hint.textContent=(ids.length-playable.length)+(ids.length-playable.length===1?' track unavailable.':' tracks unavailable.')+' Play all skips unavailable tracks.'
 if(!ids.length)hint.textContent=queueView?'Queue a track with + or choose Play all.':mixId?'Select tracks in Songs, then save them to this playlist.':'No matching tracks.'
 const head=add(list,'div','');head.className='headings chLegend'
 const select=add(head,'input','');select.type='checkbox';select.title='Select all matching tracks';select.setAttribute('aria-label',select.title)
 select.checked=ids.length>0&&ids.every(id=>selected.has(id))
 select.indeterminate=!select.checked&&ids.some(id=>selected.has(id))
 select.onchange=()=>{for(const id of ids)select.checked?selected.add(id):selected.delete(id);draw()}
 const columns=add(head,'div','');columns.className='track-fields'
 const sort=el('chSort')
 for(const [label,asc,desc] of [['Name','title','reverse'],['Composer','author','author-desc'],['Group','band','band-desc']]){
   if(queueView)add(columns,'span',label)
   else act(columns,label+(sort.value===asc?' ↑':sort.value===desc?' ↓':''),()=>{
     sort.value=sort.value===asc?desc:asc
     draw()
   })
 }
 showTrackList(list,visibleRows,entry=>{
   const {t,index}=entry
   const row=document.createElement('div');row.className='track chSong'+(t.id===now?.id?' playing':'')
   const check=add(row,'input','');check.type='checkbox';check.checked=selected.has(t.id);check.setAttribute('aria-label','Select '+t.title)
   check.onchange=()=>{check.checked?selected.add(t.id):selected.delete(t.id);draw()}
   const go=()=>queueView?playAt(index):start(playable,ready.indexOf(entry))
   const can=usable(t)
   const cells=add(row,'div','');cells.className='track-fields'
   const name=act(cells,'',go,can?'Play '+t.title:t.reason||'No decoder installed')
   name.className='chInfo';name.disabled=!can;name.title=t.path
   add(name,'b',t.title)
   const info=[short(t)!==t.title?short(t):'',t.fmt.toUpperCase(),units(t),!can?t.reason||'Needs decoder':'',t.plays?t.plays+' plays':''].filter(Boolean)
   add(name,'small',info.join(' · '))
   const author=t.author||'Unknown composer'
   add(cells,'span',author).title=author
   act(cells,t.band,()=>view('Groups',t.band),t.band).className='chBand'
   act(row,t.fav?'♥':'♡',async()=>{
      const fav=!t.fav;await api('chips/'+t.id+'/mark',{fav});t.fav=fav;draw()
   },t.fav?'Remove favorite':'Favorite').className=t.fav?'liked':''
   if(queueView)act(row,'×',()=>removeQueued(index),'Remove from queue')
   else act(row,'+',()=>append([t.id]),'Add to queue').disabled=!can
   return row
 })
 paintTracks()
}
// Save a mix change and reload playlist data from the server.
async function updateMix(data){
 const res=await api('chips/mix',data)
 await refresh()
 return res.id
}
let saving=[]
// Open the playlist dialog for the selected tracks or current queue.
function showMix(ids){
 saving=[...ids]
 const picker=el('mixTarget')
 options(picker,[['','New playlist'],...mixes.map(m=>[m.id,'Add to '+m.title])],'')
 picker.hidden=!ids.length;el('mixName').value='';picker.onchange()
 el('mixMessage').textContent=ids.length+' tracks'
 el('mixDialog').showModal()
}
// Queue playable tracks after existing manual additions or at the end when stopped.
function append(ids){
 const ready=ids.filter(i=>usable(lookup.get(i)))
 if(now&&cursor>=0){
   const pos=Math.min(order.length,Math.max(cursor,manualEnd)+1)
   order.splice(pos,0,...ready);manualEnd=pos+ready.length-1
 }else order.push(...ready)
 notice(ready.length+' added to queue');updateDock()
}
// Remove a queued entry and adjust playback and insertion positions.
function removeQueued(i){
 if(cursor===i)stop()
 order.splice(i,1)
 if(i<=cursor)cursor--
 if(i<=manualEnd)manualEnd--
 draw();updateDock()
}
// Randomize an array in place using a Fisher–Yates shuffle.
function shuffle(a){
 for(let i=a.length-1;i>0;i--){let j=Math.floor(Math.random()*(i+1));[a[i],a[j]]=[a[j],a[i]]}
 return a
}
// Replace the queue from the selected list and position, preserving the clicked track when shuffling.
function start(ids,i){
 if(!ids.length||i<0)return
 manualEnd=-1;order=ids.slice()
 if(shuffled){const first=order.splice(i,1)[0];shuffle(order);order.unshift(first);i=0}
 playAt(i)
}
// Move through the queue, honoring repeat and skipping entries that are no longer playable.
function advance(delta=1,auto=false){
 if(!order.length)return
 if(auto&&repeat===2&&usable(lookup.get(order[cursor]))){playAt(cursor);return}
 let i=cursor+delta
 for(let remaining=order.length;remaining>0;remaining--,i+=delta){
   if(i<0)i=repeat===1?order.length-1:0
   if(i>=order.length){
     if(repeat!==1)break
     i=0
   }
   if(usable(lookup.get(order[i]))){playAt(i);return}
 }
 cursor=-1;stop()
}
// Record one play for the current playback attempt after audio actually starts.
function mark(){
 if(recorded||!now)return
 recorded=true;now.plays++;now.recent=Math.floor(Date.now()/1000)
 api('chips/'+now.id+'/mark',{played:true})
}
// Serialize Kodi commands so a delayed open cannot overtake a later stop.
function commandKodi(command){
 // A Stop issued while Kodi is opening a track must run after that open.
 const result=kodiCommand.then(command)
 kodiCommand=result.catch(()=>{})
 return result
}
// Cancel pending handoffs, release browser audio and stop Kodi only if it still owns this staged track.
function stop(){
 ++cycle
 commandKodi(async()=>{
   if(!openedFile)return
   const file=openedFile
   openedFile=''
   const state=await api('status')
   if(state?.chip===file)await api('control',{op:'Stop',id:state.id})
 }).catch(e=>notice(e.message))
 remoteFile='';remoteSeen=false;busy=playing=false;now=null
 audio.pause();audio.removeAttribute('src');audio.load();updateDock();draw()
}
// Handle the shared footer's Stop request when Kodi is playing a track owned by Chiptunes.
function stopKodi(){
 if(!remoteFile||kodi.chip!==remoteFile)return false
 stop()
 return true
}
// Report one failure per playback attempt and advance when another track is available.
function failure(msg){
 if(failedCycle===cycle)return
 failedCycle=cycle
 notice(msg);busy=playing=false;remoteFile='';updateDock()
 if(cursor+1<order.length&&repeat!==2){
   const token=cycle;setTimeout(()=>{if(token===cycle)advance(1,true)},1600)
 }
}
// Play a queue position through the browser or stage it for Kodi. The cycle token guards asynchronous handoffs.
async function playAt(i){
 const t=lookup.get(order[i]);if(!usable(t)){notice('Track unavailable. Try rescanning.');return}
 const token=++cycle
 cursor=i;busy=true;playing=false;now=t;recorded=false;remoteFile='';remoteSeen=false;prepared=0
 audio.pause();updateDock();draw()
 if(remote()){
   try{
     await commandKodi(async()=>{
       if(cycle!==token)return
       const res=await api('chips/'+t.id+'/kodi',{})
       openedFile=res.file
       if(cycle===token){remoteFile=openedFile;t.seconds=res.seconds}
     })
     if(cycle!==token)return
     watchKodi(token)
     setTimeout(()=>{if(token===cycle&&!remoteSeen)failure('Kodi did not start this track.')},12000)
   }catch(e){if(token===cycle)failure(e.message)}
 }else{
   connectAudio()
   audio.src='/chips/'+t.id+'/audio'
   try{await audio.play()}catch(e){
     if(token!==cycle)return
     if(e.name==='NotAllowedError'){busy=false;updateDock();notice('Tap Play to resume.')}
     else failure('Could not decode '+t.title)
   }
 }
}
// Poll actively during Kodi chiptune playback so completion can advance the browser-managed queue.
async function watchKodi(token){
 if(token!==cycle||!remoteFile)return
 try{await pollKodi()}catch{}finally{
   if(token===cycle&&remoteFile)setTimeout(()=>watchKodi(token),650)
 }
}
// Match Kodi's reported file to the staged track and detect when playback ends or changes source.
function status(s,token){
 if(token!==cycle)return
 kodi=s
 if(!remote())return
 if(!seekHeld&&s.volume!=null)el('chVolume').value=s.volume
 if(!remoteFile)return
 if(s.chip===remoteFile){
    remoteSeen=true;busy=false;playing=!!s.speed
    if(playing)mark()
    updateDock()
 }else if(remoteSeen&&!s.offline){
    remoteFile='';remoteSeen=false
    if(s.id==null)advance(1,true)
    else{now=null;playing=busy=false;updateDock()}
 }
}
// Update the seek display and prepare the upcoming render near the end of a track.
function paintTime(){
 const seconds=remote()?now?.seconds:audio.duration
 const at=remote()?((kodi.chip===remoteFile?kodi.percentage:0)||0)*seconds/100:audio.currentTime
 el('chPassed').textContent=fmtTime(at);el('chLength').textContent=fmtTime(seconds)
 if(!seekHeld)el('chSeek').value=seconds?at*100/seconds:0
 if(playing&&seconds-at<20&&prepared!==cycle){
    prepared=cycle
    const id=order[cursor+1]
    if(id&&repeat!==2)api('chips/'+id+'/prepare',{}).catch(()=>{})
 }
}
// Refresh transport labels, enabled states and playback details from the current queue state.
function updateDock(){
 el('chName').textContent=now?.title||'Choose a track'
 el('chDetail').textContent=(busy?'Preparing audio… · ':'')+(now?[now.band,now.fmt.toUpperCase(),(cursor+1)+' / '+order.length].join(' · '):remote()?'Kodi output':'Browser output')
 labelPlayerControl(el('chPlay'),now&&!busy&&!playing?'Resume':'Play')
 el('chPlay').disabled=busy||playing
 el('chPause').disabled=!playing
 el('chStop').disabled=!now
 el('chPrev').disabled=busy||cursor<0||!order.length
 el('chNext').disabled=busy||!order.length||(cursor+1>=order.length&&repeat!==1)
 el('chShuffle').classList.toggle('active',shuffled)
 el('chShuffle').setAttribute('aria-pressed',shuffled)
 const repeatControl=el('chRepeat')
 repeatControl.querySelector('use').setAttribute('href',repeat===2?'#icon-repeat-one':'#icon-repeat')
 labelPlayerControl(repeatControl,['Repeat off','Repeat all','Repeat one'][repeat])
 repeatControl.classList.toggle('active',!!repeat)
 repeatControl.setAttribute('aria-pressed',repeat!==0)
 el('chQueueCount').textContent=order.length
 labelPlayerControl(el('chQueue'),'Queue ('+order.length+' tracks)')
 el('chSeek').disabled=!now||busy
 el('chipBack').hidden=active||!now
 paintTime()
}
// Attach the browser audio element to an analyser without making the spectrum a playback dependency.
function connectAudio(){
 try{
   if(!context){
     context=new AudioContext();analyser=context.createAnalyser();analyser.fftSize=256
     spectrum=new Uint8Array(analyser.frequencyBinCount)
     context.createMediaElementSource(audio).connect(analyser);analyser.connect(context.destination)
   }
   context.resume().catch(()=>{})
 }catch(e){/* Native playback still works without Web Audio. */}
}
// Draw the browser audio spectrum while the chiptune player is visible.
function meter(){
 cancelAnimationFrame(raf)
 if(!active)return
 const ctx=el('chScope').getContext('2d')
 ctx.clearRect(0,0,156,48)
 if(analyser)analyser.getByteFrequencyData(spectrum)
 for(let i=0;i<26;i++){
   let bars=playing&&!remote()&&spectrum?Math.ceil(spectrum[Math.round(i**1.45)]/23):1
   for(let j=0;j<bars;j++){ctx.fillStyle=j>8?'#efdcff':j>4?'#d1a8ff':'#a56af0';ctx.fillRect(i*6,44-j*4,4,3)}
 }
 if(playing&&!remote())raf=requestAnimationFrame(meter)
}
// Bind search, playlist, transport and destination controls to the Chiptunes state.
function init(){
 el('chSearch').dataset.ready='1'
 const back=act(document.querySelector('main header'),'♫ Chiptunes',()=>{tab='Batocera';switchFolder('BatoceraMusic')})
 back.id='chipBack';back.hidden=true
 options(el('chSort'),[['title','Name A–Z'],['reverse','Name Z–A'],['band','Group A–Z'],['band-desc','Group Z–A'],['author','Composer A–Z'],['author-desc','Composer Z–A'],['fmt','Format'],['seconds','Duration'],['plays','Most played'],['recent','Recently played'],['original','Original order']],'title')
 el('chSearch').oninput=el('chFormat').onchange=el('chSort').onchange=draw
 el('chRescan').onclick=async()=>{await api('chips/scan',{});progress({busy:true})}
 el('mixTarget').onchange=()=>{el('mixName').hidden=!!el('mixTarget').value;el('mixName').required=!el('mixName').hidden}
 el('mixCancel').onclick=()=>el('mixDialog').close()
 el('mixForm').onsubmit=async e=>{
    e.preventDefault()
    const m=mixes.find(x=>x.id===Number(el('mixTarget').value))
    try{
      const id=await updateMix(m?{...m,tracks:[...new Set([...m.tracks,...saving])]}:{title:el('mixName').value,tracks:saving})
      el('mixDialog').close();selected.clear();view('Playlists','',id)
    }catch(err){el('mixMessage').textContent=err.message}
 }
 audio.volume=.8
 audio.onplaying=()=>{if(remote()||!now)return;busy=false;playing=true;mark();updateDock();meter()}
 audio.onloadedmetadata=()=>{if(now&&!remote())now.seconds=Math.round(audio.duration);paintTime()}
 audio.ontimeupdate=()=>{if(!remote())paintTime()}
 audio.onpause=()=>{if(!remote()){playing=false;updateDock()}}
 audio.onended=()=>{if(!remote()&&now&&audio.ended)advance(1,true)}
 audio.onerror=()=>{if(!remote()&&now&&audio.error)failure('Could not decode '+now.title)}
 el('chPrev').onclick=()=>advance(-1);el('chNext').onclick=()=>advance()
 el('chStop').onclick=stop
 el('chQueue').onclick=()=>{view('Queue');window.scrollTo(0,0)}
 el('chPlay').onclick=()=>{
   if(!now){if(order.length)playAt(cursor<0?0:cursor);else start(visibleRows.map(o=>o.t).filter(usable).map(t=>t.id),0);return}
   if(remote()){if(remoteFile&&remoteFile===kodi.chip)control('PlayPause');else playAt(cursor)}
   else if(audio.error)playAt(cursor)
   else{connectAudio();audio.play()}
 }
 el('chPause').onclick=()=>{
   if(remote()){if(remoteFile&&remoteFile===kodi.chip)control('PlayPause')}
   else audio.pause()
 }
 el('chShuffle').onclick=()=>{
   shuffled=!shuffled
   if(shuffled)order.splice(cursor+1,order.length,...shuffle(order.slice(cursor+1)))
   updateDock();draw()
 }
 el('chRepeat').onclick=()=>{repeat=(repeat+1)%3;updateDock()}
 el('chPlace').onchange=()=>{
   const resume=now&&playing
   stop();el('chVolume').value=remote()?kodi.volume??80:audio.volume*100
   if(resume)playAt(cursor)
 }
 el('chVolume').oninput=e=>{if(!remote())audio.volume=e.target.value/100}
 el('chVolume').onchange=e=>{if(remote())control('volume',{value:e.target.value})}
 el('chipDock').onpointerdown=()=>seekHeld=true
 for(const ev of ['pointerup','pointercancel'])window.addEventListener(ev,()=>seekHeld=false)
 el('chSeek').onchange=e=>{
   if(remote()&&remoteFile&&kodi.chip===remoteFile)control('seek',{value:e.target.value})
   else if(!remote()&&audio.duration)audio.currentTime=audio.duration*e.target.value/100
 }
 updateDock()
}
return {open,visible,status,stopKodi,playbackCycle:()=>cycle}
})()
