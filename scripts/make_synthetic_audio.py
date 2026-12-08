"""Generate a short stereo non-speech synthetic signal, never customer audio."""
import argparse, math, struct, wave
p=argparse.ArgumentParser();p.add_argument('output');a=p.parse_args()
with open(a.output,'xb') as file:
    with wave.open(file,'wb') as out:
        rate=16000
        out.setparams((2,2,rate,rate*3,'NONE','not compressed'))
        out.writeframes(b''.join(struct.pack('<hh',
            int(4800*math.sin(2*math.pi*330*i/rate)),
            int(4300*math.sin(2*math.pi*440*i/rate))) for i in range(rate*3)))
