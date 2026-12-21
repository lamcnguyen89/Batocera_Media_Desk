"""Batocera music catalogue, playlist storage and rendering."""
from contextlib import contextmanager
from pathlib import Path
import os,threading,tempfile,subprocess,json,sqlite3,time,wave,shutil,hashlib,stat,logging
from . import CONFIG_DIR,DB_DIR

BASE=Path(__file__).resolve().parent
DB=DB_DIR/'chiptunes.db'
CACHE=CONFIG_DIR/'chip-cache'
KODI_STAGE=Path('/userdata/kodi/music/.media-desk')
staging=threading.Lock()
MODULES=set('xm mod it s3m mtm mptm mo3 669 okt med umx'.split())
AD=set('amd hsc rad d00'.split())
NORMAL=set('ogg wav mp3 flac opus'.split())
ZX=set('v2m sid ym nsf nsfe sap spc fc14 fc13 ay gbs vgm vgz gym pt3'.split())
FORMATS=MODULES|AD|NORMAL|ZX|{'mid','midi','sc68','ahx','bp'}
UNSUPPORTED=set()
scanning=threading.Lock()
rendering=threading.Lock()
log=logging.getLogger('chips')
state={'busy':False,'error':False,'updated':0}

@contextmanager
def db():
    """Open a transaction for the chiptune catalog, mix and play-history tables."""
    con=sqlite3.connect(DB,timeout=10)
    con.row_factory=sqlite3.Row
    try:
        with con:yield con
    finally:con.close()

def init():
    """Create the render cache and initialize the SQLite schema used by the chiptune routes."""
    CACHE.mkdir(mode=0o700,parents=True,exist_ok=True)
    DB.parent.mkdir(mode=0o700,exist_ok=True)
    with db() as c:
        c.executescript('''
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS tunes(
            id INTEGER PRIMARY KEY, path TEXT UNIQUE, stamp TEXT, band TEXT, fmt TEXT,
            title TEXT, author TEXT, seconds INTEGER DEFAULT 0, active INTEGER DEFAULT 1,
            fav INTEGER DEFAULT 0, plays INTEGER DEFAULT 0, recent INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS unavailable(
            id INTEGER PRIMARY KEY, stamp TEXT, reason TEXT);
        CREATE TABLE IF NOT EXISTS mixes(
            id INTEGER PRIMARY KEY, title TEXT UNIQUE COLLATE NOCASE, tracks TEXT);
        CREATE TABLE IF NOT EXISTS indexed_roots(root TEXT PRIMARY KEY);
        ''')

def run(args,work,timeout=45,data=None):
    """Run a native decoder with resource limits and its expected working directories.

    When the service runs as root, the child decoder runs under a restricted user.
    """
    env={'HOME':str(work),'PATH':'/usr/bin:/bin','OMP_NUM_THREADS':'1','LANG':'C','PYTHONUTF8':'1'}
    if 'adplay' in args[0]:env['LD_LIBRARY_PATH']='ad/usr/lib/aarch64-linux-gnu'
    priv=dict(user=65534,group=65534,extra_groups=[]) if os.geteuid()==0 else {}
    return subprocess.run(['prlimit','--fsize=160000000','--as=1073741824','--cpu=38','--',*args],
        input=data or b'',stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
        cwd=BASE/'decoders',timeout=timeout,env=env,**priv)

@contextmanager
def workspace():
    """Create and clean up a temporary decoder workspace with access for the child process."""
    with tempfile.TemporaryDirectory(prefix='desk-audio-') as folder:
        if os.geteuid()==0:os.chown(folder,65534,65534)
        yield Path(folder)

def metadata(paths):
    """Collect title, author and duration using the available format-specific metadata readers."""
    result={}
    with workspace() as tmp:
        mods=[str(p) for p in paths if p.suffix[1:].lower() in MODULES]
        if mods:
            out=run(['python3','-I','-c',(BASE/'decoders/modules.py').read_text()],tmp,data=json.dumps(mods).encode())
            for p,line in zip(mods,out.stdout.splitlines()):
                fields=json.loads(line)
                if fields:result[p]=fields
        others=[str(p) for p in paths if p.suffix[1:].lower() in ZX|NORMAL]
        if others:
            f=tmp/'info.csv'
            run(['./zxtune123','--index',f'filename={f},csv=[Path]|[Title]|[Author]',*others],tmp)
            if f.is_file() and f.stat().st_size<2000000:
                for line in f.read_text(errors='replace').splitlines()[1:]:
                    fields=line.split('|')
                    if len(fields)==3:result.setdefault(fields[0],[fields[1][:240],fields[2][:240],0])
    for p in paths:
        if p.suffix.lower() not in {'.bp','.ahx','.sc68'}:continue
        try:
            with p.open('rb') as f:raw=f.read(65536)
            def string(offset):
                return raw[offset:offset+128].split(bytes(1))[0].decode('latin1').strip()
            if p.suffix.lower()=='.bp':result[str(p)]=[string(0),'',0]
            elif p.suffix.lower()=='.ahx':result[str(p)]=[string(int.from_bytes(raw[4:6],'big')),'',0]
            elif b'SCFN' in raw[:120]:
                author=string(raw.index(b'SCAN')+8) if b'SCAN' in raw[:512] else ''
                result[str(p)]=[string(raw.index(b'SCFN')+8),author,0]
        except OSError:pass
    return result

def stamp(st):
    """Build the file fingerprint used to detect changes to indexed tracks and rendered audio."""
    return f'{st.st_size}-{st.st_mtime_ns}'

def scan(root):
    """Reconcile the chiptune index with the filesystem using relative paths as stable identifiers.

    Extract metadata for changed files and mark missing paths inactive so user history survives a rescan.
    """
    if not scanning.acquire(False):return
    state.update(busy=True,error=False)
    try:
        if not root.is_dir() or root.resolve()!=root:raise ValueError('Missing music directory')
        with db() as c:
            known={r['path']:r['stamp'] for r in c.execute('SELECT path,stamp FROM tunes')}
        files={}
        def failed(err):raise err
        for parent,dirs,names in os.walk(root,onerror=failed):
            dirs[:]=[d for d in dirs if not d.startswith('.')]
            for f in names:
                p=Path(parent)/f
                if f.startswith('.') or p.suffix[1:].lower() not in FORMATS:continue
                try:st=p.lstat()
                except FileNotFoundError:continue
                if stat.S_ISREG(st.st_mode):files[str(p.relative_to(root))]=stamp(st)
        changed=[rel for rel,v in files.items() if known.get(rel)!=v]
        for i in range(0,len(changed),96):
            group=changed[i:i+96]
            try:tags=metadata([root/r for r in group])
            except (OSError,ValueError,subprocess.TimeoutExpired):
                log.exception('Metadata extraction failed')
                tags={}
            with db() as c:
                for rel in group:
                    p=root/rel
                    title,author,duration=tags.get(str(p),('','',0))
                    band=Path(rel).parts[0] if '/' in rel else 'Unsorted'
                    c.execute('''INSERT INTO tunes(path,stamp,band,fmt,title,author,seconds)
                      VALUES(?,?,?,?,?,?,?) ON CONFLICT(path) DO UPDATE SET stamp=excluded.stamp,
                      title=excluded.title,author=excluded.author,seconds=excluded.seconds,active=1''',
                      (rel,files[rel],band,p.suffix[1:].lower(),title.strip() or p.stem,author.strip(),duration))
        with db() as c:
            c.execute('CREATE TEMP TABLE present(path TEXT PRIMARY KEY)')
            c.executemany('INSERT INTO present VALUES(?)',((x,) for x in files))
            c.execute('UPDATE tunes SET active=(path IN present) WHERE active!=(path IN present)')
            c.execute('INSERT OR IGNORE INTO indexed_roots VALUES (?)',(str(root),))
        state['updated']=int(time.time())
    except Exception:
        state['error']=True
        log.exception('Library scan failed')
    finally:
        state['busy']=False
        scanning.release()

def generate(source,fmt,tmp):
    """Choose a decoder by format and normalize its output to a validated PCM WAV file."""
    src=tmp/('track.'+fmt)
    shutil.copyfile(source,src)
    src.chmod(0o644)
    out=tmp/'audio.wav'
    if fmt in NORMAL:
        demux='ogg' if fmt=='opus' else fmt
        args=['ffmpeg','-nostdin','-v','error','-protocol_whitelist','file','-f',demux,'-i',src,
              '-vn','-t','900','-ac','2','-ar','44100','-c:a','pcm_s16le',out]
    elif fmt in ('mid','midi'):
        args=['fluidsynth','-ni','-F',tmp/'samples.raw','-T','raw','-r','44100','/usr/share/scummvm/Roland_SC-55.sf2',src]
    elif fmt=='sc68':
        args=['python3','-I','-c',(BASE/'decoders/sc.py').read_text(),src,out]
    elif fmt=='bp':
        args=['./soundmon',src,tmp/'samples.raw']
    elif fmt=='ahx':
        args=['./hvl2wav','-o'+str(out),src]
    elif fmt in ('spc','nsf'):
        args=['python3','-I','-c',(BASE/'decoders/gme.py').read_text(),src,out]
    elif fmt in AD:
        args=['ad/usr/bin/adplay','-O','disk','-d',out,'-o',src]
    elif fmt in MODULES:
        args=['python3','-I','-c',(BASE/'decoders/modules.py').read_text(),src,out]
    elif fmt in ZX:
        args=['./zxtune123','--silent','--wav=filename='+str(tmp/'audio'),str(src)+('?#1' if fmt=='nsf' else '')]
    else:raise ValueError('Missing decoder')
    r=run(args,tmp)
    if fmt in ('mid','midi','bp') and not r.returncode:
        with (tmp/'samples.raw').open('rb') as pcm,wave.open(str(out),'wb') as w:
            w.setparams((2,2,44100,0,'NONE',''))
            while block:=pcm.read(65536):w.writeframesraw(block)
    if fmt in MODULES and not out.exists():
        r=run(['./zxtune123','--silent','--wav=filename='+str(tmp/'audio'),src],tmp)
    if r.returncode or out.is_symlink() or not out.is_file() or out.stat().st_size<1000:raise ValueError('Decode failed')
    with wave.open(str(out)) as wavefile:
        seconds=wavefile.getnframes()/wavefile.getframerate()
        if seconds<=0 or seconds>910:raise ValueError('Invalid recording')
    return out,round(seconds)

def rendered(row,path):
    """Verify that the source still matches the index, then open or create its cached WAV.

    Serialize renders and publish complete output atomically so playback cannot read a partial file.
    """
    src=path('BatoceraMusic',row['path'])
    if not src.is_file() or stamp(src.stat())!=row['stamp']:raise ValueError('Rescan required')
    if src.stat().st_size>64*1024**2:raise ValueError('Input too large')
    key=hashlib.sha256((row['path']+row['stamp']).encode()).hexdigest()[:16]
    dest=CACHE/f"{row['id']}-{key}.wav"
    if not rendering.acquire(timeout=50):raise ValueError('Busy')
    try:
        if dest.is_file():
            dest.touch()
            return dest
        total=0
        for item in sorted(CACHE.glob('*.wav'),key=lambda f:f.stat().st_mtime,reverse=True):
            total+=item.stat().st_size
            if total>850*1024**2:item.unlink(missing_ok=True)
        if shutil.disk_usage(CACHE).free<350*1024**2:raise ValueError('Low space')
        with workspace() as tmp:
            wav,duration=generate(src,row['fmt'],tmp)
            if row['fmt']=='sc68':
                with wave.open(str(wav)) as recording:
                    if not any(any(block) for block in iter(lambda:recording.readframes(44100),b'')):
                        with db() as c:
                            c.execute('REPLACE INTO unavailable VALUES(?,?,?)',(row['id'],row['stamp'],'Silent render'))
                        raise ValueError('Silent render')
            part=dest.with_suffix('.part')
            try:
                shutil.copyfile(wav,part)
                part.replace(dest)
            finally:part.unlink(missing_ok=True)
            with db() as c:c.execute('UPDATE tunes SET seconds=? WHERE id=?',(duration,row['id']))
        return dest
    finally:rendering.release()

def kodi_file(wav):
    """Kodi only accepts local JSON-RPC playback inside an approved source."""
    if KODI_STAGE.resolve()!=KODI_STAGE:raise ValueError('Invalid staging folder')
    KODI_STAGE.mkdir(mode=0o700,exist_ok=True)
    marker=KODI_STAGE/'.nomedia'
    if not marker.exists():marker.open('x').close()
    dest=KODI_STAGE/wav.name
    if dest.is_symlink():raise ValueError('Invalid staging path')
    if not dest.exists():
        try:os.link(wav,dest)
        except OSError:
            with dest.open('xb') as out,wav.open('rb') as src:
                shutil.copyfileobj(src,out)
    dest.touch()
    # Keep the previous track during handoff, never remove unrelated files.
    import re
    previous=[f for f in KODI_STAGE.glob('*.wav') if f!=dest and not f.is_symlink()
              and re.fullmatch(r'[0-9]+-[a-f0-9]{16}\.wav',f.name)]
    for old in sorted(previous,key=lambda f:f.stat().st_mtime,reverse=True)[1:]:
        old.unlink(missing_ok=True)
    return dest

def register(app,path,rpc,startup=False):
    """Mount the chiptune routes and start the periodic and on-demand index worker."""
    from flask import request,send_file,abort,jsonify
    init()
    pending=threading.Event()
    source=path('BatoceraMusic')
    if startup:
        with db() as c:
            if not c.execute('SELECT 1 FROM indexed_roots WHERE root=?',(str(source),)).fetchone():
                pending.set()
    def indexer():
        """Wait for an explicit scan request or the periodic refresh interval."""
        while True:
            pending.wait(1800)
            pending.clear()
            scan(source)
    def trigger():
        """Wake the worker so scanning can continue outside the HTTP request."""
        pending.set()
    threading.Thread(target=indexer,daemon=True,name='chip-index').start()
    def row_for(i):
        """Find an active track by its stable database ID for playback or state changes."""
        with db() as c:row=c.execute('SELECT * FROM tunes WHERE id=? AND active=1',(i,)).fetchone()
        if not row:abort(404)
        return row
    @app.get('/chips')
    def chip_catalog():
        """Return the active tracks, saved mixes, decoder availability and scan status."""
        with db() as c:
            tracks=[dict(r) for r in c.execute('''SELECT id,path,band,fmt,title,author,seconds,fav,plays,recent,reason
                FROM tunes LEFT JOIN unavailable USING(id,stamp) WHERE active=1 ORDER BY path COLLATE NOCASE''')]
            mixes=[dict(id=r[0],title=r[1],tracks=json.loads(r[2])) for r in c.execute('SELECT * FROM mixes ORDER BY title COLLATE NOCASE')]
        return dict(tracks=tracks,mixes=mixes,unsupported=sorted(UNSUPPORTED),state=state.copy())
    @app.get('/chips/scan')
    def progress():return dict(state,busy=state['busy'] or pending.is_set())
    @app.post('/chips/scan')
    def rescan():
        """Schedule a filesystem scan and return immediately to the browser."""
        trigger()
        return dict(started=True)
    @app.post('/chips/mix')
    def mix():
        """Create, update or remove a playlist of ordered chiptune IDs."""
        if not request.content_length or request.content_length>200000:abort(413)
        data=request.json
        if not isinstance(data,dict):abort(400)
        i=data.get('id')
        if i is not None and type(i)!=int:abort(400)
        try:
            with db() as c:
                if data.get('remove') is True and i:
                    c.execute('DELETE FROM mixes WHERE id=?',(i,))
                    return {}
                title=data.get('title')
                ids=data.get('tracks')
                if not isinstance(title,str) or not 1<=len(title.strip())<=90:abort(400)
                if not isinstance(ids,list) or len(ids)>15000 or any(type(k)!=int for k in ids):abort(400)
                if not set(ids).issubset({r[0] for r in c.execute('SELECT id FROM tunes')}):abort(400)
                args=(title.strip(),json.dumps(ids))
                if i is None:
                    i=c.execute('INSERT INTO mixes(title,tracks) VALUES(?,?)',args).lastrowid
                elif not c.execute('UPDATE mixes SET title=?,tracks=? WHERE id=?',(*args,i)).rowcount:abort(404)
            return dict(id=i)
        except sqlite3.IntegrityError:abort(409)
    @app.post('/chips/<int:i>/mark')
    def mark(i):
        """Store a favorite change or record a play for an active tune."""
        row_for(i)
        data=request.json
        with db() as c:
            if data.get('played') is True:
                c.execute('UPDATE tunes SET plays=plays+1,recent=? WHERE id=?',(int(time.time()),i))
            elif type(data.get('fav'))==bool:
                c.execute('UPDATE tunes SET fav=? WHERE id=?',(data['fav'],i))
            else:abort(400)
        return {}
    def audiofile(i):
        """Resolve the cached WAV and translate expected rendering failures into HTTP 422."""
        try:return rendered(row_for(i),path)
        except (ValueError,OSError,wave.Error,EOFError,subprocess.TimeoutExpired):
            log.warning('Cannot render track %d',i,exc_info=True)
            abort(422)
    @app.get('/chips/<int:i>/audio')
    def stream(i):
        """Serve the WAV to the browser with conditional and range request support."""
        return send_file(audiofile(i),mimetype='audio/wav',conditional=True)
    @app.post('/chips/<int:i>/prepare')
    def prepare(i):
        """Warm the render cache and return the track duration."""
        wav=audiofile(i)
        return dict(seconds=row_for(i)['seconds'],file=wav.name)
    @app.post('/chips/<int:i>/kodi')
    def play(i):
        """Stage the rendered WAV in Kodi's music source and open it through JSON-RPC."""
        wav=audiofile(i)
        seconds=row_for(i)['seconds']
        try:
            with staging:
                rpc('Player.Open',item={'file':str(kodi_file(wav))})
        except Exception:abort(503)
        return dict(file=wav.name,seconds=seconds)
    return trigger
