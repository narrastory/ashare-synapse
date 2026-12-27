"""Denoising and multi-horizon supervised auxiliary branch for all dated modalities."""
from common import *
import torch
from torch import nn
from torch.nn import functional as F
class Encoder(nn.Module):
    def __init__(self,n):
        super().__init__()
        self.shared=nn.Sequential(nn.Linear(2*n,128),nn.LayerNorm(128),nn.SiLU(),nn.Dropout(.10),
              nn.Linear(128,64),nn.LayerNorm(64),nn.SiLU())
        self.head=nn.Linear(64,n+5)
    def forward(self,x):
        present=(x!=-128)
        if self.training:present=present&(torch.rand(x.shape,device=x.device)>.13)
        data=torch.cat((torch.where(present,x,0).float()/100,present.float()),dim=1)
        return self.head(self.shared(data)).float()
def run(tags):
    torch.set_num_threads(4)
    dates,off,day,ids=panel()
    x=arr('X')
    input=torch.tensor(x,device='cuda')
    t=torch.tensor(day,device='cuda')
    buy=torch.tensor(arr('entry'),device='cuda')
    y=torch.tensor(np.column_stack([arr('y60')>0,np.nan_to_num(arr('target_rank')),arr('worst')<=-.1,arr('y5')>0,arr('y20')>0]).astype('f'),device='cuda')
    horizons=torch.tensor([60,60,60,5,20],device='cuda')
    output_weights=torch.tensor([1.,1.4,.8,.22,.28],device='cuda')
    size=16384
    for tag in tags:
        path=MODELS/tag;path.mkdir(exist_ok=True)
        torch.manual_seed(SEED)
        model=Encoder(x.shape[1]).cuda()
        l,r=bounds(tag)
        rows=np.arange(off[l],dtype='i')
        if PILOT and tag!='final':rows=rows[day[rows]%5==0]
        data=torch.tensor(rows,device='cuda')
        opt=torch.optim.AdamW(model.parameters(),lr=.002,weight_decay=.02,fused=True)
        epochs=4 if PILOT and tag!='final' else 5
        sched=torch.optim.lr_scheduler.OneCycleLR(opt,max_lr=.002,epochs=epochs,steps_per_epoch=(len(data)+size-1)//size)
        log('training',tag,len(rows))
        for ep in range(epochs):
            loss_sum=torch.zeros(1,device='cuda')
            for j,ix in enumerate(data[torch.randperm(len(data),device='cuda')].split(size)):
                z=input[ix];label=y[ix]
                with torch.autocast('cuda',dtype=torch.bfloat16):out=model(z)
                a=out[:,:5];recon=out[:,5:]
                cost=F.binary_cross_entropy_with_logits(a,label,reduction='none')
                cost[:,1]=(a[:,1]-label[:,1])**2
                mask=(t[ix,None]+horizons<l)&buy[ix,None]
                err=((recon-z.float()/100)**2*(z!=-128)).mean(1)
                weight=.25+.75*torch.exp2((t[ix].float()-l)/972)
                loss=(((cost*mask*output_weights).sum(1)+.27*err)*weight).mean()
                opt.zero_grad(set_to_none=True);loss.backward();opt.step();sched.step()
                loss_sum+=loss.detach()
            log(tag,ep+1,float(loss_sum.item()/(j+1)))
            assert torch.isfinite(loss_sum).all()
        torch.save(model.state_dict(),path/'tabular.pt')
        model.eval()
        b=input[off[l]:off[r]] if tag!='final' else input[off[-2]:]
        with torch.no_grad():
            pred=np.concatenate([model(k)[:,:3].cpu().numpy() for k in b.split(size)])
        assert np.isfinite(pred).all()
        np.save(path/'tabular.npy',pred)
        put(path/'tabular.json',dict(tag=tag,rows=len(data),epochs=epochs,width=x.shape[1],
            parameters=sum(p.numel() for p in model.parameters()),last_input=dates[l-1]))
if __name__=='__main__':run(sys.argv[1:] or [t[0] for t in FOLDS])
