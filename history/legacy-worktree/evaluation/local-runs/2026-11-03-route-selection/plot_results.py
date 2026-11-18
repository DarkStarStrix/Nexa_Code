from pathlib import Path
import json,os
os.environ.setdefault('MPLCONFIGDIR','/private/tmp/nexa-route-selection-x8i99sj6/matplotlib')
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
p=Path(__file__).resolve().parent
m=json.loads((p/'publication/metrics.json').read_text())
labels=['Exposed workflows\n16 positive tasks','Independent qualification\n8 positive tasks','V2 after diagnosis\n8 exposed positive tasks']
before=[m['baseline-workflows']['mcp'],m['baseline-acceptance']['mcp'],m['candidate-acceptance']['mcp']]
after=[m['candidate-workflows']['mcp'],m['candidate-acceptance']['mcp'],m['candidate-v2-exposed']['mcp']]
counts=[16,8,8];x=np.arange(3);w=.31
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':11,'axes.spines.top':False,'axes.spines.right':False})
fig,axs=plt.subplots(1,2,figsize=(14.5,7.3));fig.subplots_adjust(left=.07,right=.97,top=.74,bottom=.24,wspace=.22)
old='#64748b';new='#00877c';ink='#19364d'
fig.suptitle('Nexa_Code on real repository workflows',x=.07,y=.97,ha='left',fontsize=25,fontweight='bold',color=ink)
fig.text(.07,.89,'544,677 eligible lines • 2,859 files • pinned remote main 0671b821283e',color='#4a6071',fontsize=13)
for ax in axs:
 ax.set_xticks(x,labels,fontsize=10);ax.set_axisbelow(True);ax.grid(axis='y',alpha=.25);ax.tick_params(axis='x',length=0,pad=12)
for k,offset,color,name in [(before,-w/2,old,'Before this change'),(after,w/2,new,'After this change')]:
 vals=[s['complete']/n*100 for s,n in zip(k,counts)]
 bars=axs[0].bar(x+offset,vals,w,color=color,label=name)
 for b,s,n in zip(bars,k,counts):axs[0].text(b.get_x()+b.get_width()/2,b.get_height()+3,f"{s['complete']}/{n}",ha='center',fontweight='bold',color=color)
 vals=[s['p95_ms'] for s in k];bars=axs[1].bar(x+offset,vals,w,color=color)
 for b,v in zip(bars,vals):axs[1].text(b.get_x()+b.get_width()/2,b.get_height()+3,f'{v:.1f}',ha='center',fontweight='bold',color=color)
axs[0].axhline(80,color='#a06e24',ls='--',lw=1.3);axs[0].text(-.46,82,'Independent acceptance floor: 80% + all controls',fontsize=9,color='#815619')
axs[0].set_ylim(0,105);axs[0].set_ylabel('Complete implementation + test pairs (%)');axs[0].set_title('Evidence coverage — higher is better',loc='left',pad=15,fontweight='bold')
axs[1].set_ylim(0,190);axs[1].set_ylabel('Warm MCP round-trip p95 (ms)');axs[1].set_title('Latency — lower is better',loc='left',pad=15,fontweight='bold')
fig.legend(*axs[0].get_legend_handles_labels(),loc='upper right',bbox_to_anchor=(.97,.855),ncol=2,frameon=False)
fig.text(.07,.095,'Independent qualification failed: 2/8 pairs and 2/3 controls. The later 3/8 and 3/3 are development results.',fontsize=11,fontweight='bold',color=ink)
fig.text(.07,.05,'One local tool call per workflow; 3 measured repeats after warm-up. 57 timed calls per V1 arm; 33 per V2 arm.\nFrozen Git anchors and exact excerpt checks. Small local replay; no confidence interval or runtime-correctness claim.',fontsize=10,color='#4a6071')
for ext in ['png','pdf']:fig.savefig(p/f'publication/real-workflows-route-selection.{ext}',dpi=160,facecolor='white')
print('Saved PNG and PDF')
