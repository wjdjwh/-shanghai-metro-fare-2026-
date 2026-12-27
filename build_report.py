"""Build a local HTML analysis page and an Excel workbook from estimate.py outputs."""
import csv
import html
import json
from pathlib import Path

from openpyxl import Workbook
from openpyxl.chart import BarChart, ScatterChart, Series, Reference
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo

ROOT = Path(__file__).resolve().parent
OUT = ROOT/'output'
S=json.loads((OUT/'summary.json').read_text(encoding='utf-8'))


def read(name):
    with (OUT/(name+'.csv')).open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))


models=read('model_comparison')
bands=read('distance_bands')
sales=read('sales_sensitivity')
scenarios=read('sensitivity')
distance_scenarios=read('distance_sensitivity')
adoption=read('adoption_sensitivity')
benchmark=read('benchmark_order_scenarios')
nonparam=read('assumption_free_bounds')
BLUE='173C56'
TEAL='197B80'
PAPER='EDF5F7'


def to_value(v):
    try:
        return float(v)
    except (ValueError,TypeError):
        return v


wb=Workbook()
ws=wb.active
ws.title='核心结论'
ws.append(['上海地铁票价调整独立测算','2025年客流基准；2026年12月2日'])
ws.append(['核心指标','结果','单位','口径'])
for row in [
    ['原基准平均票价',S['old_base'],'元/行程','组合乘距模型'],
    ['新基准平均票价',S['new_base'],'元/行程','按12月1日规则重算'],
    ['基准票价总体涨幅',S['base_increase_pct']/100,'百分比','客流加权总支出比，未计优惠'],
    ['基准涨幅敏感性下限',S['base_sensitivity']['min']/100,'百分比','模型情景，非置信区间'],
    ['基准涨幅敏感性上限',S['base_sensitivity']['max']/100,'百分比','模型情景，非置信区间'],
    ['原实际平均票价',S['old_paid'],'元/行程','2025年公开实际值'],
    ['新普通支付均价',S['new_paid_no_pass'],'元/行程','满额及其他优惠，不买计次票'],
    ['计次票订单情景',S['monthly_pass_orders_scenario'],'张/月','截至11月28日披露10万+，取10万情景'],
    ['新净支出均价',S['new_paid'],'元/行程','10万张/月；均匀购票倾向'],
    ['优惠后净支出涨幅',S['net_increase_pct']/100,'百分比','仅在10万张/月情景成立'],
    ['高节省者优先购票涨幅',S['net_at_known_sales_high_savings_first']/100,'百分比','相同销量，选择效应情景'],
    ['年化新增支出',S['annual_extra_yi_yuan'],'亿元','固定2025客流及每月10万张，非实测'],
    ['估计年进站行程',S['annual_entries'],'人次','562万/日×365'],
    ['基准价上涨行程占比',S['share_base_rise'],'百分比','未计优惠'],
    ['基准价涨幅≥30%行程占比',S['share_base_rise_ge30pct'],'百分比','未计优惠'],
    ['基准价涨幅≥40%行程占比',S['share_base_rise_ge40pct'],'百分比','未计优惠'],
    ['计次票覆盖行程占比',S['pass_covered_trip_share'],'百分比','10万张/月情景'],
    ['敏感性测算组数',S['scenario_count'],'组','不使用官方新票价整体涨幅']]:
    ws.append(row)
for r in range(3,ws.max_row+1):
    ws.cell(r,2).number_format='0.00%' if ws.cell(r,3).value=='百分比' else '#,##0.00'
ws.column_dimensions['A'].width=34
ws.column_dimensions['B'].width=23
ws.column_dimensions['C'].width=17
ws.column_dimensions['D'].width=56
ws.freeze_panes='A3'

def add_rows(title,rows,fields,labels,numfmt=None):
    s=wb.create_sheet(title)
    s.append(labels)
    for row in rows:
        s.append([to_value(row.get(k,'')) for k in fields])
    s.freeze_panes='A2'
    for i,label in enumerate(labels,1):
        s.column_dimensions[get_column_letter(i)].width=max(13,min(36,len(label)*2+5))
        if numfmt and fields[i-1] in numfmt:
            for r in range(2,s.max_row+1):
                s.cell(r,i).number_format=numfmt[fields[i-1]]
        else:
            for r in range(2,s.max_row+1):
                if isinstance(s.cell(r,i).value,float): s.cell(r,i).number_format='0.0000'
    s.auto_filter.ref=s.dimensions
    return s

band_rows=[{'range':f"{r['distance_from_km']}–{r['distance_to_km']}",**r} for r in bands]
b=add_rows('乘距分档',band_rows,['range','trip_share','est_annual_trips','old_base','new_base','base_increase_pct','old_paid_estimate','new_paid_estimate','annual_extra_yi_yuan'],['乘距区间(km)','模型客流占比','年化进站行程','旧基准(元)','新基准(元)','基准涨幅(%)','旧实付估计(元)','新实付估计(元)','新增年支出(亿元)'],{'trip_share':'0.00%','est_annual_trips':'#,##0','base_increase_pct':'0.00','old_paid_estimate':'0.00','new_paid_estimate':'0.00','annual_extra_yi_yuan':'0.00'})
c=BarChart(); c.title='主要乘距区间客流分布（模型估计）'; c.y_axis.title='行程占比'; c.x_axis.title='公里区间'; c.height=10;c.width=24
c.add_data(Reference(b,min_col=2,min_row=1,max_row=min(16,b.max_row)),titles_from_data=True);c.set_categories(Reference(b,min_col=1,min_row=2,max_row=min(16,b.max_row)));c.legend=None;b.add_chart(c,'K2')
sale_fields=['sales_target','monthly_pass_orders_scenario','new_paid','net_increase_pct','high_savings_first_net_increase_pct','pass_covered_trip_share','annual_extra_yi_yuan']
t=add_rows('计次票销量敏感性',sales,sale_fields,['假定月订单数','模型可售订单数','新净均价(元)','均匀购票涨幅(%)','最高节省者优先(%)','套票覆盖行程比例','年化增加(亿元)'],{'sales_target':'#,##0','monthly_pass_orders_scenario':'#,##0','pass_covered_trip_share':'0.00%'})
l=ScatterChart();l.title='计次票销量与净支出涨幅';l.x_axis.title='订单/月';l.y_axis.title='涨幅(%)';l.height=10;l.width=24;l.style=13
xref=Reference(t,min_col=1,min_row=2,max_row=t.max_row)
for col in (4,5):
    series=Series(Reference(t,min_col=col,min_row=1,max_row=t.max_row),xref,title_from_data=True)
    series.marker.symbol='circle';series.marker.size=5;l.series.append(series)
t.add_chart(l,'I2')
add_rows('模型比较',models,['model','mean_distance_km','share_le12','old_base','new_base','base_increase_pct','new_paid','net_increase_pct','annual_extra_yi_yuan'],['乘距模型','平均乘距(km)','12km内份额','旧基准均价','新基准均价','基准涨幅(%)','情景实付均价','情景涨幅(%)','年化新增(亿元)'],{'share_le12':'0.00%'})
add_rows('全部情景',scenarios,['model','mean_target','share_le12_target','frequency_case','sales_target','other_discount_retention','base_increase_pct','net_increase_pct','new_paid','annual_extra_yi_yuan'],['乘距模型','均距(km)','12km内份额','频次情景','订单目标(张/月)','其他优惠保留比例','基准涨幅(%)','净支出涨幅(%)','新实付均价','年化新增(亿元)'],{'share_le12_target':'0.00%','other_discount_retention':'0.00%','sales_target':'#,##0'})
add_rows('基准票价敏感性',distance_scenarios,['model','mean_target','share_le12_target','old_base','new_base','base_increase_pct'],['乘距模型','平均乘距(km)','12km内份额','旧基准均价','新基准均价','基准涨幅(%)'],{'share_le12_target':'0.00%'})
add_rows('购票意愿补充情景',adoption,['adoption','monthly_pass_orders_scenario','net_increase_pct','new_paid','annual_extra_yi_yuan'],['划算乘客购买比例','对应订单/月','净涨幅(%)','新均价(元)','年化新增(亿元)'],{'adoption':'0.00%','monthly_pass_orders_scenario':'#,##0'})
add_rows('21.3%对照反推',benchmark,['selection','benchmark_pct','monthly_pass_orders_needed','pass_covered_trip_share','net_increase_pct'],['购买者选择情景','比较基准(%)','模型反推月订单数','套票覆盖行程比例','情景净涨幅(%)'],{'monthly_pass_orders_needed':'#,##0','pass_covered_trip_share':'0.00%'})
add_rows('非参数理论界限',nonparam,['distance_max_km','min_pct','max_pct'],['最大乘距假设(km)','理论下界(%)','理论上界(%)'])
with (ROOT/'data'/'sources.csv').open(encoding='utf-8-sig',newline='') as f: source_rows=list(csv.DictReader(f))
src=add_rows('数据来源',source_rows,list(source_rows[0]),list(source_rows[0]))
src.column_dimensions['E'].width=65;src.column_dimensions['F'].width=42;src.column_dimensions['B'].width=35;src.column_dimensions['C'].width=50;src.column_dimensions['D'].width=36
for r in range(2,src.max_row+1):
    src.cell(r,5).hyperlink=src.cell(r,5).value;src.cell(r,5).font=Font(color='0563C1',underline='single')

for sheet in wb:
    if sheet is ws:
        sheet.merge_cells('A1:D1');sheet['A1'].value='上海地铁票价调整独立测算 | 2025年客流基准'
        headers=[1,2]
    else: headers=[1]
    for row in sheet.iter_rows():
        for cell in row:
            cell.alignment=Alignment(vertical='center',wrap_text=True)
            if cell.row in headers:
                cell.fill=PatternFill('solid',fgColor=BLUE);cell.font=Font(bold=True,color='FFFFFF');
            elif cell.row%2==0: cell.fill=PatternFill('solid',fgColor=PAPER)
        sheet.row_dimensions[row[0].row].height=25
    sheet.sheet_view.showGridLines=False
    if sheet is ws:
        for r in (5,12):
            for cell in sheet[r]:cell.fill=PatternFill('solid',fgColor='C7E9E7');cell.font=Font(bold=True,color=BLUE)
wb.save(OUT/'上海地铁票价独立测算.xlsx')

def esc(x):return html.escape(str(x))
def num(x,n=2):return f'{float(x):,.{n}f}'

band_html=''.join(f"<tr><td>{esc(r['range'])}</td><td><span class='bar' style='--w:{float(r['trip_share'])*400:.1f}%'></span>{float(r['trip_share']):.2%}</td><td>{num(r['old_base'],0)}</td><td>{num(r['new_base'],0)}</td><td>{num(r['base_increase_pct'],1)}%</td><td>{num(r['annual_extra_yi_yuan'])}</td></tr>" for r in band_rows if float(r['trip_share'])>=0.0005)
model_html=''.join(f"<tr><td>{esc(r['model'])}</td><td>{num(r['old_base'])}</td><td>{num(r['new_base'])}</td><td>{num(r['base_increase_pct'])}%</td><td>{num(r['net_increase_pct'])}%</td></tr>" for r in models)
options=''.join(f'<option value="{i}" {"selected" if i==1 else ""}>{int(float(r["sales_target"]))/10000:g}万张/月</option>' for i,r in enumerate(sales))
source_html=''.join(f'<li><a href="{esc(r["出处"])}">{esc(r["id"])} · {esc(r["指标"])}</a> — {esc(r["值"])}，{esc(r["样本期"])}</li>' for r in source_rows)
sales_js=json.dumps([{k:float(r[k]) for k in sale_fields} for r in sales],ensure_ascii=False)
page=f'''<!DOCTYPE html><html lang="zh-CN"><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>上海地铁票价调整独立测算</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;background:#edf3f6;color:#173c56;font:16px/1.65 "Microsoft YaHei",sans-serif}}main{{max-width:1100px;margin:auto;padding:38px 24px}}header{{padding:32px;background:#173c56;color:white;border-radius:16px}}h1{{margin:0;font-size:32px}}h2{{font-size:22px;margin:0 0 14px}}header p{{margin:8px 0 0;color:#d1e7ee}}.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:14px;margin:20px 0}}.card,section{{background:white;border-radius:14px;padding:20px;box-shadow:0 2px 9px #173c5610}}.big{{font-size:37px;font-weight:750;color:#197b80}}.small{{font-size:13px;color:#607e8b}}section{{margin:16px 0}}table{{border-collapse:collapse;width:100%;font-size:14px}}th{{background:#173c56;color:white;text-align:left;position:sticky;top:0}}td,th{{padding:9px;border-bottom:1px solid #dfe9ed}}tr:nth-child(even){{background:#f3f8f9}}.bar{{display:inline-block;width:var(--w);height:8px;min-width:1px;background:#69b5b8;vertical-align:middle;margin-right:8px;border-radius:2px}}.note{{background:#e7f3f2;border-left:4px solid #197b80;padding:12px}}select{{font:inherit;padding:8px;border:1px solid #88b3b8;border-radius:8px;background:#fff}}a{{color:#126d81}}.scroll{{overflow:auto}}svg{{width:100%;height:auto}}.muted{{color:#607e8b}}
</style><main><header><h1>上海地铁票价调整 · 独立测算</h1><p>2025年客流反事实模拟｜2026年12月2日｜仅使用历史统计、公开规则与已披露订单量</p></header>
<div class="grid"><div class="card"><div>基准票价涨幅</div><div class="big">{S['base_increase_pct']:.1f}%</div><div class="small">新旧票价同一行程加权比较</div></div><div class="card"><div>已知销量情景的净涨幅</div><div class="big">{S['net_increase_pct']:.1f}%</div><div class="small">按10万张/月；非最终首月销量</div></div><div class="card"><div>每次净支出增加</div><div class="big">¥{S['net_increase_yuan']:.2f}</div><div class="small">旧4.23元 → 新{S['new_paid']:.2f}元</div></div><div class="card"><div>年化支出增加</div><div class="big">{S['annual_extra_yi_yuan']:.1f}亿</div><div class="small">同一客流与销量情景维持一年</div></div></div>
<section><h2>计次票销量改变实际涨幅</h2><p>11月28日前已累计售出超过10万张，45次票占八成以上。以下可选择不同月销量规模。订单按月稳定并由对应乘客使用，非未来实际销量预测。</p><label for="sel">每月订单情景： </label><select id="sel" onchange="update()">{options}</select><div class="grid"><div class="card"><div>普通分配净涨幅</div><div class="big" id="pct"></div></div><div class="card"><div>最高节省者优先购票</div><div class="big" id="priority"></div></div><div class="card"><div>实付均价</div><div class="big" id="fare"></div></div><div class="card"><div>年化新增支出</div><div class="big" id="cost"></div></div></div><svg viewBox="0 0 800 260" id="chart" aria-label="计次票销量与涨幅"></svg><p class="note">按已披露10万张规模，两种购买者选择情景给出{S["net_at_known_sales_high_savings_first"]:.1f}%—{S["net_increase_pct"]:.1f}%；销量后续增长会改变结果。</p></section>
<section><h2>新旧基准票价与乘距分布</h2><p>估计行程客流按票价边界拆分。组合分布准确匹配平均16.45公里及12公里内45%的约束，属于统计重构，并非公布的原始乘车记录。</p><div class="scroll"><table><thead><tr><th>乘距(km)</th><th>估计客流占比</th><th>旧(元)</th><th>新(元)</th><th>基准涨幅</th><th>净新增/年(亿元)</th></tr></thead><tbody>{band_html}</tbody></table></div></section>
<section><h2>如何接近官方21.3%？</h2><p>整体模型先独立估计，再以官方21.3%做对照。固定当前模型参数，按节省最多者优先购票，约需{S["benchmark_order_scenarios"][1]["monthly_pass_orders_needed"]/10000:.1f}万张/月；按套餐内均匀购票倾向约需{S["benchmark_order_scenarios"][0]["monthly_pass_orders_needed"]/10000:.1f}万张/月。它们是模型反推情景，不是官方销量数据。</p></section><section><h2>模型比较</h2><div class="scroll"><table><tr><th>分布模型</th><th>旧均价</th><th>新均价</th><th>基准涨幅</th><th>情景净涨幅</th></tr>{model_html}</table></div><p>{S["scenario_count"]}组情景检验：基准涨幅{S["base_sensitivity"]["min"]:.2f}%—{S["base_sensitivity"]["max"]:.2f}%，固定10万张订单的净涨幅对乘距及频次模型的敏感性约{S["net_sensitivity_known_sales"]["min"]:.1f}%—{S["net_sensitivity_known_sales"]["max"]:.1f}%。均为情景范围，不是统计置信区间。</p></section>
<section><h2>来源与方法</h2><ul>{source_html}</ul><p>方法详见项目 README.md：组合距离分布、按真实阶梯规则计价、按月计次和满额优惠模拟、旧实际均价校准，并保留未观察优惠与其他差异的余额。所有图表均由同一套 Python 计算结果生成。<br><a href="购票计算器.html">打开个人购票计算器：普通支付与四档计次票逐项比价</a>。</p></section></main>
<script>const rows={sales_js};function update(){{const i=+document.getElementById('sel').value,r=rows[i];document.getElementById('pct').textContent=r.net_increase_pct.toFixed(1)+'%';document.getElementById('priority').textContent=r.high_savings_first_net_increase_pct.toFixed(1)+'%';document.getElementById('fare').textContent='¥'+r.new_paid.toFixed(2);document.getElementById('cost').textContent=r.annual_extra_yi_yuan.toFixed(1)+'亿';const x=a=>58+a/1000000*700,y=a=>220-(a-10)/25*185;let g='';for(let p=10;p<=35;p+=5)g+=`<line x1="58" x2="758" y1="${{y(p)}}" y2="${{y(p)}}" stroke="#dce7ec"/><text x="48" y="${{y(p)+5}}" text-anchor="end" font-size="13" fill="#607e8b">${{p}}%</text>`;for(let q=0;q<=100;q+=20)g+=`<text x="${{x(q*10000)}}" y="244" text-anchor="middle" font-size="13" fill="#607e8b">${{q}}万</text>`;for(const [key,color] of [['net_increase_pct','#197b80'],['high_savings_first_net_increase_pct','#df9561']])g+=`<polyline points="${{rows.map(v=>`${{x(v.sales_target)}},${{y(v[key])}}`).join(' ')}}" stroke="${{color}}" fill="none" stroke-width="3"/>`;g+=`<circle cx="${{x(r.sales_target)}}" cy="${{y(r.net_increase_pct)}}" r="7" fill="#197b80"/>`;document.getElementById('chart').innerHTML=g}}update();</script></html>'''
(OUT/'上海地铁票价分析.html').write_text(page,encoding='utf-8')
print('Workbook and HTML report generated.')
