import os,sys,secrets,shutil,threading,time,ipaddress
from contextlib import nullcontext
from pathlib import Path
PROJECT_ROOT = Path(__file__).resolve().parents[1]
os.chdir(PROJECT_ROOT)
sys.path[:0] = [str(PROJECT_ROOT / 'vendor'), str(PROJECT_ROOT)]
from flask import Flask,request,session,abort,send_file,jsonify
from werkzeug.security import generate_password_hash,check_password_hash
from media_engine import catalog,settings
from media_engine.kodi import rpc,profile
app=Flask(__name__)
app.config.update(SECRET_KEY=secrets.token_bytes(32),SESSION_COOKIE_SECURE=True,SESSION_COOKIE_SAMESITE='Strict',PERMANENT_SESSION_LIFETIME=86400)
roots=dict(
    Music=settings.path('MEDIA_DESK_MUSIC_DIR','/userdata/kodi/music/Music'),
    Audiobooks=settings.path('MEDIA_DESK_AUDIOBOOKS_DIR','/userdata/kodi/music/AudioBooks'),
    Movies=settings.path('MEDIA_DESK_MOVIES_DIR','/userdata/kodi/movies'),
    ROMs=settings.path('MEDIA_DESK_ROMS_DIR','/userdata/roms'),
    BatoceraMusic=settings.path('MEDIA_DESK_BATOCERA_MUSIC_DIR','/userdata/music'),
    BIOS=settings.path('MEDIA_DESK_BIOS_DIR','/userdata/bios'),
)
public_url=settings.public_url()
allowed_networks=tuple(ipaddress.ip_network(network.strip()) for network in
                       settings.get('MEDIA_DESK_ALLOWED_NETWORKS','192.168.1.0/24,127.0.0.1/32').split(','))
lock=threading.RLock()
playback_lock=threading.Lock()
configured_password=settings.get('MEDIA_DESK_PASSWORD','')
env_password_hash=generate_password_hash(configured_password) if configured_password else None
del configured_password
attempts={}
@app.before_request
def guard():
    try:
        address=ipaddress.ip_address(request.remote_addr)
    except ValueError:
        abort(403)
    if not any(address in network for network in allowed_networks):abort(403)
    if request.method=='POST' and request.headers.get('X-Desk')!='1': abort(403)
    if (env_password_hash is not None and not session.get('ok') and
            request.path not in ['/','/login','/static/chips.css','/static/chips.js',
                                 '/static/Batocera_Wallpaper.jpg','/static/favicon.ico']):
        abort(401)
@app.after_request
def headers(r):
    r.headers.update({'X-Content-Type-Options':'nosniff','X-Frame-Options':'DENY','Cache-Control':'no-store','Content-Security-Policy':"default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'"})
    if request.path=='/download': r.headers['Content-Security-Policy']="sandbox; default-src 'none'"
    return r
@app.get('/')
def index():
    response=send_file('index.html')
    if public_url:
        response.headers['Link']=f'<{public_url}>; rel="canonical"'
    return response
@app.post('/login')
def login():
    if env_password_hash is None:abort(404)
    with lock:
        ip=request.remote_addr
        now=time.monotonic()
        attempts[ip]=[t for t in attempts.get(ip,[]) if now-t<60]
        if len(attempts[ip])>=6:abort(429)
        attempts[ip].append(now)
        if request.content_length is None or request.content_length>2048:abort(400)
        data=request.get_json(silent=True)
        if not isinstance(data,dict) or not isinstance(data.get('password'),str):abort(400)
        if not check_password_hash(env_password_hash,data['password']):abort(401)
        attempts[ip]=[]
        session.clear()
        session.permanent=True
        session['ok']=True
        return {}
@app.post('/logout')
def logout():
    if env_password_hash is None:abort(404)
    session.clear()
    return {}
def name(s):
    if not s or s.startswith('.') or any(c in s for c in '/\\\r\n\0') or len(s.encode())>255:abort(400)
    return s
def path(key,rel=''):
    if key not in roots:abort(400)
    p=roots[key]
    if p.is_symlink() or p.resolve()!=p:abort(403)
    for piece in rel.split('/') if rel else []:
        p=p/name(piece)
        if p.is_symlink():abort(403)
    return p
@app.get('/download')
def download():
    p=path(request.args['root'],request.args['path'])
    if not p.is_file():abort(404)
    return send_file(p,as_attachment=True,mimetype='application/octet-stream')
@app.post('/files')
def files():
    key=request.args['root']
    root=path(key)
    op=request.args['op']
    updates_catalog=key in ('Music','Audiobooks','Movies') and op in ('upload','mkdir','rename','delete','restore')
    with lock, (catalog.lock if updates_catalog else nullcontext()):
        p=path(key,request.args.get('path',''))
        if op=='list':
            return jsonify(sorted([[x.name,x.is_dir(),x.stat().st_size] for x in p.iterdir() if not x.name.startswith('.') and not x.is_symlink() and (x.is_dir() or x.is_file())],key=lambda x:(not x[1],x[0].casefold())))
        if op=='trash':
            t=root/'.desk-trash'
            if t.is_symlink():abort(403)
            return jsonify([[x.name,(x/'origin').read_text()] for x in sorted(t.glob('*'),reverse=True) if not x.is_symlink() and (x/'data').exists() and not (x/'origin').is_symlink()])
        if op in ('upload','mkdir','rename'):
            dest=(p.parent if op=='rename' else p)/name(request.args['name'])
            if dest.exists() or dest.is_symlink():abort(409)
        if updates_catalog:catalog.invalidate(key)
        if op=='upload':
            if request.content_length is None or request.content_length+100000000>shutil.disk_usage(root).free:abort(413)
            tmp=p/('.upload-'+secrets.token_hex(12))
            with tmp.open('xb') as f:
                try:
                    shutil.copyfileobj(request.stream,f,1024*1024)
                    if f.tell()!=request.content_length:abort(400)
                    f.flush()
                    os.link(tmp,dest)
                finally:tmp.unlink(missing_ok=True)
        elif op=='mkdir':dest.mkdir()
        elif op=='rename' and p!=root:p.rename(dest)
        elif op=='delete' and p!=root:
            t=root/'.desk-trash'
            if t.is_symlink():abort(403)
            box=t/(str(time.time_ns())+secrets.token_hex(4))
            box.mkdir(parents=True)
            (box/'origin').write_text(str(p.relative_to(root)))
            p.rename(box/'data')
        elif op=='restore':
            box=root/'.desk-trash'/name(request.args['id'])
            if any(x.is_symlink() for x in [box.parent,box,box/'data',box/'origin']):abort(403)
            dest=path(key,(box/'origin').read_text())
            if dest.exists() or not dest.parent.is_dir():abort(409)
            (box/'data').rename(dest)
            (box/'origin').unlink()
            box.rmdir()
        else:abort(400)
    if key=='BatoceraMusic':refresh_chips()
    return {}
audio={'.mp3','.aa','.m4a','.m4b','.ogg','.wav','.flac','.aac','.opus'}
video={'.mp4','.mkv','.avi','.mov','.m4v','.webm','.ts','.mpg','.wmv'}
@app.get('/library')
def library():
    key=request.args['root']
    if key not in ('Music','Audiobooks','Movies'):abort(400)
    root=path(key)
    return jsonify(catalog.read(key, 'library', root, profile, lambda: scan_library(key,root),
                                refresh=request.args.get('refresh')=='1'))

def scan_library(key,root):
    result={}
    filename=key+'_Playlist.m3u8'
    playlist=root/filename
    if not playlist.is_file() or playlist.is_symlink():
        playlist=profile/'playlists/music'/filename
    if key!='Movies' and playlist.is_file():
        label=''
        for line in playlist.read_text(encoding='utf-8-sig',errors='replace').splitlines():
            if line.startswith('#EXTINF:'):label=line.partition(',')[2]
            elif line and not line.startswith('#'):
                x=Path(line)
                if x.is_relative_to(root):result[str(x.relative_to(root))]=(label,len(result))
                label=''
    rows=[]
    for base,dirs,files in catalog.walk(root):
        dirs[:]=sorted(d for d in dirs if not d.startswith('.'))
        for f in sorted(files):
            x=Path(base)/f
            if f.startswith('.') or x.is_symlink() or x.suffix.lower() not in (video if key=='Movies' else audio):continue
            rel=str(x.relative_to(root))
            rows.append([rel,result.get(rel,("",0))[0] or x.stem,rel in result,result.get(rel,("",0))[1]])
    return rows
@app.get('/status')
def status():
    try:
        state=rpc('Application.GetProperties',properties=['volume','muted'])
        players=rpc('Player.GetActivePlayers')
        player=next((a for a in players if a['type']=='audio'),None)
        if player is None:player=next((a for a in players if a['type']=='video'),None)
        if player:
            i=player['playerid']
            state.update(rpc('Player.GetProperties',playerid=i,properties=['speed','percentage','time','totaltime']))
            item=rpc('Player.GetItem',playerid=i,properties=['file'])['item']
            state.update(id=i,title=item['label'])
            if Path(item.get('file','')).parent==chip.KODI_STAGE:
                state['chip']=Path(item['file']).name
                with chip.db() as c:
                    t=c.execute('SELECT title FROM tunes WHERE id=?',(state['chip'].split('-')[0],)).fetchone()
                if t:state['title']=t[0]
    except Exception:
        state=dict(offline=True)
    state['login_required']=env_password_hash is not None
    return state

def play_audio_list(data):
    key=data.get('root')
    tracks=data.get('tracks')
    position=data.get('position')
    if (key not in ('Music','Audiobooks') or not isinstance(tracks,list)
            or type(position) is not int or not 0<=position<len(tracks)):
        abort(400)
    items=[]
    start=0
    for index,track in enumerate(tracks):
        if not isinstance(track,str) or not track:abort(400)
        p=path(key,track)
        if p.suffix.lower() not in audio:abort(400)
        if index==position:
            if not p.is_file():abort(404)
            start=len(items)
        elif not p.is_file():
            continue
        items.append(dict(file=str(p)))
    with playback_lock:
        rpc('Playlist.Clear',playlistid=0)
        rpc('Playlist.Add',playlistid=0,item=items)
        rpc('Player.Open',item=dict(playlistid=0,position=start),options=dict(shuffled=False,repeat='off'))

@app.post('/control')
def control():
    if not request.content_length or request.content_length>8000000:abort(413)
    d=request.json
    op=d['op']
    if op=='play-list':
        play_audio_list(d)
    elif op in ('play','queue'):
        key=d['root']
        if key not in ('Music','Audiobooks','Movies'):abort(400)
        p=path(key,d['path'])
        movie=key=='Movies'
        if not p.is_file() or p.suffix.lower() not in (video if movie else audio):abort(400)
        with playback_lock:
            if op=='play':rpc('Player.Open',item=dict(file=str(p)))
            else:rpc('Playlist.Add',playlistid=int(movie),item=dict(file=str(p)))
    elif op=='volume':rpc('Application.SetVolume',volume=max(0,min(100,int(d['value']))))
    elif op=='mute':rpc('Application.SetMute',mute='toggle')
    else:
        i=int(d['id'])
        if op in ('PlayPause','Stop'):rpc('Player.'+op,playerid=i)
        elif op in ('previous','next'):rpc('Player.GoTo',playerid=i,to=op)
        elif op=='seek':rpc('Player.Seek',playerid=i,value={'percentage':float(d['value'])})
        else:abort(400)
    return {}
from media_engine import songs
songs.register(app,path,name,profile,audio)
from media_engine import chip
refresh_chips=chip.register(app,path,rpc,startup=__name__=='__main__')
if __name__=='__main__':
    from cheroot.wsgi import Server
    from cheroot.ssl.builtin import BuiltinSSLAdapter
    bind_host=settings.get('MEDIA_DESK_BIND_HOST','0.0.0.0')
    bind_port=int(settings.get('MEDIA_DESK_PORT','8743'))
    if not 1 <= bind_port <= 65535:raise ValueError('MEDIA_DESK_PORT must be between 1 and 65535')
    server=Server((bind_host,bind_port),app,numthreads=6)
    server.ssl_adapter=BuiltinSSLAdapter(
        str(settings.path('MEDIA_DESK_TLS_CERT','cert.pem')),
        str(settings.path('MEDIA_DESK_TLS_KEY','key.pem')),
    )
    if public_url:print(f'Media Desk URL {public_url}',flush=True)
    server.start()
