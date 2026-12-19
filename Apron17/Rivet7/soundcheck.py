"""Check source timing and synthetic stereo signals. No audio assets required.
Writes only evidence/audio_tracks.json. No Blender, no SSH.
"""
from pathlib import Path
import csv,math,sys
import numpy as np
from sound import foley
from kit import sha,load,atomic
from inspect_track import read


def sample(track,glazing,dice=False):
    base='out/trials/'+track
    cache,_=read(base)
    with open(base+'.csv') as fp:events=list(csv.DictReader(fp))
    q=np.fromfile(base+'.loads',dtype='<f8').reshape(-1,14)
    tag='aft_precision' if track=='precision' else 'glass_hero'
    if dice:tag='dice_precision' if track=='precision' else 'dice_hero'
    glass=Path('out/glazing',tag,track+'.glass')
    tape=load('evidence/'+tag+'.json')
    if sha(glass)!=tape['files'][track]['sha']:raise ValueError('Wrong glass cache')
    with np.load(glass,allow_pickle=False) as db:contacts=db['audio'].astype('d')
    c05=track=='c05'
    a=foley(cache,events,contacts=q,insert=c05,glass=contacts if glazing else None)
    assert a.shape==(384000,2) and np.isfinite(a).all()
    return a,contacts


def level(sound):
    return round(20*math.log10(max(float(np.sqrt(np.mean(np.square(sound)))),1e-9)),2)


def metrics(s):
    sr=48000
    e=np.abs(np.fft.rfft(s*np.hanning(len(s))[:,None],axis=0))**2
    h=np.fft.rfftfreq(len(s),1/sr)
    return dict(peak_dB=round(20*math.log10(float(np.max(abs(s)))),3),rms_dB=level(s),
        energy_pct={f'{lo}-{hi}':round(float(np.sum(e[(h>=lo)&(h<hi)])/np.sum(e))*100,4)
             for lo,hi in ((0,25),(25,200),(200,1600),(1600,6500),(6500,16000),(16000,24001))},
        correlation=round(float(np.corrcoef(s.T)[0,1]),3),
        mono_rms_dB=level(s.mean(axis=1)),floor_rms_dB=min(level(ch) for ch in np.array_split(s,40)))


def main():
    import argparse
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--dice',action='store_true',help='New packets only: write evidence/audio_dice.json')
    args=p.parse_args()
    report={'sound':sha('sound.py')}
    for key in ('precision','hero','c05'):
        s,contacts=sample(key,True,args.dice)
        bare,_=sample(key,False,args.dice)
        record=metrics(s)
        assert record['peak_dB']<-.8 and record['floor_rms_dB']>-70
        assert abs(record['mono_rms_dB']-record['rms_dB'])<4.
        onsets=contacts[contacts[:,1]==0,0]
        t=onsets.min()
        ts=(t-40)/30 if key=='c05' else .2+(t-60)/120.
        assert t==67 and len(onsets)==(29 if key=='c05' else 40)
        record.update(steel=metrics(bare),first_glass_play_s=float(ts),pane_events=len(onsets))
        report[key]=record
        print(key,record['peak_dB'],record['rms_dB'],record['mono_rms_dB'],record['energy_pct'])
    atomic('evidence/audio_dice.json' if args.dice else 'evidence/audio_tracks.json',report)


if __name__=='__main__': main()
