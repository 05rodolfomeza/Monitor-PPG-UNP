from pathlib import Path
import csv
import numpy as np
from matplotlib.figure import Figure

def analizar(ruta):
    with open(ruta, encoding="utf-8-sig") as f:
        rows=list(csv.DictReader(f))
    if len(rows)<2:
        raise ValueError("Faltan muestras.")
    stamps=np.array([int(r["T"]) for r in rows],dtype=np.int64)
    raw=np.array([int(r["ADC"]) for r in rows])
    dt=np.diff(stamps)%4294967296
    if np.any(dt<=0) or np.max(dt)>25 or not 9<=np.median(dt)<=11:
        raise ValueError("Repeticiones, reinicio o salto temporal. Repite la adquisición.")
    if raw.min()<=5 or raw.max()>=4090:
        raise ValueError("Se detectó saturación. Repite la prueba con señal estable.")
    t=np.r_[0,np.cumsum(dt)]/1000
    if t[-1]<59.98:
        raise ValueError("Se necesitan al menos 60 segundos. El CSV se conserva.")
    fs=(len(t)-1)/t[-1]
    grid=np.linspace(0,t[-1],len(t))
    y=np.interp(grid,t,raw)*3300/4095
    z=y-np.polyval(np.polyfit(grid,y,1),grid)
    f=np.fft.rfftfreq(len(y),1/fs)
    ps=abs(np.fft.rfft(z*np.hanning(len(y))))**2
    ps[1:]*=2
    if len(y)%2==0: ps[-1]/=2
    ps[0]=0
    if ps.sum()<1e-7: raise ValueError("El registro no contiene variación útil.")
    ps/=ps.sum()
    band=np.flatnonzero((f>=.5)&(f<=4))
    peak=f[band[ps[band].argmax()]]
    lo,hi=f[np.searchsorted(ps.cumsum(),[.025,.975])]
    base=Path(ruta).with_suffix('')
    np.savetxt(str(base)+'_FFT.csv',np.c_[f,ps,ps.cumsum()],delimiter=',',
               header='Hz,potencia_relativa,acumulada',comments='')
    resultado=(f'{len(t)} muestras en {t[-1]:.2f} s. Frecuencia media {fs:.3f} Hz.\n'
       f'Paso espectral {f[1]:.5f} Hz. Salida de PCB {np.ptp(raw)*3300/4095:.2f} mVpp (Vref nominal 3,3 V).\n'
       f'Pico entre 0,5 y 4 Hz: {peak:.4f} Hz ({60*peak:.1f} ciclos/min).\n'
       f'Banda central del 95 %: {lo:.3f} a {hi:.3f} Hz. Ancho {hi-lo:.3f} Hz.\n'
       'ADC acondicionado. Interpolación lineal, eliminación de tendencia lineal y ventana Hann.\n'
       'Verifica contacto y armónicos antes de interpretar el pico como pulso.')
    Path(str(base)+'_resumen.txt').write_text(resultado,encoding='utf-8')
    fig=Figure(figsize=(10,6),layout="constrained")
    a,b=fig.subplots(2,1)
    a.plot(t,raw*3300/4095,lw=.8,color='black')
    a.set(xlabel='Tiempo (s)',ylabel='PA0 (mV)',title='Señal registrada en la salida de la PCB')
    b.plot(f,100*ps,color='black')
    b.axvspan(lo,hi,color='.9',zorder=-1)
    b.set(xlim=(0,min(10,fs/2)),xlabel='Frecuencia (Hz)',ylabel='Potencia por bin (%)',title='FFT unilateral del registro UART')
    fig.savefig(str(base)+'_grafica.png',dpi=170)
    return resultado
