"""One camera response curve, sampled into a 3D cube for the colourist.
No reference images, screen masks, keyed flames, composited fire or time keys.
"""
import numpy as np
from pathlib import Path

def smooth(v):
    x=np.clip(v,0.,1.)
    return x*x*(3.-2.*x)
def lutfile(dst):
    n=49
    z,y,x=np.mgrid[0:n,0:n,0:n]/float(n-1)
    # Gain in the warm shoulder falls smoothly to zero at the white point.
    warm=smooth((x-z-.013)/.31)*smooth((x-y+.049)/.12)*smooth((x-.27)/.64)
    high=smooth((x-.745)/.251)
    cool=smooth((z-x)/.35)
    r=x+warm*(1.-x)*.304
    g=y+warm*(.021+.071*high)-.009*warm*(1.-high)
    b=z-warm*np.minimum(.327,z*.478)
    # Keep steel and glancing blue highlights cool; slight toe contrast.
    a=np.stack([r,g+.011*cool,b+.011*cool],axis=-1)
    a=np.clip(a+.086*a*(1.-a)*(a-.46),0.,1.)
    with Path(dst).open('w') as fp:
        fp.write('TITLE "Apron 17 | Wet apron"\nLUT_3D_SIZE %d\n'%n)
        np.savetxt(fp,a.reshape(-1,3),fmt='%.6f')
    return dst

def grade(cube,rgb=False):
    # PNGs are full-range RGB already. Keep the 16-bit intermediate until
    # the final BT.709 conversion. The LUT is identical for both paths.
    before='' if rgb else 'scale=in_color_matrix=bt709:in_range=tv:out_range=pc:flags=accurate_rnd+full_chroma_int,'
    return (before+
            'format=gbrp16le,lut3d=file='+str(cube)+':interp=tetrahedral,'
            'scale=out_color_matrix=bt709:in_range=pc:out_range=tv:flags=accurate_rnd+full_chroma_int,'
            'format=yuv420p,setsar=1,setparams=range=limited:color_primaries=bt709:color_trc=bt709:colorspace=bt709')

if __name__=='__main__':
    import sys,subprocess as sp, imageio_ffmpeg as ff
    from dispatch import ident,require
    from kit import load, sha
    tag=ident(sys.argv[1]);rec=load(f'evidence/{tag}.json')
    path=f'movies/Rivet11-{tag}.mp4'
    require(rec['wing']['mode']=='proof' and sha(path)==rec['remote']['mp4'],'Grade preview requires proof')
    cube=lutfile('out/camera.cube')
    sp.run([ff.get_ffmpeg_exe(),'-v','error','-y','-i',path,'-filter_threads','3',
        '-vf',grade(cube),'-c:v','libx264','-threads','4','-crf','12','-preset','fast','out/'+tag+'-grade.mp4'],check=True)
