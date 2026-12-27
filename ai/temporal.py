"""Stage 2. Shared multitask temporal encoder with causal convolutions, LSTM and attention."""
from common import *
import torch
from torch import nn
from torch.nn import functional as F
SEQ=['mom1','mom5','mom20','mom60','intraday','gap_open','close_pos','vol20','ma20',
     'amount_jump','amount_5_20','amount20','illiquidity','rank_r20','rank_vol60','empty20']
LOOK=[55,50,45,40,35,30,25,20,15,10,5,4,3,2,1,0]
BS=8192
class Causal(nn.Module):
    def __init__(self,d):
        super().__init__()
        self.d=d
        self.conv=nn.Conv1d(32,32,3,dilation=d,padding=2*d)
    def forward(self,x):return x+F.gelu(self.conv(x)[:,:,:-2*self.d])
class Network(nn.Module):
    def __init__(self):
        super().__init__()
        self.proj=nn.Linear(len(SEQ),32)
        self.position=nn.Parameter(torch.randn(1,len(LOOK),32)*.03)
        self.recurrent=nn.LSTM(32,32,batch_first=True)
        self.temporal=nn.Sequential(Causal(1),Causal(2),Causal(4))
        self.attention=nn.TransformerEncoderLayer(32,4,64,dropout=.07,activation='gelu',batch_first=True)
        self.head=nn.Sequential(nn.Linear(96,64),nn.SiLU(),nn.Dropout(.1),nn.Linear(64,6))
    def forward(self,x):
        v=self.proj(x)+self.position
        h,_=self.recurrent(v)
        a=self.attention(v)
        t=self.temporal(v.transpose(1,2))
        return self.head(torch.cat([h[:,-1],a[:,-1],t[:,:,-1]],dim=1)).float()
def read_data():
    dates,offsets,day,ids=panel()
    tensor=lambda a:torch.tensor(a,device='cuda')
    def features():return np.column_stack([arr('cols/'+k) for k in SEQ])
    x=tensor(features());d=tensor(day);s=tensor(ids);pos=tensor(arr('loc'));look=tensor(np.array(LOOK,np.int32))
    def batch(idx):
        rows=d[idx,None]-look
        loc=pos[rows.clamp(min=0),s[idx,None]]
        val=x[loc.clamp(min=0)]
        return torch.where((loc[:,:,None]<0)|(rows[:,:,None]<0)|(val==-128),0,val).float()/100
    return batch
def labels():
    x,y,z,w=arr('y60'),arr('target_rank'),arr('worst'),arr('cols/range')
    a=np.column_stack([x>0,np.nan_to_num(y),z<=-.1,arr('y5')>0,arr('y20')>0,np.where(w==-128,0,w/100)]).astype('f')
    return torch.tensor(a,device='cuda')
def predict(model,batch,idx):
    model.eval()
    with torch.no_grad(),torch.autocast('cuda',dtype=torch.bfloat16):
        out=[model(batch(ix)).cpu().numpy()[:,:3] for ix in torch.as_tensor(idx,device='cuda').split(BS)]
    return np.concatenate(out)
def run(tags):
    assert torch.cuda.is_available()
    torch.set_num_threads(4)
    torch.manual_seed(SEED)
    torch.backends.mha.set_fastpath_enabled(False)
    torch.backends.cuda.matmul.allow_tf32=True
    torch.backends.cudnn.allow_tf32=True
    dates,off,day,ids=panel()
    batch=read_data();target=labels()
    entry=torch.tensor(arr('entry'),device='cuda')
    td=torch.tensor(day,device='cuda')
    tmask=torch.tensor([60,60,60,5,20,0],device='cuda')
    scale=torch.tensor([1.,1.6,.7,.15,.20,.12],device='cuda')
    log('cuda',torch.cuda.get_device_name(),len(day),'rows')
    for tag in tags:
        path=MODELS/tag;path.mkdir(exist_ok=True)
        l,r=bounds(tag)
        torch.manual_seed(SEED)
        model=Network().cuda()
        optimizer=torch.optim.AdamW(model.parameters(),lr=.002,weight_decay=.015,fused=True)
        take=np.arange(off[l],dtype='i')
        if PILOT and tag!='final':take=take[day[take]%5==0]
        take=torch.as_tensor(take,device='cuda')
        nepoch=2 if PILOT and tag!='final' else 3
        scheduler=torch.optim.lr_scheduler.OneCycleLR(optimizer,max_lr=.002,epochs=nepoch,
                  steps_per_epoch=(len(take)+BS-1)//BS,pct_start=.10)
        log(tag,'training',len(take),nepoch,'epochs',sum(p.numel() for p in model.parameters()))
        start=time.time()
        for ep in range(nepoch):
            model.train()
            shuffle=take[torch.randperm(len(take),device='cuda')]
            costs=torch.zeros(6,device='cuda')
            for j,idx in enumerate(shuffle.split(BS)):
                x=batch(idx)
                y=target[idx]
                with torch.autocast('cuda',dtype=torch.bfloat16):
                    o=model(x)
                losses=F.binary_cross_entropy_with_logits(o,y,reduction='none')
                losses[:,1]=(o[:,1]-y[:,1])**2
                losses[:,5]=(o[:,5]-y[:,5])**2
                mask=(td[idx,None]+tmask<l)&(entry[idx,None]|(tmask==0))
                weight=.25+.75*torch.exp2((td[idx].float()-l)/972)
                loss=(losses*mask*weight[:,None]).mean(0)
                optimizer.zero_grad(set_to_none=True)
                (loss*scale).sum().backward()
                torch.nn.utils.clip_grad_norm_(model.parameters(),1.)
                optimizer.step();scheduler.step()
                costs+=loss.detach()
                if (ep==0 and j==30) or (j>0 and j%500==0):
                    log(tag,ep,j,'sec',round(time.time()-start,1),'loss',float(costs.sum().item()/(j+1)))
            assert torch.isfinite(costs).all()
            log(tag,'epoch',ep+1,'sec',round(time.time()-start,1),'loss',np.round(costs.cpu().numpy()/(j+1),5))
            torch.save(model.state_dict(),path/'encoder.pt')
        idx=np.arange(off[l],off[r],dtype='i') if tag!='final' else np.arange(off[-2],off[-1],dtype='i')
        pred=predict(model,batch,idx)
        assert np.isfinite(pred).all()
        np.save(path/'temporal.npy',pred)
        put(path/'temporal.json',dict(tag=tag,rows=len(take),epochs=nepoch,horizon=H,parameters=sum(p.numel() for p in model.parameters()),look=LOOK,features=SEQ,seconds=time.time()-start))
        log('done',tag,len(pred))
if __name__=='__main__':run(sys.argv[1:] or [t[0] for t in FOLDS])
