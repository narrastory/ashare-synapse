"""Entry-accurate return paths and market-risk supervision on the same universe."""
from core import *
def main():
    assert_data()
    dates,off,d,stock=panel()
    eligible=ca('eligible');entry=arr('entry');loc=arr('loc');px=arr('price');op=ca('opens')
    start=bounds('seed')[0];end=len(dates)-H
    index=np.flatnonzero(eligible[off[start]:off[end]])+off[start]
    store('positions',index)
    ret=arr('y60')
    paths=mem('paths',(len(index),H));market=np.full((len(dates),3),np.nan)
    for j in range(dates.searchsorted('2000-01-01'),end):
        ii=np.flatnonzero(eligible[off[j]:off[j+1]])+off[j]
        if len(ii)==0:continue
        seq=loc[j+1:j+H+1,stock[ii]]
        valid=(seq>=0)&np.isfinite(px[seq])
        track=np.maximum.accumulate(np.where(valid,np.arange(H)[:,None],0),axis=0)
        close=px[np.take_along_axis(seq,track,axis=0)]
        perf=np.where(entry[ii],close/op[j+1,stock[ii]]-1,0)
        assert np.allclose(perf[-1],ret[ii],atol=1e-5)
        if j>=start:
            a,b=index.searchsorted([off[j],off[j+1]])
            assert np.array_equal(index[a:b],ii)
            paths[a:b]=perf.T
        if len(ii)>=100:
            nav=np.r_[1.,1+perf.mean(1,dtype='d')]
            dd=1-nav/np.maximum.accumulate(nav)
            market[j]=nav[-1]-1,dd[:21].max(),dd.max()
    paths.flush()
    store('pooltarget',market)
    log('paths checked',len(index),np.isfinite(market[:,2]).sum())
if __name__=='__main__':main()
