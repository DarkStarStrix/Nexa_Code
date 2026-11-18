from pathlib import Path
import json
import matplotlib.pyplot as plt
import numpy as np
p=Path(__file__).resolve().parent
rows=json.loads((p/'metrics.json').read_text());fresh=json.loads((p/'acceptance-v2-summary.json').read_text())
old='#63758e';new='#00867b';ink='#18364c';amber='#ad6817'
plt.rcParams.update({'font.size':11,'axes.titlesize':13,'axes.titleweight':'bold','axes.spines.top':False,'axes.spines.right':False,'font.family':'DejaVu Sans'})
fig,axs=plt.subplots(2,2,figsize=(13,8.8));fig.subplots_adjust(top=.84,bottom=.12,hspace=.55,wspace=.29)
fig.suptitle('Nexa_Code: frozen target met; real-repo qualification still fails',x=.06,y=.97,ha='left',fontsize=19,fontweight='bold',color=ink)
fig.text(.06,.915,'One pinned Nexa_Compute revision. Earlier cases and fresh tests are reported separately.',color=ink)
a=axs[0,0];x=np.arange(3);w=.34
for shift,arm,col,label in [(-w/2,'baseline',old,'Before this change'),(w/2,'candidate',new,'After this change')]:
 vals=[r[arm]['p95_ms'] for r in rows];bars=a.bar(x+shift,vals,w,color=col,label=label);a.bar_label(bars,fmt='%.1f',padding=3,fontsize=10)
a.set_title('Paired warm p95 at scale');a.set_ylabel('Milliseconds (workflow, no stdio)');a.set_xticks(x,['545K lines','1M lines','2M lines']);a.set_ylim(0,340);a.legend(frameon=False,fontsize=9)
a.text(.02,.95,'23/23 pairs retained at every size',transform=a.transAxes,va='top',fontsize=10)
a=axs[0,1];bars=a.bar(['Before','After'],[1,4],color=[old,new],width=.52);a.bar_label(bars,labels=['1/5','4/5'],padding=4);a.set_ylim(0,5.7);a.set_yticks(range(6));a.set_ylabel('Complete implementation + test pairs');a.set_title('Exposed real-repo set v1');a.text(.5,.93,'Used for tuning; not qualification',transform=a.transAxes,ha='center',color=amber,fontsize=10)
a=axs[1,0];bars=a.bar(['Nexa_Code','Seeded Git'],[3,0],color=[new,old],width=.52);a.bar_label(bars,labels=['3/5','0/5'],padding=4);a.axhline(4,color=amber,linestyle='--',lw=1.4,label='Qualification: at least 4/5');a.set_ylim(0,5.7);a.set_yticks(range(6));a.set_ylabel('Complete implementation + test pairs');a.set_title('Fresh real-repo set v2');a.legend(loc='upper left',frameon=False,fontsize=9)
a=axs[1,1];bars=a.bar(['Nexa_Code','Seeded Git'],[1,2],color=[new,old],width=.52);a.bar_label(bars,labels=['1/2','2/2'],padding=4);a.set_ylim(0,2.6);a.set_yticks([0,1,2]);a.set_ylabel('Controls returning zero excerpts');a.set_title('Fresh v2 negative controls');a.text(.5,.9,'Cache TTL-reset claim did not abstain',transform=a.transAxes,ha='center',color=amber,fontsize=10)
for a in axs.flat:a.set_axisbelow(True);a.yaxis.grid(True,alpha=.18)
m=fresh['arms']['mcp'];g=fresh['arms']['git']
fig.text(.06,.055,f'Fresh v2 MCP p95: {m["p95_ms"]:.1f} ms; seeded Git: {g["p95_ms"]:.1f} ms. Three measured repeats; zero errors or unstable answers.\nScale timing: 81 warm calls per arm and size. 1M/2M add synthetic distractors. Git uses a frozen literal and two excerpts.',fontsize=10,color=ink)
fig.savefig(p/'quality-and-latency.png',dpi=170,facecolor='white')
