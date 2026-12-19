"""Generate the eight-second foley from impulses, failure logs, and support strikes.
Only local NumPy, no sound library, no reference-movie audio or sample downloads.
"""

from pathlib import Path
import csv, math, wave
import numpy as np
from kit import load, atomic
from inspect_track import read


def foley(raw, events, sr=48000, reverse=False, contacts=None, insert=False, glass=None):
    rng = np.random.default_rng(108072)
    signal = np.zeros((sr * 8, 2))
    t = np.arange(sr * 8) / sr

    def noise(duration, low, high):
        n = round(duration * sr)
        f = np.fft.rfftfreq(n, 1 / sr)
        response = 1 / np.sqrt(1 + (f / high) ** 6 + (low / (f + 0.1)) ** 6)
        value = np.fft.irfft(np.fft.rfft(rng.normal(size=n)) * response, n=n)
        return value / max(value.std(), 1e-8)

    def mix(s, when, pan=0):
        i = int(max(0, when) * sr)
        n = min(len(s), len(t) - i)
        if n < 1:
            return
        p = max(-0.9, min(0.9, -pan if reverse else pan))
        signal[i : i + n] += s[:n, None] * np.sqrt([1.0 - p, 1.0 + p])

    def env(sec, attack=0.005, decay=5):
        a = t[: int(round(sec * sr))]
        return a, (1 - np.exp(-a / attack)) * np.exp(-a * decay)

    def event(i, when, kind, x, scale):
        # Keep the listening axis in the hangar through editorial cuts:
        # negative world X maps to the right ear (as in the glass layer).
        pan = (-1 if contacts is not None else 1)*np.tanh(x / 12.0)
        timbre = {
            "clip": (420, 0.116, 11.4),
            "seam": (859, 0.055, 13.8),
            "eave": (251, 0.201, 4.2),
            "foot": (93, 0.247, 6.2),
            "hinge": (536, 0.049, 9),
            "rear": (82, 0.322, 3.8),
            "section": (114, 0.28, 4.5),
            "strike": (192, 0.111, 5.9),
        }
        note, amp, damping = timbre[kind]
        a, e = env(1.16, 0.0014, damping)
        freq = rng.uniform(0.78, 1.22) * note

        click = noise(1.16, 198, 7500) * np.exp(-a * 90) * 1.33
        body = noise(1.16, freq * 0.47, freq * 2.7) * e
        steel = sum(
            0.56
            / (1 + j * 0.33)
            * np.sin(2 * np.pi * freq * r * (a - 0.091 * a * a) + rng.random())
            * e
            for j, r in enumerate([1.0, 2.76, 3.21, 6.87, 9.3])
        )
        output = amp * scale * (click + body + steel)
        if kind in ("section", "rear", "foot"):
            a0, e0 = env(1.54, 0.0055, 4.13)
            mix(
                (noise(1.54, 28, 139) + 0.3 * np.sin(2 * np.pi * 54 * a0))
                * e0
                * amp
                * 0.9,
                when,
                pan * 0.43,
            )
        mix(output, when + abs(x) * 0.0004, pan)

    # Engine bed and high metallic compressor, Doppler from the cached speed.
    when = np.arange(240) / 30
    v = np.interp(t, when, raw["v"])
    y = np.interp(t, when, raw["y"])
    range_env = 1 / (1 + ((y - 23) / 22) ** 2)
    for pan in (-0.77, 0.77):
        mix(
            noise(8, 31, 168) * (0.055 + 0.061 * range_env)
            + noise(8, 217, 1341) * (0.014 + 0.02 * range_env),
            0,
            pan,
        )
        phase = np.cumsum(
            2 * np.pi * (82.4 + pan + v - 4 * np.tanh((y - 19) * 0.13)) / sr
        )
        mix(
            (
                0.061 * np.sin(phase)
                + 0.013 * np.sin(phase * 6.92)
                + 0.012 * np.sin(phase * 12.01)
            )
            * (0.54 + 0.46 * range_env),
            0,
            pan,
        )
    impulse = np.abs(raw["J"])
    response = np.convolve(
        impulse, np.array([0.094, 0.215, 0.382, 0.215, 0.094]), "same"
    )
    force = np.sqrt(np.minimum(1.7, response / (3350 if insert else 10300)))
    scrape = np.interp(t, when, force)
    mix((0.158 * noise(8, 48, 431) + 0.044 * noise(8, 183, 4568)) * scrape, 0, 0.03)
    for j in range(1, len(force) - 1):
        if impulse[j] > 2550 and impulse[j] > max(impulse[j - 1], impulse[j + 1]):
            a, e = env(0.93, 0.0033, 5.9)
            volume = min(1.0, (impulse[j] / 14800) ** 0.45)
            mix(
                volume
                * e
                * (
                    noise(0.93, 22, 92) * 0.416
                    + 0.164 * np.sin(2 * np.pi * (54 - 10 * a) * a)
                ),
                when[j],
                0,
            )
    for i, row in enumerate(events):
        f = int(row["frame"])
        start = (f - 90) / 30.0
        if contacts is not None:
            # CSV 'time' records the leading boundary of the failure step.
            # Match the last solved tick, not the next exported exposure.
            tick=round(float(row["time"])*2400)+1
            precise=(tick-320)/240 if insert else .2+(tick-480)/960
            if not start-1/30-1e-6<=precise<=start+1e-6:
                raise ValueError('Inconsistent failure clock')
            start=precise
        priority = (1.27 if row["kind"] == "section" and row["index"] == '259'
                    else 1.9 if row["kind"] == "clip" and row["index"] == '42'
                    else .53) if insert else 1.
        event(i, start, row["kind"], float(row["x"]), priority)
        if row["kind"] == "section":
            a, e = env(0.81, 0.021, 9)
            grow = e[::-1]
            x = float(row["x"])
            mix(
                0.137
                * grow
                * (
                    0.85 * noise(0.81, 228, 1475)
                    + np.sin(2 * np.pi * (158 + 68 * a) * a)
                ),
                start - 0.81,
                (-1 if contacts is not None else 1)*np.tanh(x / 14),
            )
    # Derive a second percussion layer from isolated floor impacts, suppress
    # closely spaced adjacent station contacts on the same piece of metal.
    a = raw["a"]
    n = round((a.shape[1] - 24) / (94 + 7 * 6.8 / 3))
    for j in range(49):
        k = j * 6 * n if j < 9 else 54 * n + (j - 9) * n
        x = a[:, k : k + (6 * n if j < 9 else n), :3]
        z = x[:, :, 2]
        i0 = 0
        for f in range(10, 240):
            tick = (z[f - 1] - z[f]) * (300 if insert else 75)
            i = np.argmax(tick * (z[f] < 0.18) * (z[f - 1] > 0.19))
            if tick[i] > 2.5 and z[f, i] < 0.18 and f - i0 > 9:
                event(0, when[f], "strike", x[f, i, 0], min(1.6, tick[i] / 8))
                i0 = f
    if contacts is not None:
        # A second layer driven by the substep ledger. Unlike the isolated
        # failure transients above this follows *continuous* shearing contact.
        # Mix in the listening frame of the inward-looking master angle.
        signal*=.825
        c=contacts
        normal=c[:,10]
        tangent=np.linalg.norm(c[:,11:14],axis=1)
        sign=np.where(c[:,4]>.0,1,-1)
        for side in (-1,1):
            left=sign==side
            energy=np.bincount(c[left,0].astype(int)-90,weights=tangent[left],minlength=240)
            knocks=np.bincount(c[left,0].astype(int)-90,weights=normal[left],minlength=240)
            ramp=np.interp(t,when,np.sqrt(np.minimum(1.45,energy/1800.)))
            thump=np.interp(t,when,np.minimum(1.15,knocks/11400.)**.5)
            rumble=(.121*noise(8,26,95)+.047*noise(8,108,232))*thump
            # Modal inharmonic squall. Slip modulates both frequency and gain;
            # break up the sustained sound rather than a pure ringing tone.
            amount=np.clip(ramp*.63+thump*.34,0,1)
            rough=noise(8,36,98)
            whistle=np.zeros_like(t)
            for freq in (147,328,750,1265,1873):
                key=freq*rng.uniform(.85,1.08)
                vib=np.sin(2*np.pi/sr*np.cumsum(key*(.87+.23*amount+.026*rough)))
                whistle+=vib*(.98+(noise(8,7,56)*.242))*(147/freq)**.61
            friction=(.152*noise(8,240,1360)+.047*noise(8,1200,6630)+.103*whistle)*ramp
            mix(rumble+friction,0,-side*.59)
        # Engine whine and a short, low-frequency wash as the inlets pass
        # the frame. Peak is tied to their body-coordinate station.
        for side in [-1,1]:
            inlet=np.exp(-((y-24.51)/6.48)**2)
            rush=noise(8,52,194)*.108+noise(8,140,1928)*.034
            phase=np.cumsum(2*np.pi*(311+side*8+18*np.tanh((23-y)/4))/sr)
            mix((rush+.044*np.sin(phase)+.011*np.sin(3.12*phase))*inlet,0,side*.64)
        # A persistent field of much smaller hardware impacts: ground times
        # from recorded ejection position + ballistic fall, not cue frames.
        for e in events:
            x,z=float(e['x']),max(float(e['z']),0.)
            dest=(int(e['frame'])-90)/30+np.sqrt(2*z/9.81)*(10 if insert else 2.5)
            if dest>8:continue
            for delay in [0.,.111,.333]:
                a0,h0=env(.294,.001,22.)
                freq=rng.uniform(773,2350)
                tick=.51*np.sin(np.pi*2*freq*a0)+noise(.294,1300,7890)
                mix(tick*h0*.056*np.exp(-delay*5),dest+delay+rng.uniform(0,.089),-np.tanh(x/10))
    if glass is not None:
        # Project contact time to the display clock *before* grouping. A
        # centre punch, gasket tear and delayed impacts on concrete must not
        # collapse into a crash sample repeated at each edit.
        if glass.shape[1]!=7 or not np.isfinite(glass).all():
            raise ValueError("Bad infill transients")
        original=signal.copy()
        signal[:]=0
        stamps=glass[:,0]
        arrival=(stamps-40)/30 if insert else np.minimum(stamps,60)/300+np.maximum(stamps-60,0)/120
        if min(arrival)<0. or max(arrival)>8.:raise ValueError("Infill time out of range")
        onsets=glass[:,1]==0
        clock_scale=.54 if insert else 1.
        # A splitting front makes a sharp report with an inharmonic glass
        # resonance. A spray of different notes follows the crack report.
        for row,start in zip(glass[onsets],arrival[onsets]):
            _,code,_,x,y0,z,strength=row
            pan=-np.tanh(x/9.)
            scale=(strength/16)**.65*min(1.,1.24-z/45.)
            a,e=env(.47,.00047,21.5*clock_scale)
            impulse=(noise(.47,1160*clock_scale,12500*clock_scale)*.29+
                    noise(.47,370,3500)*.131)*np.exp(-a*107*clock_scale)
            tone=rng.uniform(880,1910)*clock_scale
            chime=sum(np.sin(2*np.pi*tone*q*a)*(.052/q)*e
                      for q in (1.,1.631,2.273,3.718))
            mix((impulse+chime)*scale,start,pan)
            for _ in range(10):
                length=.174
                ax,ex=env(length,.00048,rng.uniform(19.,53.)*clock_scale)
                hz=rng.uniform(2070,7320)*clock_scale
                osc=np.sin(2*np.pi*hz*ax)+.46*np.sin(2*np.pi*1.73*hz*ax)
                mix(osc*ex*scale*rng.uniform(.012,.065),
                    start+.005+rng.gamma(1.47,.049)/clock_scale,pan+rng.uniform(-.3,.3))
        # Energy envelopes per side, plus granular impacts sampled according
        # to the contact ledger. Peak grains, not all 100k microscopic taps.
        for side in (-1,1):
            side_mask=(glass[:,3]*side>=0)&~onsets
            for floor_contact in (False,True):
                mask=side_mask & ((glass[:,1]==3)==floor_contact)
                h=glass[mask];times=arrival[mask]
                if not len(h):continue
                level=np.minimum(h[:,-1],16.)**1.25
                discrete=np.minimum(799,(times*100).astype(int))
                mass=np.bincount(discrete,weights=level,minlength=800)
                attack=np.exp(-np.arange(19)/4.)
                env0=np.convolve(mass,attack)[:800]/sum(attack)
                grit=np.sqrt(np.minimum(1.34,env0/(168 if not insert else 54)))
                density=np.interp(t,np.arange(800)/100,grit)
                broadband=noise(8,1320*clock_scale,9130*clock_scale)*.037
                broadband+=noise(8,433*clock_scale,2080*clock_scale)*.016
                mix(broadband*density,0,-.52*side)
                prob=level/level.sum()
                count=min(len(h),int((520 if floor_contact else 250)*(.58 if insert else 1.)))
                for j in rng.choice(len(h),count,replace=False,p=prob.astype(float)/sum(prob.astype(float))):
                    power=min(1.,(h[j,-1]/8.)**.47)
                    a,e=env(.19,.00024,rng.uniform(18.,71.)*clock_scale)
                    freq=rng.uniform(1490,6160)*clock_scale
                    note=np.sin(2*np.pi*freq*a)+.46*np.sin(2*np.pi*freq*1.537*a)
                    gain=power*rng.uniform(.019,.076)
                    mix(note*e*gain,times[j]+rng.uniform(0.,.006),-np.tanh(h[j,3]/9.))
        # Preserve the structural bass. Glazing is brighter up close but
        # limited separately, so a group of rack failures cannot swamp it.
        pane_limit=.73 if insert else .61
        signal[:]=original*(.88 if insert else .92)+pane_limit*np.tanh(signal/pane_limit)*(.94 if insert else .89)
    # Short asymmetric wall reflections; longer diffusion below 4 kHz.
    dry = signal.copy()
    for d, gain in (
        (0.034, 0.169),
        (0.063, 0.153),
        (0.108, 0.113),
        (0.174, 0.071),
        (0.269, 0.049),
        (0.382, 0.028),
    ):
        j = round(sr * d)
        signal[j:] += dry[:-j, ::-1] * gain
    for ch in range(2):
        n = 2**20
        a, e = env(1.21, 0.081, 5.17)
        tail = e * noise(1.21, 237, 3900)
        tail /= np.linalg.norm(tail)
        signal[:, ch] += (
            0.17
            * np.fft.irfft(np.fft.rfft(signal[:, ch], n) * np.fft.rfft(tail, n), n)[
                : len(signal)
            ]
        )
    fade = np.clip(np.minimum(t / 0.088, (8 - t) / 0.327), 0, 1)
    if contacts is not None:
        # Keep sub-24 Hz excursions from using most of the available headroom.
        hz=np.fft.rfftfreq(len(t),d=1./sr)
        mag=(1.+(23./np.maximum(.1,hz))**6)**-.5
        signal=np.fft.irfft(np.fft.rfft(signal,axis=0)*mag[:,None],n=len(t),axis=0)
    # At 10× slow motion one displayed frame contains a quarter as much
    # contact time as in the main retimed film. Match the insert to the mix.
    gain = 1.08 if insert else (0.55 if contacts is not None else .54)
    result = 0.813 * np.tanh(signal * gain) * fade[:, None]
    return result


def create(track,ledger=False,glazing=False):
    a, _ = read(track)
    with open(track + ".csv") as stream:
        rows = list(csv.DictReader(stream))
    contacts=np.fromfile(track+".loads",dtype="<f8").reshape(-1,14) if ledger else None
    glass=None
    if glazing:
        with np.load(track+".glass",allow_pickle=False) as g:glass=g["audio"].astype(float)
    data = foley(a, rows, contacts=contacts, insert=(track=="c05"),glass=glass)
    with wave.open("impact.wav", "wb") as out:
        out.setparams((2, 2, 48000, 0, "NONE", "NONE"))
        out.writeframes(np.rint(np.clip(data, -1, 1) * 32767).astype("<i2").tobytes())
    assert np.isfinite(data).all()
    db = lambda val: 20 * math.log10(val)
    stats = dict(
        seconds=len(data) / 48000,
        peak_db=db(abs(data).max()),
        rms_db=db(np.sqrt((data * data).mean())),
        events=len(rows),
    )
    print(stats)
    atomic("sound.json", stats)


if __name__ == "__main__":
    job=load("manifest.json")
    create(next(iter(job["tracks"])),job.get("skin",False),job.get("glass",False))
