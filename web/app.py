"""HTTP application for the Media Desk browser, file manager and Kodi player."""
import errno,json,os,sys,secrets,shutil,stat,tempfile,threading,time,ipaddress
import subprocess
from contextlib import nullcontext,suppress
from dataclasses import dataclass
from pathlib import Path
PROJECT_ROOT = Path(__file__).resolve().parents[1]
# Batocera's service can launch this file directly. Load the bundled Python dependencies.
os.chdir(PROJECT_ROOT)
sys.path[:0] = [str(PROJECT_ROOT / 'vendor'), str(PROJECT_ROOT)]
from flask import Flask,request,session,abort,send_file,jsonify,render_template
from werkzeug.security import generate_password_hash,check_password_hash
from media_engine import CONFIG_DIR,catalog,settings
from media_engine.kodi import playlist_batches,rpc,profile
app=Flask(__name__,template_folder='.')
app.config.update(SECRET_KEY=secrets.token_bytes(32),SESSION_COOKIE_SECURE=False,SESSION_COOKIE_SAMESITE='Strict',PERMANENT_SESSION_LIFETIME=86400)
roots=dict(
    Music=settings.path('MEDIA_DESK_MUSIC_DIR','/userdata/kodi/music/Music'),
    Audiobooks=settings.path('MEDIA_DESK_AUDIOBOOKS_DIR','/userdata/kodi/music/AudioBooks'),
    Movies=settings.path('MEDIA_DESK_MOVIES_DIR','/userdata/kodi/movies'),
    ROMs=settings.path('MEDIA_DESK_ROMS_DIR','/userdata/roms'),
    BatoceraMusic=settings.path('MEDIA_DESK_BATOCERA_MUSIC_DIR','/userdata/music'),
    BIOS=settings.path('MEDIA_DESK_BIOS_DIR','/userdata/bios'),
)
public_url=settings.public_url()
project_title=settings.get('Project_Title','Media Desk').strip() or 'Media Desk'
allowed_networks=tuple(ipaddress.ip_network(network.strip()) for network in
                       settings.get('MEDIA_DESK_ALLOWED_NETWORKS','192.168.1.0/24,127.0.0.1/32').split(','))
# Keep file mutations and Kodi queue changes independent of one another.
lock=threading.RLock()
upload_lock=threading.Lock()
playback_lock=threading.Lock()
kodi_launch_lock=threading.Lock()
kodi_launcher=None
audio_queue=None
shuffle_file=CONFIG_DIR/'audio-shuffle.json'
try:
    audio_shuffle=json.loads(shuffle_file.read_text(encoding='utf-8')) is True
except (FileNotFoundError,ValueError):
    audio_shuffle=False
configured_password=settings.get('MEDIA_DESK_PASSWORD','')
env_password_hash=generate_password_hash(configured_password) if configured_password else None
del configured_password
attempts={}
@app.before_request
def guard():
    """Check the configured network before session or route handling.

    Only the sign-in page and its assets need to be available without a session.
    """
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
    """Set the common browser response policy. Give downloads a separate sandbox policy."""
    r.headers.update({'X-Content-Type-Options':'nosniff','X-Frame-Options':'DENY','Cache-Control':'no-store','Content-Security-Policy':"default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'"})
    if request.path=='/download': r.headers['Content-Security-Policy']="sandbox; default-src 'none'"
    return r
@app.get('/')
def index():
    """Render the browser app with the configured title and optional canonical URL."""
    response=app.make_response(render_template('index.html',project_title=project_title))
    if public_url:
        response.headers['Link']=f'<{public_url}>; rel="canonical"'
    return response
def verify_request_password():
    """Verify the app password with a shared per-address retry limit."""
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
        if not check_password_hash(env_password_hash,data['password']):return False
        attempts[ip]=[]
        return True

@app.post('/login')
def login():
    """Issue a browser session after verifying the configured password."""
    if not verify_request_password():abort(401)
    session.clear()
    session.permanent=True
    session['ok']=True
    return {}

@app.post('/logout')
def logout():
    """Clear the browser session when password sign-in is enabled."""
    if env_password_hash is None:abort(404)
    session.clear()
    return {}

def wait_for_kodi_launcher(launcher):
    """Reap Batocera's launcher after it hands the display back to EmulationStation."""
    code=launcher.wait()
    if code:
        app.logger.warning('Batocera Kodi launcher exited with code %s',code)

def launch_kodi():
    """Ask Batocera to switch from EmulationStation to Kodi on the local display."""
    global kodi_launcher
    command='/usr/bin/batocera-es-swissknife'
    with kodi_launch_lock:
        try:
            if subprocess.run(['/bin/pidof','-s','kodi.bin'],stdout=subprocess.DEVNULL,timeout=2).returncode==0:
                return jsonify(message='Kodi is already running.')
            if kodi_launcher is not None and kodi_launcher.poll() is None:
                return jsonify(message='Kodi is starting on Batocera.'),202
            if subprocess.run([command,'--emupid'],stdout=subprocess.DEVNULL,timeout=2).returncode==0:
                return jsonify(error='Exit the running game before launching Kodi.'),409
            es_pid=subprocess.check_output(['/bin/pidof','-s','emulationstation'],timeout=2).strip().decode('ascii')
            es_env=dict(entry.split(b'=',1) for entry in Path(f'/proc/{es_pid}/environ').read_bytes().split(b'\0') if b'=' in entry)
            # The service can start with HOME=/ instead of Batocera's Kodi home.
            env=os.environb.copy()
            env[b'HOME']=es_env.get(b'HOME') or b'/userdata/system'
            # A background service does not inherit EmulationStation's display session.
            for key in (b'DISPLAY',b'WAYLAND_DISPLAY',b'XDG_RUNTIME_DIR',b'XAUTHORITY'):
                if key in es_env:
                    env[key]=es_env[key]
                else:
                    env.pop(key,None)
            kodi_launcher=subprocess.Popen([command,'--kodi'],cwd='/userdata',env=env,
                                           stdin=subprocess.DEVNULL,start_new_session=True)
            threading.Thread(target=wait_for_kodi_launcher,args=(kodi_launcher,),daemon=True).start()
        except (OSError,subprocess.SubprocessError):
            app.logger.warning('Could not start the Batocera Kodi launcher',exc_info=True)
            return jsonify(error='Could not launch Kodi. Check that EmulationStation is running on Batocera.'),503
    return jsonify(message='Kodi is starting on Batocera.'),202

@app.post('/power/<action>')
def power(action):
    """Dispatch one approved power action after fresh password verification."""
    method={
        'exit':'Application.Quit',
        'shutdown':'System.Shutdown',
        'restart':'System.Reboot',
    }.get(action)
    if method is None and action!='kodi':abort(404)
    if not verify_request_password():
        return jsonify(error='Incorrect password.'),403
    if action=='kodi':return launch_kodi()
    try:
        rpc(method)
    except Exception:
        app.logger.warning('Kodi did not confirm power action %s', action, exc_info=True)
        return jsonify(error='Kodi did not confirm the power action. Check that Kodi is running.'),503
    return {}

def name(s):
    """Validate one path component before using it for a file-manager operation."""
    if not s or s.startswith('.') or any(c in s for c in '/\\\r\n\0') or len(s.encode())>255:abort(400)
    return s
def path(key,rel=''):
    """Translate a named media root and relative path into a local filesystem path.

    Check each component so the same path rules apply to browsing, downloads and playback.
    """
    if key not in roots:abort(400)
    p=roots[key]
    if p.is_symlink() or p.resolve()!=p:abort(403)
    for piece in rel.split('/') if rel else []:
        p=p/name(piece)
        if p.is_symlink():abort(403)
    return p
@app.get('/download')
def download():
    """Send a checked file as an attachment through the browser download endpoint."""
    p=path(request.args['root'],request.args['path'])
    if not p.is_file():abort(404)
    return send_file(p,as_attachment=True,mimetype='application/octet-stream')

def save_upload(key,root,rel,filename,updates_catalog):
    """Stage the transfer in the destination directory and publish it under the mutation locks."""
    length=request.content_length
    with lock:
        p=path(key,rel)
        dest=p/filename
        if not p.is_dir() or dest.exists() or dest.is_symlink():abort(409)
        if length is None or length+100000000>shutil.disk_usage(root).free:abort(413)
        directory=os.open(p,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        # The directory descriptor keeps cleanup valid even if the folder is moved during the upload.
        tmp='.upload-'+secrets.token_hex(12)
        fd=os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o666,dir_fd=directory)
        try:
            with os.fdopen(fd,'wb') as f:
                shutil.copyfileobj(request.stream,f,1024*1024)
                if f.tell()!=length:abort(400)
            with lock, (catalog.lock if updates_catalog else nullcontext()):
                p=path(key,rel)
                try:
                    current=p.stat()
                except (FileNotFoundError,NotADirectoryError):
                    abort(409)
                if not os.path.samestat(current,os.fstat(directory)):abort(409)
                dest=p/filename
                if dest.exists() or dest.is_symlink():abort(409)
                if updates_catalog:catalog.invalidate(key)
                try:
                    os.link(tmp,filename,src_dir_fd=directory,dst_dir_fd=directory,follow_symlinks=False)
                except FileExistsError:
                    abort(409)
        finally:
            with suppress(FileNotFoundError):os.unlink(tmp,dir_fd=directory)
    finally:os.close(directory)

def copy_regular_file(source,destination):
    """Copy a regular file without following a symbolic link."""
    if not stat.S_ISREG(os.stat(source,follow_symlinks=False).st_mode):
        abort(400)
    shutil.copy2(source,destination,follow_symlinks=False)

def transfer_file(source,destination,cut):
    """Stage copies before publishing them and keep the source on a failed move."""
    if cut:
        try:
            source.rename(destination)
            return
        except OSError as error:
            if error.errno!=errno.EXDEV:raise

    with tempfile.TemporaryDirectory(dir=destination.parent,prefix='.paste-') as staging:
        draft=Path(staging)/source.name
        if source.is_dir():
            shutil.copytree(source,draft,symlinks=True,copy_function=copy_regular_file)
        else:
            copy_regular_file(source,draft)
        if destination.exists() or destination.is_symlink():abort(409)
        if not cut:
            draft.rename(destination)
            return

        # On a cross-volume move, hide the original atomically before publishing the copy.
        backup_dir=Path(tempfile.mkdtemp(dir=source.parent,prefix='.paste-'))
        backup=backup_dir/source.name
        try:
            source.rename(backup)
            try:
                draft.rename(destination)
            except OSError:
                backup.rename(source)
                raise
        finally:
            # Leave the backup available if restoring the original also failed.
            with suppress(OSError):backup_dir.rmdir()
        try:
            shutil.rmtree(backup_dir)
        except OSError:
            app.logger.warning('Could not clean up transferred source at %s',backup_dir,exc_info=True)

def paste_file(key,rel):
    """Resolve clipboard paths through the same roots and locks as other file changes."""
    source_key=request.args['sourceRoot']
    source_rel=request.args['sourcePath']
    if not source_rel:abort(400)
    cut=request.args.get('cut')=='1'
    changed={key,source_key} if cut else {key}
    libraries=changed & {'Music','Audiobooks','Movies'}
    with upload_lock, lock, (catalog.lock if libraries else nullcontext()):
        source=path(source_key,source_rel)
        target=path(key,rel)
        if not source.exists():
            return jsonify(error='The clipboard item is no longer available.'),404
        if not (source.is_dir() or source.is_file()):abort(400)
        if not target.is_dir():abort(409)
        if target.is_relative_to(source):
            return jsonify(error='Choose a destination outside the copied or cut folder.'),400
        destination=target/source.name
        if destination.exists() or destination.is_symlink():
            return jsonify(error='An item with that name already exists in this folder.'),409
        for library in libraries:
            catalog.invalidate(library)
        try:
            transfer_file(source,destination,cut)
        except OSError as error:
            if error.errno in (errno.ENOSPC,errno.EDQUOT):abort(413)
            app.logger.warning('File transfer failed',exc_info=True)
            return jsonify(error='Could not complete the file transfer.'),500
    if 'BatoceraMusic' in changed:refresh_chips()
    return {}

@app.post('/files')
def files():
    """Dispatch directory browsing, uploads, renames and reversible deletion.

    Hold the catalog lock during library mutations so a concurrent scan cannot cache a partial change.
    """
    key=request.args['root']
    root=path(key)
    op=request.args['op']
    rel=request.args.get('path','')
    if op=='paste':return paste_file(key,rel)
    updates_catalog=key in ('Music','Audiobooks','Movies') and op in ('upload','mkdir','rename','delete','restore')
    if op=='upload':
        # Serialize disk-space checks and uploads without blocking other app operations.
        with upload_lock:
            save_upload(key,root,rel,name(request.args['name']),updates_catalog)
        if key=='BatoceraMusic':refresh_chips()
        return {}
    with lock, (catalog.lock if updates_catalog else nullcontext()):
        p=path(key,rel)
        if op=='list':
            return jsonify(sorted([[x.name,x.is_dir(),x.stat().st_size] for x in p.iterdir() if not x.name.startswith('.') and not x.is_symlink() and (x.is_dir() or x.is_file())],key=lambda x:(not x[1],x[0].casefold())))
        if op=='trash':
            t=root/'.desk-trash'
            if t.is_symlink():abort(403)
            return jsonify([[x.name,(x/'origin').read_text()] for x in sorted(t.glob('*'),reverse=True) if not x.is_symlink() and (x/'data').exists() and not (x/'origin').is_symlink()])
        if op in ('mkdir','rename'):
            dest=(p.parent if op=='rename' else p)/name(request.args['name'])
            if dest.exists() or dest.is_symlink():abort(409)
        if updates_catalog:catalog.invalidate(key)
        if op=='mkdir':dest.mkdir()
        elif op=='rename' and p!=root:p.rename(dest)
        elif op=='delete' and p!=root:
            # Store the original relative path beside the data for later restoration.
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
    """Serve the filesystem-based catalog used by Movies and by older library callers."""
    key=request.args['root']
    if key not in ('Music','Audiobooks','Movies'):abort(400)
    root=path(key)
    return jsonify(catalog.read(key, 'library', root, profile, lambda: scan_library(key,root),
                                refresh=request.args.get('refresh')=='1'))

def scan_library(key,root):
    """Build catalog rows and retain any legacy M3U labels and ordering for audio callers."""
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
    """Combine Kodi application and player state for the browser transport controls.

    Expose library-relative paths or staged chiptune names so the UI can identify the current track.
    """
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
            media_path=Path(item.get('file',''))
            for section in ('Music','Audiobooks'):
                if media_path.is_relative_to(roots[section]):
                    state['audio_track']=dict(root=section,path=str(media_path.relative_to(roots[section])))
                    break
            if Path(item.get('file','')).parent==chip.KODI_STAGE:
                state['chip']=Path(item['file']).name
                with chip.db() as c:
                    t=c.execute('SELECT title FROM tunes WHERE id=?',(state['chip'].split('-')[0],)).fetchone()
                if t:state['title']=t[0]
    except Exception:
        state=dict(offline=True)
    state['login_required']=env_password_hash is not None
    state['audio_shuffle']=audio_shuffle
    return state

@dataclass
class AudioQueue:
    """Track the logical audio list, the loaded window's starting index and its next unloaded index."""
    items: list
    offset: int
    loaded: int
    started_shuffled: bool=False

def queue_is_current(queue):
    """Check whether Kodi still holds the expected playlist before a worker appends tracks.

    With shuffle enabled, the first entry can be any item in the loaded window.
    """
    current=rpc('Playlist.GetItems',playlistid=0,properties=['file'],limits=dict(start=0,end=1))
    first=current.get('items') or []
    if current['limits']['total']!=queue.loaded-queue.offset or not first:return False
    item=first[0]['file']
    if audio_shuffle:
        return any(entry['file']==item for entry in queue.items[queue.offset:queue.loaded])
    return item==queue.items[queue.offset]['file']

def fill_audio_queue(queue):
    """Append the rest of a Music or Audiobooks queue in bounded batches after playback starts.

    Check queue ownership before every write so a superseded worker cannot append to a newer list.
    """
    global audio_queue
    while True:
        with playback_lock:
            if audio_queue is not queue or queue.loaded>=len(queue.items):
                return
            try:
                if not queue_is_current(queue):
                    audio_queue=None
                    return
                batch=next(playlist_batches(queue.items[queue.loaded:queue.loaded+64]))
                rpc('Playlist.Add',playlistid=0,item=batch)
                queue.loaded+=len(batch)
                if queue.started_shuffled:
                    # Shuffle the first batch around the track that is already playing.
                    queue.started_shuffled=False
                    if audio_shuffle and any(player['type']=='audio' for player in rpc('Player.GetActivePlayers')):
                        rpc('Player.SetShuffle',playerid=0,shuffle=False)
                        rpc('Player.SetShuffle',playerid=0,shuffle=True)
            except (OSError,ValueError):
                audio_queue=None
                app.logger.exception('Could not add the next batch to the Kodi audio queue')
                return
        time.sleep(0.05)

def start_queue_worker(queue):
    """Start a background worker for this queue. The queue object identifies its generation."""
    threading.Thread(target=fill_audio_queue,args=(queue,),daemon=True,name='kodi-audio-queue').start()

def start_audio_queue(items,position):
    """Start near the selected track. The caller holds playback_lock."""
    global audio_queue
    audio_queue=None
    if audio_shuffle:
        # Start the clicked track first and keep the entire list available to shuffle.
        items=items[position:]+items[:position]
        position=offset=0
        loaded=1
    else:
        # A small window lets the selected track start while the rest is added in the background.
        offset=max(0,position-8)
        loaded=min(len(items),position+9)
    rpc('Playlist.Clear',playlistid=0)
    for batch in playlist_batches(items[offset:loaded]):
        rpc('Playlist.Add',playlistid=0,item=batch)
    rpc('Player.Open',item=dict(playlistid=0,position=position-offset),
        options=dict(shuffled=audio_shuffle,repeat='all' if audio_shuffle else 'off'))
    audio_queue=queue=AudioQueue(items,offset,loaded,started_shuffled=audio_shuffle)
    if loaded<len(items):
        start_queue_worker(queue)

def play_audio_list(data):
    """Validate an ordered browser list and translate its selected index into Kodi's playable list.

    Files missing from an older catalog snapshot are skipped unless the user selected that file.
    """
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
        start_audio_queue(items,start)

def set_audio_shuffle(enabled):
    """Apply shuffle and repeat to the current regular Kodi audio player and persist the preference.

    Restore any omitted prefix to the background queue so it can participate in shuffle.
    """
    global audio_shuffle
    if type(enabled) is not bool:abort(400)
    with playback_lock:
        player=next((p for p in rpc('Player.GetActivePlayers') if p['type']=='audio'),None)
        queue=audio_queue
        restore_prefix=False
        if player is not None:
            i=player['playerid']
            item=rpc('Player.GetItem',playerid=i,properties=['file'])['item']
            if Path(item.get('file','')).parent!=chip.KODI_STAGE:
                restore_prefix=enabled and queue and queue.offset and queue_is_current(queue)
                rpc('Player.SetShuffle',playerid=i,shuffle=enabled)
                rpc('Player.SetRepeat',playerid=i,repeat='all' if enabled else 'off')
            else:
                player=None
        audio_shuffle=enabled
        if restore_prefix:
            finished_loading=queue.loaded==len(queue.items)
            queue.items=queue.items[queue.offset:]+queue.items[:queue.offset]
            queue.loaded-=queue.offset
            queue.offset=0
            if finished_loading:start_queue_worker(queue)
        shuffle_file.parent.mkdir(mode=0o700,exist_ok=True)
        with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=shuffle_file.parent,
                                         prefix='.audio-shuffle-',delete=False) as f:
            tmp=Path(f.name)
            try:
                f.write(json.dumps(enabled)+'\n')
                f.flush()
                tmp.replace(shuffle_file)
            finally:
                tmp.unlink(missing_ok=True)
        return dict(playing=player is not None)

@app.post('/control')
def control():
    """Dispatch playback and volume actions. Music and Audiobooks share Kodi's audio playlist.

    The Previous action can rebuild the queue around an earlier track when it reaches the loaded boundary.
    """
    global audio_queue
    if not request.content_length or request.content_length>8000000:abort(413)
    d=request.json
    op=d['op']
    if op=='play-list':
        play_audio_list(d)
    elif op=='shuffle':
        return set_audio_shuffle(d.get('enabled'))
    elif op in ('play','queue'):
        key=d['root']
        if key not in ('Music','Audiobooks','Movies'):abort(400)
        p=path(key,d['path'])
        movie=key=='Movies'
        if not p.is_file() or p.suffix.lower() not in (video if movie else audio):abort(400)
        with playback_lock:
            if op=='play':
                audio_queue=None
                rpc('Player.Open',item=dict(file=str(p)))
            elif not movie and audio_queue and audio_queue.loaded<len(audio_queue.items):
                audio_queue.items.append(dict(file=str(p)))
            else:rpc('Playlist.Add',playlistid=int(movie),item=dict(file=str(p)))
    elif op=='volume':rpc('Application.SetVolume',volume=max(0,min(100,int(d['value']))))
    elif op=='mute':rpc('Application.SetMute',mute='toggle')
    else:
        i=int(d['id'])
        if op=='Stop':
            with playback_lock:
                if i==0:audio_queue=None
                rpc('Player.Stop',playerid=i)
        elif op=='previous' and i==0:
            with playback_lock:
                queue=audio_queue
                if queue and queue.offset and not audio_shuffle:
                    state=rpc('Player.GetProperties',playerid=i,properties=['playlistid','position'])
                    if (state['playlistid']==0 and state['position']==0 and queue_is_current(queue)):
                        start_audio_queue(queue.items,queue.offset-1)
                        return {}
                rpc('Player.GoTo',playerid=i,to=op)
        elif op=='PlayPause':rpc('Player.PlayPause',playerid=i)
        elif op in ('previous','next'):rpc('Player.GoTo',playerid=i,to=op)
        elif op=='seek':rpc('Player.Seek',playerid=i,value={'percentage':float(d['value'])})
        else:abort(400)
    return {}
from media_engine import songs
# Each feature adds routes to the same app and uses its common request guard.
songs.register(app,path,name,profile,audio)
from media_engine import chip
refresh_chips=chip.register(app,path,rpc,startup=__name__=='__main__')
if __name__=='__main__':
    from cheroot.wsgi import Server
    bind_host=settings.get('MEDIA_DESK_BIND_HOST','0.0.0.0')
    bind_port=int(settings.get('MEDIA_DESK_PORT','8743'))
    if not 1 <= bind_port <= 65535:raise ValueError('MEDIA_DESK_PORT must be between 1 and 65535')
    server=Server((bind_host,bind_port),app,numthreads=6)
    if public_url:print(f'{project_title} URL {public_url}',flush=True)
    server.start()
