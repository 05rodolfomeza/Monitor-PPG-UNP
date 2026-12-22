"""Cadena lineal equivalente del firmware, detector aparte. Entrada sintética en V."""
from pathlib import Path
import re,numpy as np
from scipy import signal as s
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
d=Path(__file__).resolve().parent
r=d/'resultados'
t,clean,raw=np.loadtxt(r/'senal_sintetica.csv',delimiter=',',skiprows=1,usecols=(0,1,2)).T
b=np.ones(4)/4
b=np.convolve(b,[.985,-.985])*.35
a=np.convolve([1,-.985],[1,-.65])
y=s.lfilter(b,a,clean)[2000:];n=s.lfilter(b,a,raw-clean)[2000:]
snr=10*np.log10(np.sum(y*y)/np.sum(n*n))
f,h=s.freqz(b,a,worN=[1.,1.2,10.],fs=100.)
gd=s.group_delay((b,a),w=[1.2],fs=100.)[1][0]/100
print('SNR, dB 1 1.2 10 Hz, retardo',snr,20*np.log10(abs(h)),gd)
src=(d.parent/'firmware/Core/Src/main.c').read_text(encoding='utf8')
tab=np.fromstring(src.split('synth_table[1000] = {')[1].split('}')[0],sep=',')
assert len(tab)==1000
print('Niveles y muestras del maximo',len(np.unique(tab)),sum(tab==max(tab)))
u=(tab-2048)*3.3/4095
w=2j*np.pi*np.fft.rfftfreq(1000,.001)
H=11*(.3196*w)/(1+.3196*w)/(1+.03196*w)
fig,(a1,a2)=plt.subplots(1,2,figsize=(10,3.4))
a1.step(np.arange(1000)/1000,u*1000,color='#134b70')
a1.set(ylabel='Entrada centrada (mV)',xlabel='Tiempo (s)',title='Tabla del DAC')
for rv,col in [(20,'#ab481c'),(17.23,'#134b70')]:
    out=np.fft.irfft(np.fft.rfft(u)*H*(1+rv/10))
    print(rv,np.ptp(out),np.ptp(out)*4095/3.3)
    a2.plot(np.arange(1000)/1000,out*1000,label=str(rv).replace('.',',')+' kΩ',color=col)
a2.set(ylabel='Salida centrada (mV)',xlabel='Tiempo (s)',title='Modelo lineal periódico')
a2.legend()
for ax in (a1,a2):ax.grid(alpha=.2)
fig.tight_layout();fig.savefig(r/'dac.png',dpi=180)
np.savetxt(r/'cadena_stm32.csv',[[snr,-20*np.log10(abs(h[-1])),gd]],delimiter=',',header='SNR_dB,atenuacion10Hz_dB,retardo1_2Hz_s',comments='')
fig,ax=plt.subplots(figsize=(9.5,3.15))
freq=np.linspace(.05,12,3000)
for curve,label,color in [(s.freqz(b,a,worN=freq,fs=100)[1],'Cadena del STM32','#126354'),(s.freqz(np.loadtxt(r/'fir_coeff.csv',skiprows=1),worN=freq,fs=100)[1],'FIR largo','#bd531c'),(s.sosfreqz(np.loadtxt(r/'iir_sos.csv',delimiter=',',skiprows=1),worN=freq,fs=100)[1],'IIR Butterworth','#134b70')]:
    ax.plot(freq,20*np.log10(abs(curve)),label=label,color=color)
ax.set(xlim=(0,12),ylim=(-90,4),xlabel='Frecuencia (Hz)',ylabel='Ganancia (dB)')
ax.legend(loc='lower left',fontsize=9);ax.grid(alpha=.2)
fig.tight_layout();fig.savefig(r/'filtros.png',dpi=190)
