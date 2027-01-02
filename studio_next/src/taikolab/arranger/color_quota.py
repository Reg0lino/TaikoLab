"""Stable musical color quotas: 8-hit groups, exact extremes, no timing changes."""
from math import floor

class ColorQuota:
    def __init__(self, ratio, complexity=.25):
        self.ratio=max(0.,min(1.,float(ratio)))
        self.complexity=max(0.,min(1.,float(complexity)))
        self.debt=.5
        self.block=0
        self.queue=[]
    def next_ka(self):
        if self.ratio in (0.,1.):return bool(self.ratio)
        if not self.queue:
            size=8
            target=size*self.ratio+self.debt
            count=floor(target+1e-9)
            self.debt=target-count
            # Even distribution is the base; change phase on alternating
            # groups, occasionally pair minority colors as complexity permits.
            cells=[int((i+1)*count/size)-int(i*count/size) for i in range(size)]
            if self.ratio!=.5:
                if self.complexity>=.30 and self.block%3==1 and 1<count<size-1:
                    minority=min(count,size-count)
                    # Place minority notes in pairs, rather than imposing
                    # a fixed periodic pattern on every phrase.
                    minority_positions=[(2*(i//2)*size//minority+i%2)%size for i in range(minority)]
                    if len(set(minority_positions))==minority:
                        cells=[int(count>size/2)]*size
                        for i in minority_positions:cells[i]=int(count<=size/2)
                phase=(self.block*3)%size
                cells=cells[phase:]+cells[:phase]
            else:
                # Keep center balance alternating, including block boundaries.
                cells=[1,0]*4
            self.block+=1
            self.queue=cells
        return bool(self.queue.pop(0))
