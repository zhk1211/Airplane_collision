"""The only wing pass camera. Coordinates are metres, playback is 30 Hz."""
from math import exp,sin,cos
MAIN=241
ROOT=MAIN+24
START=216
END=329
# Span (positive to port here), chord fraction. Both over the top skin.
SITES=((14.67,.586),(5.97,.623))
def surface(i,y):
    x,q=SITES[i]
    profile=.971-(q-.52)*(.971-.827)/(.69-.52)
    return (.44-x,y-(18.6+.59*x+q*(11.9-.292*x)),4.34+.057*x+profile*(.59-.015*x))

def find_camera(code,f,y):
    if code!='WN':raise ValueError('Only the wing camera belongs in this take')
    t=(f-START)/(END-START)
    # Low, slow truck along the left wing; never crosses the fuselage centreline.
    p=(-10.44-1.12*t,-33.51+7.56*t,.74+.15*t)
    # A short damped response to each front, then a restrained tilt into the cap.
    def kick(d):
        if d<0.:return 0.
        return exp(-d*6.31)*sin(36.18*d)
    pressure=kick((f-MAIN)/30.-.058)+.155*kick((f-ROOT)/30.-.068)
    lift=1.19*exp(-((f-268.)/21.)**2)+.44*exp(-((f-301.)/24.)**2)
    e=(-9.09-1.31*t+.044*pressure,-10.8+8.13*t,4.48+1.08*t+lift+.184*pressure)
    return p,e,20.87+2.09*t

# The structural tape and glass agree on a 300 Hz index. The first 6 intervals
# are real time; afterwards each display frame is four ticks, not ten.
RATE=75
def ticks(f):
    return (f-90)*10 if f<=96 else 60+(f-96)*4

def physical(f):
    return ticks(f)/300.

def age(f,ignition=MAIN):
    # f is the end sample of interval (f-1,f]. Source starts inside the
    # first lit interval, never in the previous frame.
    return (ticks(f)-ticks(ignition-1))/300.
