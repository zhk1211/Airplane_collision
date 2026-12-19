"""Substep and glass observations for the C05 teaching insert. No film dependencies."""
import numpy as np
import csv,math
from kit import load,sha
from chronograph import validate,CLOCK,STEM
from facade import Facade
from inspect_track import read

FRAMES=240
def dataset(glass='glass_hero'):
    binding=load('evidence/chrono.json')
    if sha('evidence/chrono.csv')!=binding['sha']['.probe']:
        raise ValueError('Unverified substep samples')
    for ext,value in binding['sha'].items():
        if sha(STEM.with_suffix(ext))!=value:raise ValueError('Changed C05 input')
    metrics=validate(STEM)
    if metrics!=binding['metrics'] or binding['clock']!=CLOCK:raise ValueError('C05 clock changed')
    if glass not in ('glass_hero','dice_hero'):raise ValueError('Unknown C05 glass model')
    diced=glass=='dice_hero'
    parent=load('evidence/'+glass+'.json')
    path='out/glazing/'+glass+'/c05.glass'
    ledger=glass+'_full.csv'
    if sha(path)!=parent['files']['c05']['sha'] or sha('evidence/'+ledger)!=parent['logs'][ledger]:
        raise ValueError('Glass samples do not correspond to C05')
    if diced:
        with np.load(path,allow_pickle=False) as data:
            flags,arrivals=data['flags'],data['birth']
            if not np.array_equal(data['ticks'],np.arange(40,280)):raise ValueError('Wrong packet clock')
    else:cache=Facade(path,True)
    with open('evidence/'+ledger) as h:
        panes=list(csv.DictReader(h))
    plank=np.array([int(p['tick']) for p in panes])
    if len(set(p['pane'] for p in panes))!=40:raise ValueError('Bad pane ledger')
    probe=np.genfromtxt('evidence/chrono.csv',delimiter=',',names=True)
    steel,_=read(str(STEM))
    counts=[]
    for i in range(FRAMES):
        if diced:
            intact=int((arrivals>40+i).sum())
            airborne=int((flags[i]==3).sum())
            if int((flags[i]==0).sum())!=intact*(flags.shape[1]//40):raise ValueError('Inconsistent packet release')
        else:
            s=cache.rows(i)
            intact=int((cache.ids[s]<40).sum())
            airborne=int((cache.state[s]==3).sum())
        if int((plank<=40+i).sum())!=40-intact:raise ValueError('Timing of crack onset')
        counts.append([40-intact,airborne])
    ticks=[metrics['load_onset_tick'],int(plank.min())*8,metrics['clip42']['tick'],metrics['fracture']['tick']]
    shots=[math.ceil((t-CLOCK['first_tick'])/8) for t in ticks]
    if shots!=[21,27,58,135]:raise ValueError('Story points do not match trace')
    return dict(raw=steel,metrics=metrics,probe=probe[::8],all=probe,ticks=ticks,events=shots,glass=counts,diced=diced)
