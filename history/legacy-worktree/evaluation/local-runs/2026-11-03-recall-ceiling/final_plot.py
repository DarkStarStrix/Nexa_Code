import json
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Patch
s=json.loads(Path('outcome.json').read_text())
fig,axes=plt.subplots(1,3,figsize=(14.4,4.65))
previous,current='#64748b','#008578'
def bars(ax,xlabels,old,new,fmt,limit,title,ylabel):
    for j,vals,color in [(0,old,previous),(1,new,current)]:
        b=ax.bar([i+(j-.5)*.36 for i in range(len(vals))],vals,width=.34,color=color,zorder=2)
        ax.bar_label(b,labels=[format(v,fmt) for v in vals],padding=3,fontsize=10)
    ax.set_xticks(range(len(xlabels)),xlabels)
    ax.set_ylim(0,limit);ax.set_ylabel(ylabel);ax.set_title(title,fontsize=12,fontweight='bold')
    ax.grid(axis='y',alpha=.16,zorder=0);ax.spines[['top','right']].set_visible(False)
c=s['candidate_recall'];f=s['frozen'];h=s['held_back']
keys=['lexical12','routed12','cited2']
bars(axes[0],['Lexical\n12','Routed\n≤12','Returned\nfirst 2'],[c['old'][k] for k in keys],[c['new'][k] for k in keys],'d',31,'Where the required lines appear','Questions out of 26')
bars(axes[1],['Whole repo','Earlier stress'],[f[k]['old']['p95_ms'] for k in ['broad','stress']],[f[k]['new']['p95_ms'] for k in ['broad','stress']],'.1f',185,'Warm p95 lookup time','Milliseconds')
bars(axes[2],['New wordings\n(13)','New families\n(3)'],[h['old'][k]['pairs'] for k in ['positive','fresh']],[h['new'][k]['pairs'] for k in ['positive','fresh']],'d',14,'Held-back implementation + test','Questions with both required lines')
fig.suptitle('Nexa_Code retrieval at the pinned whole-repository snapshot',fontsize=17,fontweight='bold',y=.98)
fig.legend(handles=[Patch(color=previous,label='Previous version'),Patch(color=current,label='Updated version')],loc='upper center',bbox_to_anchor=(.5,.92),ncol=2,frameon=False)
fig.subplots_adjust(left=.055,right=.985,top=.76,bottom=.23,wspace=.33)
fig.text(.055,.04,'Nexa_Compute 0671b821 · 2,859 eligible files. Frozen accuracy uses distinct questions. Latencies use three measured rounds after warm-up.\nEntry-pool scoring caps each passage at twelve lines. Held-back questions use the same repo and were not an independent external evaluation.',fontsize=9,color='#475569')
fig.savefig('recall-and-latency.png',dpi=170,bbox_inches='tight')
