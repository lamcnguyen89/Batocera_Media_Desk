"""Render the first tune with SC68 (16-bit stereo)."""
import ctypes as c,sys,wave
lib=c.CDLL('./libmusic68.so')
lib.sc68_create.restype=c.c_void_p
if lib.sc68_init(None):sys.exit(1)
# Look up SC68 replay data in the decoder directory used by the parent process.
lib.sc68_cntl(None,32,b'share-path',b'.')
m=c.c_void_p(lib.sc68_create(None))
if not m or lib.sc68_load_uri(m,sys.argv[1].encode()):sys.exit(2)
rate=lib.sc68_cntl(m,9)
if not 8000<=rate<=96000:sys.exit(3)
if lib.sc68_play(m,1,1)<0:sys.exit(4)
buf=c.create_string_buffer(16384)
with wave.open(sys.argv[2],'wb') as w:
    w.setparams((2,2,rate,0,'NONE',''))
    for i in range(900*rate//4096):
        n=c.c_int(4096)
        status=lib.sc68_process(m,buf,c.byref(n))
        if status<0:sys.exit(5)
        if n.value>0:w.writeframesraw(buf.raw[:n.value*4])
        if status & 12:break  # The track or its playback sequence has ended.
lib.sc68_destroy(m)
lib.sc68_shutdown()
