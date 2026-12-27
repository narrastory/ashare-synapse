"""Multitask neural experts. Bipartite message passing, causal regimes, distributional heads."""
from core import *
import torch
from torch import nn
from torch.nn import functional as F
BS=16384
EPOCHS=5
SEEDS=[143,947,2381]
NAMES=['rank5','rank10','rank20','rank60','rank120','rank250','dd5','dd20','dd60','q05','q50','q95','es05','mean60','up60','dd10prob','dd25prob','joint','aux']
def supported():
    torch.set_num_threads(5)
    torch.backends.cuda.matmul.allow_tf32=True
    torch.backends.cudnn.allow_tf32=True
class Experts(nn.Module):
    def __init__(self,k):
        super().__init__()
        self.base=nn.Sequential(nn.Linear(2*k,160),nn.LayerNorm(160),nn.SiLU(),nn.Dropout(.14),
            nn.Linear(160,96),nn.SiLU())
        self.message=nn.Sequential(nn.Linear(5,16),nn.SiLU(),nn.Linear(16,16))
        self.merge=nn.Sequential(nn.Linear(128,96),nn.LayerNorm(96),nn.SiLU(),nn.Dropout(.10))
        self.head=nn.Linear(96,len(NAMES)*3)
        self.common=nn.Linear(96,len(NAMES))
    def forward(self,x,nodes,edges,state,mode='full'):
        present=x!=-128
        if self.training:present=present&(torch.rand_like(x,dtype=torch.float32)>.06)
        base=self.base(torch.cat([torch.where(present,x,0).float()/100,present.float()],dim=1))
        # Two messages: rolling industry edges and the global market centroid.
        msg=self.message(nodes)*nodes[:,:,4:]
        z=torch.cat([(edges[:,:,None]*msg).sum(1),msg.mean(1)],dim=1)
        if mode=='noglobal':z=z*0
        if mode=='nostate':state=state*0+1/3
        if self.training:
            z=z*(torch.rand_like(z[:,:1])>.23)
            state=torch.where(torch.rand_like(state[:,:1])>.15,state,1/3)
        h=self.merge(torch.cat((base,z),dim=1))
        extra=self.head(h).reshape(-1,3,len(NAMES))
        return (self.common(base)+.65*(extra*state[:,:,None]).sum(1)).float()
def decode(o):
    med=o[:,10:11]
    lo=med-F.softplus(o[:,9:10]);hi=med+F.softplus(o[:,11:12])
    es=lo-F.softplus(o[:,12:13])
    return torch.cat([o[:,:6],F.softplus(o[:,6:9])*.2,
                   lo*.2,med*.2,hi*.2,es*.2,o[:,13:14]*.2,torch.sigmoid(o[:,14:18]),o[:,18:]],dim=1)
def data(device,ix=None):
    if ix is None:ix=slice(None)
    def tensor(x):return torch.tensor(x,device=device)
    x=tensor(arr('X')[ix])
    day=tensor(arr('day')[ix]);sec=tensor(np.maximum(arr('sector1')[ix],0).astype('i'))
    nodes=tensor(ca('nodes'));adj=tensor(ca('adj'))
    assert sec.max()<78
    def features(ids,state):
        j=day[ids]
        return x[ids],nodes[j],adj[j,sec[ids]],state[j]
    return features,day
def training_targets():
    ret=ca('returns')[:,3];dd=ca('dd')
    severe=dd[:,2]>=.25
    d=arr('day')
    # Joint stress: stock drawdown >= 25% AND at least 1/3 of the tradable cross-section suffers the same.
    sync=np.bincount(d,weights=severe)/np.maximum(1,np.bincount(d,weights=np.isfinite(ret)))
    values=np.column_stack([ca('ranks'),dd,ret.clip(-.98,1.25),ret>0,dd[:,2]>=.10,severe,
                      severe&(sync[d]>=1/3),arr('cols/intraday').clip(-100,100)/100]).astype('f')
    return torch.tensor(np.nan_to_num(values),device='cuda')
def predict(model,features,state,rows,mode='full'):
    model.eval()
    with torch.no_grad():
        out=[]
        for idx in rows.split(BS):
            with torch.autocast('cuda',enabled=state.is_cuda,dtype=torch.bfloat16):
                o=model(*features(idx,state),mode=mode)
            out.append(decode(o).cpu().numpy())
    return np.concatenate(out)
def train(tags):
    assert_data();supported()
    features,day=data('cuda')
    labels=training_targets()
    entry=torch.tensor(arr('entry'),device='cuda')
    pool=torch.tensor(ca('eligible'),device='cuda')
    horizons=torch.tensor([5,10,20,60,120,250,5,20,60,60,60,60,60,60,60,60,60,60,0],device='cuda')
    weights=torch.tensor([.25,.32,.52,1.9,.6,.45,.45,.46,.8,.4,.36,.38,.16,.3,.22,.28,.25,.18,.08],device='cuda')
    q=torch.tensor([.05,.50,.95],device='cuda')
    dates,off,_,_=panel()
    width=arr('X').shape[1]
    for tag in tags:
        l,r=bounds(tag)
        state=torch.tensor(ca('state_'+tag),device='cuda')
        rows=torch.arange(off[l],device='cuda',dtype=torch.int32)
        pred=torch.arange(off[l] if tag!='final' else off[-2],off[r],device='cuda',dtype=torch.int32)
        w=(.25+.75*torch.exp2((day.float()-l)/972))*(.9+.55*pool.float())
        log('training',tag,len(rows),len(pred),torch.cuda.get_device_name())
        for seed in SEEDS:
            path=M/tag/f'experts_{seed}.pt'
            if path.exists() and '--resume' in sys.argv and (M/tag/f'nostate_{seed}.npy').exists():continue
            torch.manual_seed(seed);net=Experts(width).cuda()
            opt=torch.optim.AdamW(net.parameters(),lr=.002,weight_decay=.025,fused=True)
            sched=torch.optim.lr_scheduler.OneCycleLR(opt,max_lr=.0022,epochs=EPOCHS,steps_per_epoch=(len(rows)+BS-1)//BS,pct_start=.13)
            start=time.time();curve=[]
            for ep in range(EPOCHS):
                shuffle=rows[torch.randperm(len(rows),device='cuda')];net.train()
                cost=torch.zeros(len(NAMES),device='cuda')
                for j,idx in enumerate(shuffle.split(BS)):
                    with torch.autocast('cuda',dtype=torch.bfloat16):
                        o=net(*features(idx,state))
                    y=labels[idx];p=decode(o)
                    rank=(p[:,:6]-y[:,:6]).square()
                    pathloss=F.smooth_l1_loss(p[:,6:9]*5,y[:,6:9]*5,reduction='none',beta=.35)
                    delta=5*(y[:,9:10]-p[:,9:12])
                    quant=torch.maximum(q*delta,(q-1)*delta)
                    low=p[:,9:10].detach()
                    es_target=low-20*F.relu(low-y[:,9:10])
                    es=(p[:,12:13]-es_target).square()
                    mean=(p[:,13:14]-y[:,9:10]).square()*9
                    prob=F.binary_cross_entropy_with_logits(o[:,14:18],y[:,10:14],reduction='none')
                    aux=(p[:,18:]-y[:,14:]).square()
                    mask=(day[idx,None]+horizons<l)&(entry[idx,None]|(horizons==0))
                    err=torch.cat([rank,pathloss,quant,es,mean,prob,aux],dim=1)
                    loss=(err*mask*w[idx,None]).mean(0)
                    opt.zero_grad(set_to_none=True)
                    (loss*weights).sum().backward()
                    torch.nn.utils.clip_grad_norm_(net.parameters(),1.)
                    opt.step();sched.step();cost+=loss.detach()
                assert torch.isfinite(cost).all()
                curve.append((cost.cpu().numpy()/(j+1)).tolist())
                log(tag,seed,ep+1,round(time.time()-start,2),np.round(np.array(curve[-1])[[3,8,9,14,16]],4))
            torch.save(net.state_dict(),path)
            for mode in ['full','noglobal','nostate']:
                a=predict(net,features,state,pred,mode)
                assert np.isfinite(a).all()
                np.save(M/tag/f'{mode}_{seed}.npy',a)
            put(path.with_suffix('.json'),dict(rows=len(rows),parameters=sum(p.numel() for p in net.parameters()),epochs=EPOCHS,loss=curve,cols=NAMES,
                last_input=dates[l-1],last_signal={str(h):dates[l-h-1] for h in [5,10,20,60,120,250]}))
            log('done',tag,seed,round(time.time()-start,2))
if __name__=='__main__':train([a for a in sys.argv[1:] if not a.startswith('--')] or [x[0] for x in FOLDS])
