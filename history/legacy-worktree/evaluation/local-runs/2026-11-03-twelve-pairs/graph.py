import json
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
data=json.loads(Path('metrics.json').read_text())
fig,axes=plt.subplots(1,2,figsize=(9,4))
for ax,metric,title,ylabel in zip(axes,['pairs','p95_ms'],['Implementation and test in first two','Warm p95 lookup time'],['Questions with both required lines','Milliseconds']):
    for j,arm in enumerate(['old','new']):
        v=[data[k][arm][metric] for k in ['broad','stress']]
        bars=ax.bar([x+(j-.5)*.34 for x in [0,1]],v,width=.32,color=['#64748b','#008578'][j],label=['Previous','Updated'][j])
        ax.bar_label(bars,labels=[str(x) if metric=='pairs' else f'{x:.1f}' for x in v],padding=3)
    ax.set_xticks([0,1],['Whole repo\n26 questions','Earlier stress set\n32 questions'])
    ax.set_title(title,fontsize=12);ax.set_ylabel(ylabel);ax.set_ylim(0,ax.get_ylim()[1]*1.2)
    ax.spines[['top','right']].set_visible(False)
fig.legend(*axes[0].get_legend_handles_labels(),loc='upper center',bbox_to_anchor=(.5,.93),ncol=2,frameon=False)
fig.suptitle('Nexa_Code on the two frozen local evaluations',weight='bold')
fig.tight_layout(rect=(0,0,1,.82));fig.savefig('comparison.png',dpi=160,bbox_inches='tight')
