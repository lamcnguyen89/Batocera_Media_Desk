"""Render the first Game Music Emu track as stereo PCM in a decoder subprocess."""
import ctypes as c,sys,wave
lib=c.CDLL('libSDL2_mixer_ext.so')
emu=c.c_void_p()
if lib.gme_open_file(sys.argv[1].encode(),c.byref(emu),44100):sys.exit(1)
if lib.gme_start_track(emu,0):sys.exit(1)
# Give looping soundtracks a finite render and a fade near its end.
lib.gme_set_fade(emu,172000)
buf=c.create_string_buffer(44100*4)
with wave.open(sys.argv[2],'wb') as w:
    w.setparams((2,2,44100,0,'NONE',''))
    for _ in range(180):
        if lib.gme_play(emu,88200,buf):sys.exit(1)
        w.writeframesraw(buf.raw)
        if lib.gme_track_ended(emu):break
lib.gme_delete(emu)
