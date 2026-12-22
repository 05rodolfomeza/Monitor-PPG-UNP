from monitor_ppg_v3_csv import DetectorV3
import math,random
def prueba():
    for bpm in (45,60,85,87,120,145):
        d=DetectorV3()
        rng=random.Random(27)
        first=None
        points=[]
        wave=[]
        for i in range(1500):
            t=i/100
            x=2200 if i<200 else 1500+240*(1-math.exp(-(t-2)/3))+45*math.sin(2*math.pi*bpm*t/60)
            y,p=d.muestra(t,round(x+rng.gauss(0,3)),1,.4)
            wave.append(y)
            if p: points.append(round(p[0]*100))
            if d.bpm and first is None: first=t
        print(bpm,d.bpm,first,d.estado)
        assert d.bpm and abs(d.bpm-bpm)<3
        assert all(wave[j]==min(wave[j-4:j+5]) for j in points)
        for i in range(1500,1800):
            d.muestra(i/100,2200+rng.gauss(0,4),1,.4)
            assert d.bpm is None
        assert d.estado=="SIN DEDO"
        for i in range(1800,2700):
            d.muestra(i/100,1700+40*math.sin(2*math.pi*1.3*i/100),1,.4)
        assert abs(d.bpm-78)<2
        d.muestra(27,4095,1,.4)
        assert d.estado=="SATURACIÓN" and d.bpm is None
    d=DetectorV3()
    for i in range(1200):
        phase=(i%100)/100
        d.muestra(i/100,1750-85*math.exp(-((phase-.5)/.115)**2)+rng.gauss(0,6),1,.4)
    print("Valles con ruido",d.bpm)
    assert d.bpm and abs(d.bpm-60)<3
    d.muestra(13,1700,1,.4)
    assert d.bpm is None
    print("OK")
if __name__=="__main__": prueba()

