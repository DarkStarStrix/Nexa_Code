import json
from pathlib import Path
import numpy as np
import matplotlib.pyplot as plt
d=Path(__file__).parent
data=json.load(open(d/'scale-summary.json'))
fig,axs=plt.subplots(1,2,figsize=(10,4.6),layout='constrained')
for ax,key,title,unit in zip(axs,['pairs','p95'],['Implementation and test in first two excerpts','Warm p95 query time'],['Questions out of 23','Milliseconds']):
 for i,(arm,label,color) in enumerate([('old','0.2.1','#64748b'),('new','0.2.2','#007c75')]):
  vals=[r[key] for r in data if r['arm']==arm];bars=ax.bar(np.arange(3)+(i-.5)*.34,vals,.32,color=color,label=label)
  ax.bar_label(bars,fmt='%.0f',padding=3)
 ax.set_xticks(range(3),['545K\n2,859 files','1M\n5,718 files','2M\n11,436 files'])
 ax.set(title=title,ylabel=unit,xlabel='Eligible lines of code');ax.spines[['top','right']].set_visible(False);ax.margins(y=.17)
axs[0].legend(loc='lower left');fig.suptitle('Nexa_Code retrieval on Nexa_Compute at three scales')
fig.savefig(d/'quality-scale.png',dpi=160)
