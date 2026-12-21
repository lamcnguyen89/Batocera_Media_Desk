import os,sys,secrets,shutil,threading,time,ipaddress
from pathlib import Path
PROJECT_ROOT = Path(__file__).resolve().parents[1]
os.chdir(PROJECT_ROOT)
sys.path[:0] = [str(PROJECT_ROOT / 'vendor'), str(PROJECT_ROOT)]
from flask import Flask,request,session,abort,send_file,jsonify
from werkzeug.security import generate_password_hash,check_password_hash
from media_engine.kodi import rpc,profile
app=Flask(__name__)
app.config.update(SECRET_KEY=secrets.token_bytes(32),SESSION_COOKIE_SECURE=True,SESSION_COOKIE_SAMESITE='Strict',PERMANENT_SESSION_LIFETIME=86400)
roots=dict(Music=Path('/userdata/kodi/music/Music'),Audiobooks=Path('/userdata/kodi/music/AudioBooks'),Movies=Path('/userdata/kodi/movies'),ROMs=Path('/userdata/roms'),BatoceraMusic=Path('/userdata/music'),BIOS=Path('/userdata/bios'))
lock=threading.RLock()
password=Path('password.hash')
attempts={}
@app.before_request
def guard():
    if ipaddress.ip_address(request.remote_addr) not in ipaddress.ip_network('192.168.1.0/24') and request.remote_addr!='127.0.0.1': abort(403)
    if request.method=='POST' and request.headers.get('X-Desk')!='1': abort(403)
    if request.path not in ['/','/login','/static/chips.css','/static/chips.js'] and not session.get('ok'): abort(401)
@app.after_request
def headers(r):
    r.headers.update({'X-Content-Type-Options':'nosniff','X-Frame-Options':'DENY','Cache-Control':'no-store','Content-Security-Policy':"default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'"})
    if request.path=='/download': r.headers['Content-Security-Policy']="sandbox; default-src 'none'"
    return r
@app.get('/')
def index():return send_file('index.html')
@app.post('/login')
def login():
    with lock:
        ip=request.remote_addr
        now=time.monotonic()
        attempts[ip]=[t for t in attempts.get(ip,[]) if now-t<60]
        if len(attempts[ip])>=6:abort(429)
        attempts[ip].append(now)
        if request.content_length is None or request.content_length>2048:abort(400)
        if not check_password_hash(password.read_text(),request.json['password']):abort(401)
        if Path('setup').exists():
            new=request.json.get('new','')
            if not new:return jsonify(setup=True)
            Path('next.hash').write_text(generate_password_hash(new))
            Path('next.hash').replace(password)
            Path('setup').unlink()
        attempts[ip]=[]
        session.clear()
        session.permanent=True
        session['ok']=True
        return {}
@app.post('/logout')
def logout():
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
    with lock:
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
    result={}
    playlist=profile/'playlists/music'/(key+'_Playlist.m3u8')
    if key!='Movies' and playlist.is_file():
        label=''
        for line in playlist.read_text(encoding='utf-8-sig',errors='replace').splitlines():
            if line.startswith('#EXTINF:'):label=line.partition(',')[2]
            elif line and not line.startswith('#'):
                x=Path(line)
                if x.is_relative_to(root):result[str(x.relative_to(root))]=(label,len(result))
                label=''
    rows=[]
    for base,dirs,files in os.walk(root):
        dirs[:]=sorted(d for d in dirs if not d.startswith('.'))
        for f in sorted(files):
            x=Path(base)/f
            if f.startswith('.') or x.is_symlink() or x.suffix.lower() not in (video if key=='Movies' else audio):continue
            rel=str(x.relative_to(root))
            rows.append([rel,result.get(rel,("",0))[0] or x.stem,rel in result,result.get(rel,("",0))[1]])
    return jsonify(rows)
@app.get('/status')
def status():
    try:
        state=rpc('Application.GetProperties',properties=['volume','muted'])
        player=next((a for a in rpc('Player.GetActivePlayers') if a['type'] in ('audio','video')),None)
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
        return state
    except Exception:return dict(offline=True)
@app.post('/control')
def control():
    d=request.json
    op=d['op']
    if op in ('play','queue'):
        key=d['root']
        if key not in ('Music','Audiobooks','Movies'):abort(400)
        p=path(key,d['path'])
        movie=key=='Movies'
        if not p.is_file() or p.suffix.lower() not in (video if movie else audio):abort(400)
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
refresh_chips=chip.register(app,path,rpc)
if __name__=='__main__':
    refresh_chips()
    from cheroot.wsgi import Server
    from cheroot.ssl.builtin import BuiltinSSLAdapter
    server=Server(('0.0.0.0',8743),app,numthreads=6)
    server.ssl_adapter=BuiltinSSLAdapter('cert.pem','key.pem')
    server.start()
