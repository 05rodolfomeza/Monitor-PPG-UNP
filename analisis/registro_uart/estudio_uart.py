"""Ejecutar con Python, NumPy, SciPy y Matplotlib en la carpeta de los tres CSV."""
from pathlib import Path
import numpy as np
from scipy import signal as s
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
d=Path(__file__).resolve().parent
def leer(nombre):
    return np.loadtxt(d/(nombre+'.csv'),delimiter=',',skiprows=1).T
T,x=leer('PPG_20261222_035846')
t,y,v,dac=leer('registro_ppg_v3')
f0,p0,c0=leer('PPG_20261222_035846_FFT')
assert np.array_equal(x,y) and np.allclose((T-T[0])/1000,t)
assert np.all(np.diff(T)==10)
fs=1000/np.mean(np.diff(T))
mv=3300/4095
f=np.fft.rfftfreq(len(x),1/fs)
p=abs(np.fft.rfft(s.detrend(x)*np.hanning(len(x))))**2
p[0]=0;p[1:-1]*=2;p/=p.sum()
assert np.allclose(f,f0) and np.allclose(p,p0) and np.allclose(c0,p.cumsum())
def limites(a,b,l,h):
    m=(a>=l)&(a<=h)
    c=b[m].cumsum()
    return a[m][np.searchsorted(c,c[-1]*np.array([.025,.975]))]
def maximo(a,b,l,h):
    return a[np.argmax(b*((a>=l)&(a<=h)))]
fw,pw=s.welch(x,fs=fs,window='hann',nperseg=2048,noverlap=1024,detrend='linear')
sos=s.butter(2,[.5,4],fs=fs,btype='bandpass',output='sos')
z=s.sosfiltfilt(sos,x)
def rango(u):
    return np.ptp(np.percentile(u,[.5,99.5]))
zn=s.sosfiltfilt(sos,s.filtfilt(*s.iirnotch(40.14,30,fs=fs),x))
k=s.find_peaks(-z,distance=40,prominence=10)[0]
def bpm(indices):
    return 60/np.mean(np.diff(t[indices]))
res=[]
def dato(label,*args):
    res.append(label+' '+' '.join(map(str,args)))
dato('N, duración en s y fs en Hz',len(T),t[-1],fs)
dato('Extremos ADC, recorrido en mV',x.min(),x.max(),np.ptp(x)*mv)
dato('Media de los primeros y últimos 5 s',x[:500].mean(),x[-500:].mean())
dato('Rango robusto en cuentas y mV, pp global filtrado en mV',rango(z),rango(z)*mv,np.ptp(z)*mv)
dato('Rango robusto tras muesca en cuentas',rango(zn))
dato('Valles, intervalos, BPM',len(k),len(k)-1,bpm(k))
dato('BPM por ventanas consecutivas completas de 20 s',*[bpm(k[(t[k]>=i)&(t[k]<i+20)]) for i in [0,20,40,60]])
dato('Paso FFT, máximo 0.5-4 Hz y máximo global en Hz',f[1],maximo(f,p,.5,4),f[p.argmax()])
dato('Fracción en el bin principal y en 39-41 Hz',p.max(),p[(f>=39)&(f<=41)].sum())
dato('Picos Welch (Hz)',maximo(fw,pw,39,41),maximo(fw,pw,19,20))
dato('95% FFT global, FFT 0.1-10 y Welch 0.1-10 Hz',limites(f,p,0,50),limites(f,p,.1,10),limites(fw,pw,.1,10))
(d/'resultados.txt').write_text('\n'.join(res),encoding='utf8')
print('\n'.join(res))
np.savetxt(d/'valles.csv',np.c_[t[k],z[k]*mv],delimiter=',',header='tiempo_s,filtrado_mV',comments='')
np.savetxt(d/'welch.csv',np.c_[fw,pw],delimiter=',',header='Hz,cuentas2_por_Hz',comments='')
plt.rcParams.update({'font.size':11,'axes.spines.top':False,'axes.spines.right':False})
fig,(a,b,c)=plt.subplots(3,1,figsize=(9.2,8.2),layout='constrained')
a.plot(t,x*mv,'k',lw=.48);a.set(xlim=(0,t[-1]),xlabel='Tiempo (s)',ylabel='PA0 (mV)')
a.set_title('(a)  Salida de la PCB durante el registro completo',loc='left',weight='bold')
b.plot(t,z*mv,'k',lw=1.45);b.scatter(t[k],z[k]*mv,c='k',s=17)
b.set(xlim=(30,40),xlabel='Tiempo (s)',ylabel='Amplitud (mV)')
b.set_title('(b)  Señal filtrada de 0,5 a 4 Hz y valles detectados',loc='left',weight='bold')
c.axvspan(.5,4,color='.82');c.semilogy(f[1:],p[1:]*100,'k',lw=.58)
c.set(xlim=(0,50),ylim=(1e-7,130),xlabel='Frecuencia (Hz)',ylabel='Potencia por bin (%)')
c.set_title('(c)  FFT unilateral y posibles componentes de aliasing',loc='left',weight='bold')
for l,h,label,tx,ty in [(19,20,'19,75 Hz',10,7),(39,41,'40,12 Hz',29,15)]:
    j=np.argmax(p*((f>=l)&(f<=h)))
    c.annotate(label,(f[j],100*p[j]),(tx,ty),arrowprops=dict(arrowstyle='->',lw=.8))
for ax in (a,b,c): ax.grid(axis='y',alpha=.26)
fig.savefig(d/'PPG_tres_paneles.png',dpi=220)
