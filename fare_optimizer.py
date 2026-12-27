"""Exact fixed-fare purchase comparison for a single natural month.

Monthly PAYG: after accumulating 90 yuan, subsequent fares are 10% off.
One active pass per person; a next pass can be bought after using up the previous one.
No transfer/other discounts, no day passes, no refund assumed; all rides within pass validity.
Prices handled in fen to avoid floating point tie errors. Ordinary payment wins on ties.
"""
from __future__ import annotations
from dataclasses import dataclass
from functools import lru_cache
import math

PACKAGES=((35,190),(45,210),(60,270),(90,390))

def payg_cents(fare_yuan:int,rides:int,already_yuan:float=0,threshold_yuan:int=90)->int:
    if not isinstance(fare_yuan,int) or fare_yuan<1 or rides<0 or already_yuan<0:
        raise ValueError('fare and ride count must be valid nonnegative amounts')
    # The trip that reaches the threshold is full price; following trips get 9折.
    remaining=max(0,round(threshold_yuan*100-already_yuan*100))
    full=min(rides,(remaining+fare_yuan*100-1)//(fare_yuan*100))
    return fare_yuan*(100*full+90*(rides-full))

@dataclass(frozen=True)
class Plan:
    total_cents:int
    passes:tuple[int,...]
    payg_rides:int
    unused_rides:int
    @property
    def label(self):
        if not self.passes:return '普通'
        return '+'.join(str(k) for k in self.passes)

@lru_cache(maxsize=None)
def best_plan(fare:int,n:int,already:float=0)->Plan:
    if n<0 or n>1000:raise ValueError('ride count must be 0–1000')
    # dp[i] represents i completed rides, all purchased passes exhausted in sequence.
    # A partially used last pass is allowed, but no simultaneous active passes.
    dp=[None]*(n+1);dp[0]=(0,())
    best=Plan(payg_cents(fare,n,already),(),n,0)
    def key(p):return (p.total_cents,len(p.passes),p.unused_rides,p.passes)
    for i in range(n+1):
        if dp[i] is None:continue
        cost,used=dp[i];left=n-i
        p=Plan(cost+payg_cents(fare,left,already),used,left,0)
        if key(p)<key(best):best=p
        for k,price in PACKAGES:
            if not left:continue
            new=(cost+price*100,used+(k,))
            if k<=left:
                j=i+k
                if dp[j] is None or (new[0],len(new[1]),new[1])<(dp[j][0],len(dp[j][1]),dp[j][1]):dp[j]=new
            else:
                option=Plan(new[0],new[1],0,k-left)
                if key(option)<key(best):best=option
    return best

def intervals(fare:int,nmax:int=90):
    rows=[];start=1;prev=best_plan(fare,1).label
    for n in range(2,nmax+1):
        label=best_plan(fare,n).label
        if label!=prev:
            rows.append((start,n-1,prev));start=n;prev=label
    rows.append((start,nmax,prev))
    return rows

def test():
    assert payg_cents(5,18)==9000 and payg_cents(5,19)==9450
    assert payg_cents(7,13)==9100 and payg_cents(7,14)==9730
    assert payg_cents(5,3,85)==1400
    assert best_plan(5,44).label=='普通'
    assert best_plan(5,45).label=='45'
    assert best_plan(5,48).label=='普通'  # tie breaks in favor of ordinary
    assert best_plan(6,44).label=='45'
    assert best_plan(12,70).label=='35+35'
    # Independent exhaustive enumeration, including sequential passes, against DP.
    from itertools import product
    for f in range(3,18):
        for n in range(1,121):
            best=payg_cents(f,n)
            for counts in product(*(range(n//k+2) for k,_ in PACKAGES)):
                cap=sum(k*c for (k,_),c in zip(PACKAGES,counts))
                if not cap:continue
                if cap>n and not any(c and cap-k<n for (k,_),c in zip(PACKAGES,counts)):continue
                cost=sum(price*c*100 for (_,price),c in zip(PACKAGES,counts))+payg_cents(f,max(0,n-cap))
                best=min(best,cost)
            assert best==best_plan(f,n).total_cents,(f,n)
    print('Fare optimizer passed 1,800 exhaustive comparisons and boundary checks.')

if __name__=='__main__':test()
