from pathlib import Path
import json
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
p=Path(__file__).resolve().parent
m=json.loads((p/'metrics.json').read_text());b=m['baseline']['mcp'];a=m['candidate']['mcp'];g=m['candidate']['git']
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':11,'axes.spines.top':False,'axes.spines.right':False})
fig,axes=plt.subplots(1,2,figsize=(13.8,6),gridspec_kw={'width_ratios':[1.5,1]});fig.subplots_adjust(top=.76,bottom=.27,wspace=.25)
fig.suptitle('Nexa_Code on real repository workflows',x=.075,y=.97,ha='left',fontsize=25,fontweight='bold',color='#17364e')
fig.text(.075,.89,'544,677 eligible lines · 2,859 files · pinned main 0671b82 · one local MCP call per task',fontsize=12,color='#465d72')
old='#677993';new='#008879';x=np.arange(4);w=.33
oldv=np.array([b['complete']/16,b['fresh_complete']/8,b['abstentions']/3,b['docs']/2])*100
newv=np.array([a['complete']/16,a['fresh_complete']/8,a['abstentions']/3,a['docs']/2])*100
ax=axes[0];ax.bar(x-w/2,oldv,w,color=old,label='Installed baseline');ax.bar(x+w/2,newv,w,color=new,label='Isolated candidate')
for k,(v1,v2,n1,n2,d) in enumerate(zip(oldv,newv,[b['complete'],b['fresh_complete'],b['abstentions'],b['docs']],[a['complete'],a['fresh_complete'],a['abstentions'],a['docs']],[16,8,3,2])):
 for dx,v,n,c in [(-w/2,v1,n1,old),(w/2,v2,n2,new)]:ax.text(k+dx,v+3,f'{n}/{d}',ha='center',fontweight='bold',color=c)
ax.set_ylim(0,105);ax.set_yticks([0,25,50,75,100]);ax.set_ylabel('Tasks meeting the stated requirement (%)');ax.set_xticks(x,['Code + test\nall tasks','Code + test\nfresh tasks','Empty-answer\ncontrols','Requested\ndocumentation']);ax.set_title('Evidence quality',loc='left',fontweight='bold');ax.grid(axis='y',alpha=.2);ax.set_axisbelow(True)
axes[1].bar([0,1,2],[b['p95_ms'],a['p95_ms'],g['p95_ms']],color=[old,new,'#b8c4ce'],width=.6)
for i,val in enumerate([b['p95_ms'],a['p95_ms'],g['p95_ms']]):axes[1].text(i,val+15,f'{val:.1f} ms',ha='center',fontweight='bold',color='#17364e')
axes[1].set_title('Warm p95, including MCP round trip',loc='left',fontweight='bold');axes[1].set_ylabel('Milliseconds (lower is better)');axes[1].set_xticks([0,1,2],['Installed\nbaseline','Isolated\ncandidate','Seeded\nGit']);axes[1].set_ylim(0,800);axes[1].grid(axis='y',alpha=.2);axes[1].set_axisbelow(True)
axes[1].text(1.02,300,f"{(1-a['p95_ms']/b['p95_ms'])*100:.1f}% lower\nMCP p95",color=new,fontweight='bold',ha='center')
handles,labels=ax.get_legend_handles_labels();fig.legend(handles,labels,loc='upper left',bbox_to_anchor=(.07,.85),frameon=False,ncol=2)
fig.text(.075,.12,'57 measured calls per version and arm after warm-up. Fresh = 8 positive tasks frozen before retrieval.',color='#465d72',fontsize=11)
fig.text(.075,.075,'The candidate fails independent qualification: 2/8 fresh pairs, 2/3 controls, 0/2 docs. It remains isolated.',color='#8a442e',fontsize=11,fontweight='bold')
fig.savefig(p/'real-workflows.png',dpi=175,facecolor='white');fig.savefig(p/'real-workflows.pdf',facecolor='white')
