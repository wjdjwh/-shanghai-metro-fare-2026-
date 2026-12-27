"""Shanghai metro repricing counterfactual; no official post-policy estimate used.

Run: python estimate.py (requires numpy; openpyxl optional for workbook).
All computations operate on trip-weighted distance/frequency distributions.
"""
from __future__ import annotations

import csv
import itertools
import json
import math
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parent
OUT = ROOT / 'output'
CFG = json.loads((ROOT / 'data' / 'inputs.json').read_text(encoding='utf-8'))
DX = CFG['distance_grid_step_km']
D = np.arange(DX / 2, CFG['distance_max_km'], DX)
SHORT = D <= 12
OLD = 3 + np.searchsorted(CFG['old_thresholds_km'], D, side='left')
NEW = 3 + np.searchsorted(CFG['new_thresholds_km'], D, side='left')
OLD_PAID = CFG['actual_old_fare_yuan']
TRIPS = CFG['daily_entry_count'] * CFG['days_in_year']
MONTH_TRIPS = TRIPS / 12
WORK_SHARE = (CFG['workdays'] * CFG['workday_boardings']) / (
    CFG['workdays'] * CFG['workday_boardings'] + CFG['rest_days'] * CFG['rest_day_boardings'])
COMMUTE_TRIP_SHARE = WORK_SHARE * CFG['historical_commute_share_on_workdays']
MODELS = ['historical_prior', 'empirical_2011', 'gamma', 'lognormal', 'weibull']


def fare(distance, thresholds):
    return 3 + int(np.searchsorted(thresholds, distance, side='left'))


def norm(x):
    return x / x.sum()


def bisect(fn, lo, hi, target, iterations=75):
    flo, fhi = fn(lo) - target, fn(hi) - target
    if abs(flo) < 1e-12:
        return lo
    if abs(fhi) < 1e-12:
        return hi
    if flo * fhi > 0:
        raise ValueError(f'No root: {flo=}, {fhi=}, {target=}')
    for _ in range(iterations):
        mid = (lo + hi) / 2
        fm = fn(mid) - target
        if flo * fm <= 0:
            hi, fhi = mid, fm
        else:
            lo, flo = mid, fm
    return (lo + hi) / 2


def tilt_to_mean(q, share, mean):
    # Relative entropy projection: exact short-distance share and mean.
    # The intercepts are eliminated by normalization within each segment.
    logq = np.log(np.maximum(q, 1e-300))

    def probs(beta):
        logw = logq + beta * D
        w = np.exp(logw - logw.max())
        p = np.empty_like(w)
        p[SHORT] = share * norm(w[SHORT])
        p[~SHORT] = (1 - share) * norm(w[~SHORT])
        return p

    beta = bisect(lambda b: float(probs(b) @ D), -0.5, 0.5, mean)
    return probs(beta)


def distance_dist(model, mean=16.45, share=0.45, short_alpha=1.0, tail=None):
    """Historical-prior KL projection or 2-parameter smooth distributions.

    Fit mean and mass below 12 km using the numerical grid, not the official fare estimate.
    Smooth models are first calibrated to the mean and then the short-distance share.
    """
    if model in ['historical_prior','empirical_2011']:
        mode = CFG['historical_distance_mode_km']
        if tail is None:
            tail = CFG['historical_tail_decay_per_km']
        q = np.where(D <= mode, (D / mode) ** short_alpha, np.exp(-tail * (D - mode)))
        if model == 'empirical_2011':
            # Published 2011 trip-distance histogram, smoothed within each bin using 2017 prior.
            # Retain exact historical band masses before calibration to the 2025/current moments.
            empirical=np.zeros_like(q)
            for lo,hi,mass in CFG['historical_2011_distance_bands']:
                mask=(D>lo)&(D<=hi)
                empirical[mask]=mass*norm(q[mask])
            q=empirical
        return tilt_to_mean(q, share, mean)

    def density(shape, scale):
        if model == 'gamma':
            logq = (shape - 1) * np.log(D) - D / scale
        elif model == 'lognormal':
            logq = -np.log(D) - (np.log(D) - math.log(scale)) ** 2 / (2 * shape ** 2)
        elif model == 'weibull':
            logq = (shape - 1) * np.log(D / scale) - (D / scale) ** shape
        else:
            raise ValueError(model)
        return norm(np.exp(logq - logq.max()))

    def at_shape(shape):
        scale = bisect(lambda s: float(density(shape, s) @ D), 0.001, 500, mean, 45)
        return density(shape, scale)

    bounds = {'gamma': (0.7, 10), 'lognormal': (0.15, 1.4), 'weibull': (0.6, 5)}
    shape = bisect(lambda x: float(at_shape(x)[SHORT].sum()), *bounds[model], share, 40)
    return at_shape(shape)


def regular_probability(p, share, odds_ratio):
    slope = math.log(odds_ratio) / 10
    def f(a):
        return 1 / (1 + np.exp(-(a + slope * (D - 16.45))))
    a = bisect(lambda x: float(p @ f(x)), -30, 30, share)
    return f(a)


def payg(f, n, threshold, eligible):
    """Identical fare per ride within the month; discount starts AFTER reaching threshold."""
    full = np.minimum(n, np.ceil(threshold / f))
    return f * n - eligible * (1 - CFG['full_discount_rate']) * f * (n - full)


def simulate(p, params):
    regular_share = COMMUTE_TRIP_SHARE + params['additional_regular_trip_share']
    r = regular_probability(p, regular_share, params['regular_odds_ratio_per_10km'])
    groups = []
    for name, prob, key in [('regular', r, 'regular_monthly_rides_and_trip_share'),
                            ('casual', 1-r, 'casual_monthly_rides_and_trip_share')]:
        for n, w in params[key]:
            groups.append((name, n, p * prob * w))
    # Old non-pass payment before additional discounts, calibrated ONLY to observed 2025 paid average.
    old_before_other = sum(float(w @ (payg(OLD,n,CFG['old_full_discount_threshold_yuan'],params['old_threshold_eligibility'])/n)) for _,n,w in groups)
    residual = old_before_other - OLD_PAID
    if residual < -1e-6:
        raise ValueError(f'Old fare calibration infeasible: {old_before_other:.4f} < {OLD_PAID}')
    # A residual captures other reductions, e.g., bus transfer, special tickets, measurement mismatch.
    # Central counterfactual carries it forward per PAYG ride, not per pass-covered ride.
    other = max(0, residual) * params['other_discount_retention']
    new_payg = 0.0
    new_best = 0.0
    pass_savings = 0.0
    pass_eligible_trip_share = 0.0
    pass_covered_trip_share = 0.0
    old_by_dist = np.zeros_like(p)
    new_by_dist = np.zeros_like(p)
    pending = []
    capacity = {k:0.0 for k,_ in CFG['passes']}
    for name,n,w in groups:
        old = payg(OLD,n,CFG['old_full_discount_threshold_yuan'],params['old_threshold_eligibility'])/n - max(0,residual)
        direct = payg(NEW,n,CFG['new_full_discount_threshold_yuan'],params['new_threshold_eligibility'])/n - other
        choice = direct.copy()
        best_count = np.zeros_like(D)
        best_k = np.zeros_like(D)
        for k, price in CFG['passes']:
            remain = max(0, n-k)
            # Unused rides expire. Extra rides purchased via PAYG; no concurrent discount on pass rides.
            total = (price + payg(NEW,remain,CFG['new_full_discount_threshold_yuan'],params['new_threshold_eligibility']) - other * remain)/n
            win = total < choice - 1e-12
            choice = np.where(win,total,choice)
            best_count = np.where(win,min(k,n),best_count)
            best_k = np.where(win,k,best_k)
        savings = direct - choice
        pending.append((n,w,old,direct,choice,savings,best_count,best_k))
        for k in capacity:
            capacity[k] += float(w @ (best_k == k)) * MONTH_TRIPS / n
    if params.get('monthly_pass_sales') is not None:
        target=min(float(params['monthly_pass_sales']),sum(capacity.values()))
        mix=dict(CFG['pass_sales_mix_scenario'])
        allocation={k:min(capacity[k],target*mix[k]) for k in capacity}
        # If an assumed category exceeds model potential, redistribute orders to remaining categories.
        left=target-sum(allocation.values())
        if left>1e-7:
            spare={k:max(0,capacity[k]-allocation[k]) for k in capacity}
            total_spare=sum(spare.values())
            for k in capacity:
                allocation[k] += left*spare[k]/total_spare
        uptake={k:allocation[k]/capacity[k] if capacity[k]>0 else 0 for k in capacity}
    else:
        uptake={k:params['economic_pass_adoption'] for k in capacity}
        allocation={k:capacity[k]*uptake[k] for k in capacity}
    # A sensitivity case prioritizes riders with the most yuan saved per pass.
    # The neutral case uses an equal purchase probability within each profitable package type.
    purchase_arrays=[sum(np.where(x[-1]==k,rate,0.) for k,rate in uptake.items()) for x in pending]
    if params.get('buyer_selection') == 'highest_savings_first':
        purchase_arrays=[np.zeros_like(D) for _ in pending]
        for k in capacity:
            weights=np.concatenate([np.where(x[-1]==k,x[1]*MONTH_TRIPS/x[0],0) for x in pending])
            values=np.concatenate([x[5]*x[0] for x in pending])
            order=np.argsort(-values,kind='stable')
            ordered=weights[order]
            before=np.cumsum(ordered)-ordered
            take=np.minimum(ordered,np.maximum(0,allocation[k]-before))
            fraction=np.divide(take,ordered,out=np.zeros_like(take),where=ordered>0)
            unordered=np.empty_like(fraction); unordered[order]=fraction
            for i in range(len(pending)):
                purchase_arrays[i]+=unordered[i*len(D):(i+1)*len(D)]
    for (n,w,old,direct,choice,savings,best_count,best_k),adoption in zip(pending,purchase_arrays):
        actual = direct - adoption * savings
        new_payg += float(w @ direct)
        new_best += float(w @ choice)
        pass_savings += float(w @ (savings * adoption))
        pass_eligible_trip_share += float(w @ (best_count > 0))
        pass_covered_trip_share += float(w @ (best_count/n*adoption))
        old_by_dist += w * old
        new_by_dist += w * actual
    old_net = float(old_by_dist.sum())
    new_net = float(new_by_dist.sum())
    old_base = float(p @ OLD)
    new_base = float(p @ NEW)
    return {
        'mean_distance_km': float(p @ D), 'share_le12': float(p[SHORT].sum()),
        'old_base': old_base, 'new_base': new_base,
        'base_increase_yuan': new_base-old_base, 'base_increase_pct': 100*(new_base/old_base-1),
        'old_paid': old_net, 'new_paid_no_pass': new_payg, 'new_paid_all_economic_pass': new_best,
        'new_paid': new_net, 'net_increase_yuan': new_net-old_net, 'net_increase_pct': 100*(new_net/old_net-1),
        'annual_extra_yi_yuan': (new_net-old_net)*TRIPS/1e8,
        'regular_trip_share': regular_share,
        'old_before_other_discounts': old_before_other,
        'other_discount_residual_yuan': residual,
        'pass_savings_per_trip': pass_savings,
        'trip_share_with_economic_pass_option': pass_eligible_trip_share,
        'pass_covered_trip_share': pass_covered_trip_share,
        'monthly_pass_orders_scenario': sum(allocation.values()),
        'monthly_economic_pass_potential': sum(capacity.values()),
        **{f'potential_{k}_pass_orders':capacity[k] for k in capacity},
        **{f'scenario_{k}_pass_orders':allocation[k] for k in capacity},
        'share_base_rise': float(p[NEW>OLD].sum()),
        'share_base_unchanged': float(p[NEW==OLD].sum()),
        'share_base_fall': float(p[NEW<OLD].sum()),
        'share_base_rise_ge30pct': float(p[(NEW/OLD-1)>=0.3-1e-10].sum()),
        'share_base_rise_ge40pct': float(p[(NEW/OLD-1)>=0.4-1e-10].sum()),
    }, old_by_dist, new_by_dist


def write_csv(path, rows):
    if not rows:
        return
    with path.open('w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def model_ensemble(mean, share):
    parts = {m: distance_dist(m, mean, share) for m in MODELS}
    # 2017 shape 40%; older exact 2011 bin masses 20%; 3 smooth alternatives 40% in total.
    combo = .4*parts['historical_prior'] + .2*parts['empirical_2011'] + sum(parts[m] for m in MODELS[2:])*(.4/3)
    return parts, combo


def assumption_free_bounds(mean,share,max_km,old_floor):
    """Sharp grid bounds given two distance moments and nonnegative discounts.

    Pareto projection: a vertex with 3 equality constraints has <=3 support points;
    extrema within a constant-fare band occur at endpoints. Intersect the projected
    convex hull with E[old base]>=observed old paid and optimize the fare ratio.
    These intentionally include implausible concentrated distance distributions.
    """
    m=int(np.searchsorted(D,max_km,'right'))
    c=np.where((OLD[1:m]!=OLD[:m-1])|(NEW[1:m]!=NEW[:m-1])|(SHORT[1:m]!=SHORT[:m-1]))[0]
    i=np.unique(np.r_[0,c,c+1,m-1]);v=[]
    for t in itertools.combinations(i,3):
        a=np.array(t); A=np.stack([np.ones(3),D[a],SHORT[a].astype(float)])
        try: p=np.linalg.solve(A,[1,mean,share])
        except np.linalg.LinAlgError: continue
        if p.min()>=-1e-9: v.append((p@OLD[a],p@NEW[a]))
    v=np.array(v); high=v[v[:,0]>=old_floor];low=v[v[:,0]<old_floor]
    r=(high[:,1]/high[:,0]-1)*100
    if len(low):
        a=(old_floor-low[:,0,None])/(high[None,:,0]-low[:,0,None])
        n=low[:,1,None]+a*(high[None,:,1]-low[:,1,None]); r2=(n/old_floor-1)*100
        return {'min_pct':float(min(r.min(),r2.min())),'max_pct':float(max(r.max(),r2.max()))}
    return {'min_pct':float(r.min()),'max_pct':float(r.max())}


def run():
    OUT.mkdir(exist_ok=True)
    mean, share = CFG['mean_distance_km'], CFG['share_at_most_12km']
    params = CFG['central_assumptions']
    parts, combo = model_ensemble(mean, share)
    model_rows = []
    for m,p in {**parts,'ensemble':combo}.items():
        result, _, _ = simulate(p,params)
        model_rows.append({'model':m,**result})
    central, old_d, new_d = simulate(combo,params)

    # Vary both observable aggregates around their disclosed approximate values;
    # these are model sensitivity settings, not a sampling confidence interval.
    distance_rows = []
    scenarios = []
    frequency_cases = {
        'low': {'additional_regular_trip_share':0.02,'regular_odds_ratio_per_10km':1.15,
                'old_threshold_eligibility':.75,'new_threshold_eligibility':.85,
                'regular_monthly_rides_and_trip_share':[[35,.35],[42,.55],[50,.1]],
                'casual_monthly_rides_and_trip_share':[[4,.45],[10,.35],[20,.15],[30,.05]]},
        'central': {},
        'high': {'additional_regular_trip_share':0.12,'regular_odds_ratio_per_10km':1.8,
                 'old_threshold_eligibility':1.,'new_threshold_eligibility':1.,
                 'regular_monthly_rides_and_trip_share':[[35,.05],[42,.35],[50,.3],[60,.2],[90,.1]],
                 'casual_monthly_rides_and_trip_share':[[6,.1],[12,.25],[20,.4],[30,.25]]}
    }
    for mu,s in itertools.product([16.0,mean,16.9],[.43,share,.47]):
        models, ens = model_ensemble(mu,s)
        for m,p in {**models,'ensemble':ens}.items():
            for frequency_case, sales, retained in itertools.product(frequency_cases,[100000,200000,300000,500000,900000],[.75,1]):
                prm = {**params,**frequency_cases[frequency_case], 'monthly_pass_sales':sales,'other_discount_retention':retained}
                try:
                    result,_,_ = simulate(p,prm)
                except ValueError:
                    continue
                scenarios.append({'model':m,'mean_target':mu,'share_le12_target':s,'frequency_case':frequency_case,'sales_target':sales,'other_discount_retention':retained,**result})
            # Base result does not depend on discount/frequency assumptions.
            distance_rows.append({'model':m,'mean_target':mu,'share_le12_target':s,
                                  'old_base':float(p@OLD),'new_base':float(p@NEW),
                                  'base_increase_pct':100*(float(p@NEW)/float(p@OLD)-1)})
    adoption_rows=[]
    for a in [0,.25,.35,.5,.65,.75,1]:
        result,_,_=simulate(combo,{**params,'economic_pass_adoption':a,'monthly_pass_sales':None})
        adoption_rows.append({'adoption':a,**result})
    sales_rows=[]
    for sales in [0,100000,150000,200000,300000,500000,750000,900000,1000000]:
        result,_,_=simulate(combo,{**params,'monthly_pass_sales':sales})
        priority,_,_=simulate(combo,{**params,'monthly_pass_sales':sales,'buyer_selection':'highest_savings_first'})
        sales_rows.append({'sales_target':sales,'high_savings_first_net_increase_pct':priority['net_increase_pct'],**result})

    benchmark=CFG['comparison_only_official_net_increase_pct']
    benchmark_rows=[]
    for selection in ['neutral','highest_savings_first']:
        def at_sales(sales):
            return simulate(combo,{**params,'monthly_pass_sales':sales,'buyer_selection':selection})[0]['net_increase_pct']
        root=bisect(at_sales,0,central['monthly_economic_pass_potential'],benchmark,32)
        rr,_,_=simulate(combo,{**params,'monthly_pass_sales':root,'buyer_selection':selection})
        benchmark_rows.append({'selection':selection,'benchmark_pct':benchmark,'monthly_pass_orders_needed':root,
                               'pass_covered_trip_share':rr['pass_covered_trip_share'],'net_increase_pct':rr['net_increase_pct']})
    bound_rows=[]
    for maxkm in [80,100,150]:
        bound_rows.append({'distance_max_km':maxkm,**assumption_free_bounds(mean,share,maxkm,OLD_PAID)})

    bands=[]
    cuts=sorted(set([0,150,*CFG['old_thresholds_km'],*CFG['new_thresholds_km']]))
    for lo,hi in zip(cuts,cuts[1:]):
        mask=(D>lo)&(D<=hi)
        weight=float(combo[mask].sum())
        if weight<=0: continue
        old, new = int(OLD[mask][0]), int(NEW[mask][0])
        bands.append({'distance_from_km':lo,'distance_to_km':hi,'trip_share':weight,
                      'est_annual_trips':weight*TRIPS,'old_base':old,'new_base':new,'base_increase_pct':100*(new/old-1),
                      'old_paid_estimate':float(old_d[mask].sum()/weight),
                      'new_paid_estimate':float(new_d[mask].sum()/weight),
                      'annual_extra_yi_yuan':float((new_d[mask]-old_d[mask]).sum()*TRIPS/1e8)})

    def bounds(rows,key):
        x=[r[key] for r in rows]
        return {'min':min(x),'max':max(x),'p10':float(np.percentile(x,10)),'p90':float(np.percentile(x,90))}
    plausible = [r for r in scenarios if r['sales_target'] in [100000,200000,300000] and r['other_discount_retention']==1]
    known_sales = [r for r in scenarios if r['sales_target']==100000 and r['other_discount_retention']==1]
    central_calibration = [r for r in scenarios if r['mean_target']==mean and r['share_le12_target']==share and r['other_discount_retention']==1 and r['sales_target']==100000]
    summary={**central,
             'annual_entries':TRIPS,'annual_old_spend_yi_yuan':central['old_paid']*TRIPS/1e8,
             'annual_new_spend_yi_yuan':central['new_paid']*TRIPS/1e8,
             'historical_workday_commute_share':CFG['historical_commute_share_on_workdays'],
             'workday_trip_share_approx':WORK_SHARE,'annual_commute_trip_share_approx':COMMUTE_TRIP_SHARE,
             'base_sensitivity':bounds(distance_rows,'base_increase_pct'),
             'net_sensitivity_all':bounds(scenarios,'net_increase_pct'),
             'net_sensitivity_plausible':bounds(plausible,'net_increase_pct'),
             'net_sensitivity_known_sales':bounds(known_sales,'net_increase_pct'),
             'net_sensitivity_central_calibration':bounds(central_calibration,'net_increase_pct'),
             'net_at_known_sales_high_savings_first':sales_rows[1]['high_savings_first_net_increase_pct'],
             'comparison_benchmark_pct':benchmark,
             'benchmark_order_scenarios':benchmark_rows,
             'assumption_free_bounds':bound_rows,
             'scenario_count':len(scenarios), 'central_parameters':params}
    for name, rows in [('model_comparison',model_rows),('sensitivity',scenarios),('distance_sensitivity',distance_rows),('adoption_sensitivity',adoption_rows),('sales_sensitivity',sales_rows),('distance_bands',bands),('benchmark_order_scenarios',benchmark_rows),('assumption_free_bounds',bound_rows)]:
        write_csv(OUT/(name+'.csv'),rows)
    (OUT/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    np.savetxt(OUT/'estimated_distance_density.csv',np.column_stack([D,combo/DX,*[parts[m]/DX for m in MODELS]]),delimiter=',',header='distance_km,ensemble_density,'+','.join(m+'_density' for m in MODELS),comments='',fmt='%.8f')
    # Core checks: calibration, fare boundaries and weighted monthly accounting.
    assert abs(combo.sum()-1)<1e-10 and abs(combo@D-mean)<1e-7 and abs(combo[SHORT].sum()-share)<1e-7
    for d,a,b in [(3,3,3),(4,3,3),(4.01,3,4),(6,3,4),(6.01,4,4),(8,4,4),(8.01,4,5),(12,4,5),(12.01,4,6),(16,4,6),(16.01,5,7),(23,5,7),(23.01,5,8),(50,8,10),(50.01,8,11)]:
        assert fare(d,CFG['old_thresholds_km'])==a and fare(d,CFG['new_thresholds_km'])==b
    assert abs(central['old_paid']-OLD_PAID)<1e-9
    assert abs(sum(x['trip_share'] for x in bands)-1)<1e-9
    assert abs(sum(x['annual_extra_yi_yuan'] for x in bands)-summary['annual_extra_yi_yuan'])<1e-9
    assert all(adoption_rows[i]['new_paid']>=adoption_rows[i+1]['new_paid']-1e-10 for i in range(len(adoption_rows)-1))
    assert abs(central['monthly_pass_orders_scenario']-CFG['observed_pass_orders_floor'])<1e-5
    assert all(x['high_savings_first_net_increase_pct']<=x['net_increase_pct']+1e-8 for x in sales_rows)
    print(json.dumps(summary,ensure_ascii=False,indent=2))
    print('All calibration and fare accounting checks PASSED.')


if __name__ == '__main__':
    run()
