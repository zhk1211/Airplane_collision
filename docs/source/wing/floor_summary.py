import numpy as np
def need(condition,message):
    if not condition:raise ValueError(message)

def profile(raw):
    """Only sums of the *pre-shader* packed extinction proxy in world space."""
    nx,ny,nz,dx=320,288,320,.075
    j=raw[:,0]
    need(len(j) and int(j.max())<nx*ny*nz,'Grid extent')
    zone=(j%nx)*dx-24.5<=-9.3
    z=j//(nx*ny)
    weights=4*np.square((raw[:,1]&2047).astype('d')/2047.)*dx**3
    layers=np.bincount(z[zone].astype('i'),weights=weights[zone],minlength=nz)
    height=np.arange(nz)*dx+.0375
    total=layers.sum()
    need(total>0,'Expected burning outboard sector')
    q=lambda x:round(float(x),6)
    return dict(all_cells=len(j),outboard=q(total),whole=q(weights.sum()),
            floor=q(layers[height<1.5].sum()),floor_pct=q(100*layers[height<1.5].sum()/total),
            below3_pct=q(100*layers[height<3.].sum()/total),
            bottom05_m=q(height[np.searchsorted(layers.cumsum(),total*.05)]))
