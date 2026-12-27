"""Stable signals for the allocator and its paired ablations."""
from core import *
from fusion import standard
from scipy.special import expit,logit
SEEDS=[143,947,2381]
KEYS=['rank','reward','net60','multiscale','up','industry','safe','drawdown','tail','uncertainty']
# Signed signals, all oriented higher is better. Pre-specified before V2 evaluation.
PRIOR=np.array([.235,.095,.052,.070,.041,.027,.236,.134,.072,.038],dtype='f')
assert np.isclose(PRIOR.sum(),1)
VARIANTS=['V1','V2','no_drawdown','no_state','no_global','no_optimizer','no_horizons','no_uncertainty','equal_rs','low_vol','pool','pilot','no_peer']
LABELS=['V1.0','V2.0','关新增回撤与尾部项','关状态门控','关海外输入','内层仅用先验权重','关多周期项','关不确定性','排名与低风险各半','低波动','全池等权','首轮融合','关同类比较']
def stable(anchor,peer,inner,action):
    # Updated design after first pass. Do not select parameters by offset.
    return .70*anchor+(.15*peer if action!='no_peer' else 0)+.15*inner
def span(tag):
    l,r=bounds(tag);off=arr('offsets')
    return slice(off[l] if tag!='final' else off[-2],off[r])
def original(tag):
    path=REF/'models'/tag
    def read(k):return np.load(path/(k+'.npy'),mmap_mode='r',allow_pickle=False)
    sid=arr('sector_index')[span(tag)]
    return np.column_stack([read('rank'),read('risk'),read('up'),read('tabular')[:,1],read('temporal')[:,1],
                   np.where(sid<0,np.nan,read('sector')[sid]),np.load(M/tag/'reward.npy'),np.load(M/tag/'path.npy')]).astype('f')
def ensemble(tag,mode):
    return [np.load(M/tag/f'{mode}_{seed}.npy',mmap_mode='r') for seed in SEEDS]
def components(raw,neural,d,st,mkt,mode='full'):
    z=lambda x:standard(x,d)
    # All z scores, including uncertainty, use only the same day's cross section.
    net=(neural[0]+neural[1]+neural[2])/3
    rank=net[:,3]
    spread=np.sqrt(sum((a[:,3]-rank)**2 for a in neural)/3)
    dis=np.abs(z(rank)-z(raw[:,0]))
    # Weighted contributions of independent models. Nothing uses tomorrow's constituents.
    base=.73*z(raw[:,0])+.18*z(raw[:,3])+.09*z(raw[:,4])
    early=.15*z(net[:,0])+.2*z(net[:,1])+.65*z(net[:,2])
    late=.65*z(net[:,4])+.35*z(net[:,5])
    dd=.44*z(raw[:,7])+.33*z(net[:,8])+.15*z(net[:,7])+.08*z(net[:,6])
    extreme=.31*z(net[:,16])+.21*z(net[:,17])-.29*z(net[:,12])-.19*z(net[:,9])
    uncertain=.40*z(spread)+.26*z(dis)+.34*z(net[:,11]-net[:,9])
    x=np.column_stack([base,z(raw[:,6]),.74*z(rank)+.26*z(net[:,13]),.48*early+.52*late,
           .68*z(raw[:,2])+.32*z(net[:,14]),z(raw[:,5]),-z(raw[:,1]),-dd,-extreme,-uncertain])
    if mode!='nostate':
        k=d-d[0];p=st[k];risk=mkt[k,1] if mode=='noglobal' else mkt[k,3]
        x[:,6:]*=np.clip(1+.14*(p[:,0]-p[:,2])+.50*(risk-.60),.64,1.38)[:,None]
    return x.astype('f'),net,spread
def load(tag,mode='full'):
    a=span(tag);d=arr('day')[a]
    days=slice(d[0],d[-1]+1)
    return components(original(tag),ensemble(tag,mode),d,ca('state_'+tag)[days],ca('macro_'+tag)[days],mode)
def stacked(tag):
    for mode in ['full','noglobal','nostate']:
        x,net,sp=load(tag,mode)
        assert np.isfinite(x).all()
        np.save(M/tag/(mode+'_x.npy'),x)
        if mode=='full':
            np.save(M/tag/'mean.npy',net);np.save(M/tag/'std.npy',sp)
        del x,net,sp
    log('stacked',tag)
def score(x,w,action):
    weights=np.array(w,dtype='f')
    if action=='no_drawdown':weights[7:9]=0
    if action=='no_horizons':weights[3]=0
    if action=='no_uncertainty':weights[9]=0
    if action=='no_optimizer':weights=PRIOR
    return x@weights
def calibrated(net,par):
    a=net.copy()
    for key,col in [('up',14),('draw',15),('tail',16),('joint',17)]:
        bias,slope=par[key];a[:,col]=expit(bias+slope*logit(net[:,col].clip(.001,.999)))
    a[:,9]=np.minimum(a[:,10],a[:,9]+par['lo']).clip(-1,None)
    a[:,11]=np.maximum(a[:,10],a[:,11]+par['hi'])
    a[:,12]=np.minimum(a[:,9],a[:,12]+par['es']).clip(-1,None)
    a[:,13]+=par['mean']
    for k,adj in enumerate(par['dd']):a[:,6+k]=(a[:,6+k]+adj).clip(0,1)
    a[:,6:9]=np.maximum.accumulate(a[:,6:9],axis=1)
    a[:,16]=np.minimum(a[:,15],a[:,16]);a[:,17]=np.minimum(a[:,16],a[:,17])
    return a
if __name__=='__main__':
    for k in sys.argv[1:] or [x[0] for x in FOLDS]:stacked(k)
