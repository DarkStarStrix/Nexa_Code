from pathlib import Path
import json
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
stats=json.loads(Path('metrics.json').read_text())['broad']
fig,axes=plt.subplots(1,2,figsize=(8,3.6))
for ax,key,title,unit,top in zip(axes,['pairs','p95_ms'],['Required lines in first two excerpts','Warm lookup p95'],['Questions out of 26','Milliseconds'],[26,220]):
    values=[stats[arm][key] for arm in ['old','new']]
    bars=ax.bar(['Previous','Updated'],values,color=['#64748b','#008578'],width=.55)
    ax.bar_label(bars,labels=[f'{v:.0f}' for v in values],padding=3)
    ax.set(ylim=(0,top),ylabel=unit,title=title)
    ax.spines[['top','right']].set_visible(False)
fig.suptitle('Nexa_Code on the frozen whole-repository questions',fontweight='bold')
fig.tight_layout()
fig.savefig('comparison.png',dpi=160,bbox_inches='tight')
