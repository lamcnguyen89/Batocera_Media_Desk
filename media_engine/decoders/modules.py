"""Isolated OpenMPT metadata and audio worker. Reads filenames as JSON."""
import ctypes as c
import json,sys,wave,math
from pathlib import Path

ptr=c.c_void_p
lib=c.CDLL('libopenmpt.so.0')
def fn(name,result,*args):
    """Bind an OpenMPT C function with explicit argument and return types."""
    f=getattr(lib,'openmpt_'+name)
    f.restype=result
    f.argtypes=args
    return f
create=fn('module_create_from_memory',ptr,ptr,c.c_size_t,ptr,ptr,ptr)
destroy=fn('module_destroy',None,ptr)
duration=fn('module_get_duration_seconds',c.c_double,ptr)
get=fn('module_get_metadata',ptr,ptr,c.c_char_p)
release=fn('free_string',None,ptr)
read=fn('module_read_interleaved_stereo',c.c_size_t,ptr,c.c_int32,c.c_size_t,ptr)

def text(module,key):
    """Read a metadata string and release the allocation owned by OpenMPT."""
    p=get(module,key)
    if not p:return ''
    try:return c.string_at(p).decode('utf8','replace').strip()[:240]
    finally:release(p)

def process(file,out=None):
    """Load a bounded module file and return its metadata, optionally writing a stereo WAV."""
    with open(file,'rb') as f: raw=f.read(33554433)
    if len(raw)>33554432:return []
    m=create(raw,len(raw),None,None,None)
    if not m:return []
    try:
        if out:
            buf=c.create_string_buffer(4096*4)
            with wave.open(out,'wb') as w:
                w.setparams((2,2,44100,0,'NONE',''))
                for _ in range(44100*900//4096):
                    frames=read(m,44100,4096,buf)
                    if not frames:break
                    w.writeframesraw(buf.raw[:frames*4])
        seconds=duration(m)
        return [text(m,b'title'),text(m,b'artist'),round(seconds) if math.isfinite(seconds) else 0]
    finally:destroy(m)

if __name__=='__main__':
    if len(sys.argv)>1:process(*sys.argv[1:])
    else:
        for file in json.load(sys.stdin):
            try: print(json.dumps(process(file)),flush=True)
            except Exception:print('[]',flush=True)
