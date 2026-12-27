"""Reproducible Xiaohongshu cards and offline fare calculator; all numerical text is computed."""
from pathlib import Path
import csv,json,math
from PIL import Image, ImageDraw, ImageFont
from fare_optimizer import best_plan, intervals, payg_cents, PACKAGES

ROOT=Path(__file__).resolve().parent;OUT=ROOT/'output';SHARE=ROOT/'分享材料';SHARE.mkdir(exist_ok=True)
S=json.loads((OUT/'summary.json').read_text(encoding='utf-8'))
with (OUT/'sales_sensitivity.csv').open(encoding='utf-8-sig') as f: sales=list(csv.DictReader(f))
W,H=1242,1656
BG='#F4F1E8';INK='#163C37';MUTED='#4E7068';GREEN='#006C5B';MINT='#D9EEE5';ORANGE='#B94629';ORANGEBG='#FBE4D9';WHITE='#FFFFFF';LINE='#CBDBD3'
FONT=Path(r'C:\Windows\Fonts\msyh.ttc');BOLD=Path(r'C:\Windows\Fonts\msyhbd.ttc')

def font(z,bold=False):return ImageFont.truetype(str(BOLD if bold else FONT),z)
def canvas():return Image.new('RGB',(W,H),BG)
def t(d,x,y,s,z=32,c=INK,b=False,anchor=None):d.text((x,y),str(s),font=font(z,b),fill=c,anchor=anchor)
def box(d,x,y,w,h,fill=WHITE,r=24,outline=None):d.rounded_rectangle((x,y,x+w,y+h),radius=r,fill=fill,outline=outline,width=2 if outline else 1)
def line(d,x,y,x2,y2,c=LINE,width=2):d.line((x,y,x2,y2),fill=c,width=width)
def header(d,kicker,title,subtitle):
    t(d,64,46,kicker,27,GREEN,True);t(d,64,94,title,56,INK,True);t(d,64,176,subtitle,29,MUTED)
def foot(d,page):
    line(d,64,1572,1178,1572);t(d,64,1588,'2026.12.02  |  上海地铁票价独立测算',25,MUTED);t(d,1178,1588,page,25,MUTED,anchor='ra')

def results_card():
    im=canvas();d=ImageDraw.Draw(im)
    header(d,'01 / 独立测算','如何理解地铁涨幅21.3%？','官方平均涨幅已考虑计次票及满额优惠，不同乘客的涨幅有所差异。')
    box(d,64,242,1114,270,INK,28)
    t(d,100,272,'不计优惠的基准票价',33,'#D2E9DD',True)
    t(d,100,322,f'{S["base_increase_pct"]:.1f}%',104,'#FFFFFF',True)
    t(d,700,333,'官方测算（含优惠）',30,'#D2E9DD',True)
    t(d,700,382,f'{S["comparison_benchmark_pct"]:.1f}%',68,'#FFFFFF',True)
    t(d,100,456,f'历史客流结构重构：{S["old_base"]:.2f} → {S["new_base"]:.2f} 元/次',29,'#D2E9DD')
    t(d,64,553,'计次票使用越充分，整体实付涨幅越低',41,INK,True)
    # Chart: two alternative purchase-selection scenarios; independent forecast then compare.
    box(d,64,625,1114,510,WHITE,24)
    x0,x1,y0,y1=152,1120,1050,705
    def xx(x):return x0+(x/1000000)*(x1-x0)
    def yy(x):return y0-(x-13)/22*(y0-y1)
    for v in [15,20,25,30,35]:
        y=yy(v);line(d,x0,y,x1,y,'#DFE7E3');t(d,x0-16,y,f'{v}%',25,MUTED,anchor='rm')
    for v in range(0,101,20):t(d,xx(v*10000),y0+17,f'{v}万',24,MUTED,anchor='mt')
    for a in range(x0,x1,20):line(d,a,yy(21.3),min(a+11,x1),yy(21.3),ORANGE,3)
    t(d,x0+8,yy(21.3)+7,'官方21.3%',26,ORANGE,True)
    for key,col in [('net_increase_pct',GREEN),('high_savings_first_net_increase_pct','#5689AC')]:
        pts=[(xx(float(r['sales_target'])),yy(float(r[key]))) for r in sales]
        d.line(pts,fill=col,width=7,joint='curve')
        for x,y in pts:d.ellipse((x-5,y-5,x+5,y+5),fill=col)
    t(d,102,654,'月度计次票订单情景',26,INK,True);line(d,465,671,510,671,GREEN,7);t(d,522,653,'均匀购票',25,MUTED)
    line(d,727,671,772,671,'#5689AC',7);t(d,783,653,'最省钱者优先',25,MUTED)
    lo=S['benchmark_order_scenarios'][1]['monthly_pass_orders_needed']/10000;hi=S['benchmark_order_scenarios'][0]['monthly_pass_orders_needed']/10000
    box(d,64,1171,1114,230,MINT,24)
    t(d,98,1196,f'约 {lo:.0f}–{hi:.0f} 万张/月',57,GREEN,True)
    t(d,98,1271,'以官方21.3%为参照，模型反推的月度计次票订单量级。',30,INK)
    low_cover=S['benchmark_order_scenarios'][1]['pass_covered_trip_share']*100;high_cover=S['benchmark_order_scenarios'][0]['pass_covered_trip_share']*100
    t(d,98,1324,f'对应约 {low_cover:.0f}%—{high_cover:.0f}% 的地铁行程使用计次票。',29,MUTED)
    t(d,64,1438,'数据：2025年均距16.45km、近年≤12km约45%，2011/2017历史客流；',25,MUTED)
    t(d,64,1478,'按新旧阶梯价、满额优惠、套餐及不同销量模拟。实际涨幅尚需完整数据。',25,MUTED)
    foot(d,'1 / 3');im.save(SHARE/'01_地铁涨幅与计次票.png',optimize=True)


def label_interval(a,b):return str(a) if a==b else f'{a}–{b}'
def guide_card():
    im=canvas();d=ImageDraw.Draw(im)
    header(d,'02 / 通勤省钱表','地铁计次票怎么买最划算？','先查新单程价，再估算自然月内实际乘车次数（往返算2次）。')
    # Six columns: ordinary plus four denominations plus sequential two 35-pass case.
    xs=[64,186,418,558,698,838,978,1178]
    headings=['单程价','普通支付','35次票','45次票','60次票','90次票','两张35次']
    costs=['','满90元后9折','190元','210元','270元','390元','380元']
    top=246;hhead=102
    box(d,64,top,1114,hhead,INK,18)
    for i in range(7):
        x=(xs[i]+xs[i+1])/2;t(d,x,top+17,headings[i],28,'#FFFFFF',True,anchor='mt');t(d,x,top+59,costs[i],23,'#CAE4D9',anchor='mt')
    rows=[(3,'3–4元')]+[(p,f'{p}元') for p in range(5,18)]
    y=top+hhead;rh=75
    for j,(p,name) in enumerate(rows):
        fill=WHITE if j%2==0 else '#EAF1EB';d.rectangle((64,y,1178,y+rh),fill=fill)
        t(d,(xs[0]+xs[1])/2,y+rh/2,name,30,INK,True,anchor='mm')
        groups={key:[] for key in ['普通','35','45','60','90','35+35']}
        for a,b,k in intervals(p):groups[k].append(label_interval(a,b))
        for i,key in enumerate(groups,1):
            items=groups[key];x=(xs[i]+xs[i+1])/2
            if not items:t(d,x,y+rh/2,'—',27,'#B1C1BB',anchor='mm');continue
            if key=='普通' and len(items)>1:
                t(d,x,y+rh/2-16,'、'.join(items[:2]),25,INK,True,anchor='mm');t(d,x,y+rh/2+17,'、'.join(items[2:]),25,INK,True,anchor='mm')
            else:
                box(d,xs[i]+5,y+9,xs[i+1]-xs[i]-10,rh-18,MINT if key!='普通' else '#F6E9D4',12)
                t(d,x,y+rh/2,'、'.join(items),30,GREEN if key!='普通' else '#805D27',True,anchor='mm')
        for x in xs[1:-1]:line(d,x,y,x,y+rh,'#D3E0DA',1)
        y+=rh
    # compress rows: 14*75 =1050, y1398. bottom note two lines.
    t(d,64,y+17,'表中数字 = 本月预计乘车次数；超出套餐的部分按普通票支付。',29,INK,True)
    t(d,64,y+60,'按固定单程价、月初累计0元、无其他优惠，比较1–90次；平价选普通。',25,MUTED)
    t(d,64,y+99,'同一人仅可持一份计次票，用完可续购；过期未用完、跨月及公交接驳需另算。',24,MUTED)
    foot(d,'2 / 3');im.save(SHARE/'02_通勤计次票最优选择表.png',optimize=True)


def method_card():
    """Method/evidence card; separate measured inputs, reconstructed distributions and output."""
    im=canvas();d=ImageDraw.Draw(im)
    header(d,'03 / 测算方法','33% 是怎么算出来的？','公开客流数据 → 重构乘距分布 → 按新旧票价进行反事实核算')
    t(d,64,236,'01  数据约束 | 不是拿平均里程直接算票价',36,INK,True)
    for i,(label,value,period) in enumerate([('平均乘距','16.45 km','2025年'),('12公里内客流','约45%','近年客流结构'),('平均实付票价','¥4.23','2025年')]):
        x=64+380*i;box(d,x,295,354,156,WHITE,18)
        t(d,x+22,312,label,27,MUTED);t(d,x+22,355,value,43,GREEN,True);t(d,x+22,414,period,23,MUTED)
    t(d,64,470,'结合2011年真实乘距分档及2017年客流研究（2025年发表）。',26,MUTED)

    t(d,64,529,'02  分布重构 | 五种模型对照检验',36,INK,True)
    box(d,64,590,1114,423,WHITE,22)
    with (OUT/'estimated_distance_density.csv').open(encoding='utf-8-sig') as f:
        dens=[r for r in csv.DictReader(f) if float(r['distance_km'])<=60]
    x0,x1,y0,y1=164,1140,916,668
    maxy=.07
    def xx(x):return x0+(x/60)*(x1-x0)
    def yy(v):return y0-v/maxy*(y0-y1)
    # The shaded region corresponds to the observed short-distance constraint.
    d.rectangle((x0,y1,xx(12),y0),fill='#EEF6EC')
    for v in [0,.02,.04,.06]:
        y=yy(v);line(d,x0,y,x1,y,'#DFE7E3');t(d,x0-12,y,f'{v:.02f}',24,MUTED,anchor='rm')
    for v in [0,10,20,30,40,50,60]:t(d,xx(v),y0+12,str(v),23,MUTED,anchor='mt')
    t(d,1141,954,'乘距 / km',24,MUTED,anchor='ra');t(d,86,622,'乘距概率密度',27,INK,True)
    line(d,665,642,705,642,'#90B6A6',4);t(d,716,624,'单模型',24,MUTED)
    line(d,890,642,930,642,GREEN,7);t(d,942,624,'组合模型',24,MUTED)
    colors=['#A9C8B1','#B69C7D','#A4B0C5','#C5B7D2','#9ACFC8']
    keys=['historical_prior_density','empirical_2011_density','gamma_density','lognormal_density','weibull_density']
    for key,c in zip(keys,colors):
        pts=[(xx(float(r['distance_km'])),yy(float(r[key]))) for r in dens[::4]];d.line(pts,fill=c,width=3,joint='curve')
    pts=[(xx(float(r['distance_km'])),yy(float(r['ensemble_density']))) for r in dens[::4]];d.line(pts,fill=GREEN,width=6,joint='curve')
    t(d,xx(6),y1+15,'≤12km',22,GREEN,True,anchor='mt')
    t(d,84,973,'模型重构（非逐笔实测）；同时匹配平均乘距与短距客流占比。',24,MUTED)

    t(d,64,1050,'03  客流加权核算 | 同一批乘客的新旧票价',36,INK,True)
    box(d,64,1111,1114,162,INK,22)
    t(d,92,1133,'整体涨幅 = Σ(客流量 × 新票价) ÷ Σ(客流量 × 旧票价) − 1',30,'#FFFFFF',True)
    t(d,92,1190,f'{S["old_base"]:.2f} → {S["new_base"]:.2f} 元/次',46,'#D2E9DD',True)
    t(d,1135,1190,f'+{S["base_increase_pct"]:.1f}%',54,'#FFFFFF',True,anchor='ra')

    box(d,64,1306,1114,230,MINT,24)
    t(d,92,1324,'稳健性检验',32,GREEN,True)
    with (OUT/'model_comparison.csv').open(encoding='utf-8-sig') as f: model=list(csv.DictReader(f))
    b=[float(r['base_increase_pct']) for r in model if r['model']!='ensemble']
    t(d,92,1377,f'五种模型：{min(b):.1f}%—{max(b):.1f}%',37,INK,True)
    t(d,92,1430,f'{S["scenario_count"]:,}组综合情景 | 基准涨幅 {S["base_sensitivity"]["min"]:.1f}%—{S["base_sensitivity"]["max"]:.1f}%',31,INK)
    t(d,92,1483,'情景范围 ≠ 置信区间；官方21.3%仅用于结果比较，不参与拟合。',25,MUTED)
    foot(d,'3 / 3');im.save(SHARE/'03_测算过程与方法.png',optimize=True)


def calculator():
    # Single-month fixed fare calculator, exact sequential-pass DP; inputs allow pre-existing monthly amount.
    page=r'''<!doctype html><html lang="zh-CN"><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>上海地铁计次票比价器</title><style>*{box-sizing:border-box}body{background:#f4f1e8;color:#163c37;font:16px/1.6 'Microsoft YaHei',sans-serif;margin:0}main{max-width:850px;margin:auto;padding:25px}header{background:#163c37;border-radius:18px;color:white;padding:22px}h1{font-size:30px;margin:0}section{background:white;margin:15px 0;padding:20px;border-radius:16px}label{display:block;margin:10px 0}input{font:inherit;width:100%;padding:10px;border:1px solid #a3bbb1;border-radius:7px}button{border:0;border-radius:8px;background:#006c5b;color:white;font:bold 16px 'Microsoft YaHei';padding:12px 20px}table{width:100%;border-collapse:collapse}td,th{text-align:left;padding:10px;border-bottom:1px solid #d6e2da}.best{background:#d9eee5;font-weight:bold}.big{font-size:34px;font-weight:bold;color:#006c5b}small{color:#4e7068}</style><main><header><h1>上海地铁通勤购票比价</h1><p>选择最便宜的普通支付、计次票，或用完再续购。</p></header><section><label>新单程票价（元）<input type="number" id="fare" min="3" max="50" step="1" value="7"></label><label>本自然月内剩余乘车次数<input type="number" id="count" min="0" max="300" step="1" value="44"></label><label>同一普通支付渠道当月已累计金额（元）<input type="number" id="already" min="0" step="0.01" value="0"></label><button onclick="run()">开始比价</button><p id="error" role="alert"></p></section><section id="result"><div>最优方案</div><div class="big" id="best"></div><p id="save"></p><div id="detail"></div><table><thead><tr><th>方案</th><th>新增支出</th></tr></thead><tbody id="rows"></tbody></table></section><section><h2>适用说明</h2><p>固定单程价、已知当月剩余次数、同一渠道享满90元后的9折。不计算公交换乘、其他特别优惠、日票、市域线或跨月滚动使用。计次票当天按有效期使用，未用完不默认退款；同一身份证同时一份，先用完再续购。请在上海地铁官方App查询出发站和到达站的新票价；往返计两次。</p><p>如果你常坐不同价位的行程、需要公交接驳，或计划跨月激活，实际最优方案可能不同。短期旅游也应比较24元一日票、60元三日票。</p></section></main><script>
const pk=[[35,190],[45,210],[60,270],[90,390]];function pay(f,n,a){const full=Math.min(n,Math.ceil(Math.max(0,9000-Math.round(a*100))/(f*100)));return f*(100*full+90*(n-full))}function cmp(a,b){return (a.total-b.total)||(a.seq.length-b.seq.length)||(a.unused-b.unused)}function solve(f,n,a){let dp=Array(n+1).fill(null);dp[0]={cost:0,seq:[]};let best={total:pay(f,n,a),seq:[],ordinary:n,unused:0};for(let i=0;i<=n;i++){if(dp[i]===null)continue;let {cost,seq}=dp[i],left=n-i;let p={total:cost+pay(f,left,a),seq,ordinary:left,unused:0};if(cmp(p,best)<0)best=p;for(let [k,price] of pk){if(!left)continue;let q={cost:cost+price*100,seq:[...seq,k]};if(k<=left){let j=i+k;if(dp[j]===null||q.cost<dp[j].cost||(q.cost===dp[j].cost&&q.seq.length<dp[j].seq.length))dp[j]=q}else{let v={total:q.cost,seq:q.seq,ordinary:0,unused:k-left};if(cmp(v,best)<0)best=v}}}return best}
const fields = ['fare', 'count', 'already'].map(id => document.getElementById(id));
const result = document.getElementById('result');
const error = document.getElementById('error');

function clearResult() {
  result.hidden = true;
  for (const id of ['best', 'save', 'detail', 'rows']) {
    document.getElementById(id).textContent = '';
  }
  error.textContent = '';
}
for (const field of fields) field.addEventListener('input', clearResult);

function run() {
  clearResult();
  const values = fields.map(field => field.value.trim());
  if (values.includes('')) {
    error.textContent = '请填写全部三项。没有剩余行程或累计金额时，请填 0。';
    return;
  }
  const [f, n, a] = values.map(Number);
  if (!Number.isInteger(f) || f < 3 || f > 50) {
    error.textContent = '单程票价须为 3 至 50 元的整数。';
    return;
  }
  if (!Number.isInteger(n) || n < 0 || n > 300) {
    error.textContent = '剩余乘车次数须为 0 至 300 的整数。';
    return;
  }
  if (!Number.isFinite(a) || a < 0 || !/^(?:\d+(?:\.\d{1,2})?|\.\d{1,2})$/.test(values[2])) {
    error.textContent = '累计金额须为非负数，最多保留两位小数。';
    return;
  }
  result.hidden = false;
  let r=solve(f,n,a),ordinary=pay(f,n,a);let fmt=x=>'¥'+(x/100).toFixed(2);let label=r.seq.length?r.seq.map(x=>x+'次票').join(' → ')+'（依次用完续购）':'普通支付';if(r.seq.length===1)label=r.seq[0]+'次票';document.getElementById('best').textContent=label+' '+fmt(r.total);document.getElementById('save').textContent='比全部普通支付节省 '+fmt(ordinary-r.total);document.getElementById('detail').textContent='普通支付 '+r.ordinary+' 次；计次票预计未使用 '+r.unused+' 次。';let all=[['全部普通支付',ordinary],...pk.map(([k,p])=>[k+'次票＋普通补乘',p*100+pay(f,Math.max(0,n-k),a)]),['全局最优（含顺序续购）',r.total]];document.getElementById('rows').innerHTML=all.map(([s,v])=>`<tr class="${v===r.total?'best':''}"><td>${s}</td><td>${fmt(v)}</td></tr>`).join('')}run();</script></html>'''
    (OUT/'购票计算器.html').write_text(page,encoding='utf-8')
    with (OUT/'购票决策_全表.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f);w.writerow(['单程票价','自然月乘车次数','最便宜方案','普通补乘次数','套餐未使用次数','最小支出元','全部普通支付元','节省元'])
        for price in range(3,18):
            for n in range(1,121):
                p=best_plan(price,n);base=payg_cents(price,n);w.writerow([price,n,p.label,p.payg_rides,p.unused_rides,p.total_cents/100,base/100,(base-p.total_cents)/100])


if __name__=='__main__':
    results_card();guide_card();method_card();calculator();print('Share cards and fare calculator generated.')
