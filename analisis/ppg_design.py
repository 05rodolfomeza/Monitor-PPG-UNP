"""Reproducible educational PPG design. No patient measurements are generated.
Run: python ppg_design.py --out resultados
Dependencies: numpy scipy matplotlib. CSV input is intentionally not assumed.
"""
import argparse
import json
from pathlib import Path
import numpy as np
from scipy import signal
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

FS = 100.0

def df1_float32(x, coeff):
    state = np.zeros((len(coeff), 4), np.float32)
    out = np.empty(len(x), np.float32)
    for n, sample in enumerate(x):
        v = np.float32(sample)
        for k, (b0, b1, b2, a1, a2) in enumerate(coeff):
            x1, x2, y1, y2 = state[k]
            y = b0*v + b1*x1 + b2*x2 + a1*y1 + a2*y2
            state[k] = v, x1, y, y1
            v = y
        out[n] = v
    return out

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', type=Path, default=Path(__file__).parent/'resultados')
    out = parser.parse_args().out
    out.mkdir(parents=True, exist_ok=True)
    # N=2 bandpass produces final order 4, two SOS, not order 2.
    sos = signal.butter(2, [0.5, 4.0], btype='bandpass', fs=FS, output='sos')
    coeff = np.column_stack((sos[:, :3], -sos[:, 4:])).astype(np.float32)
    # Exploratory FIR: same nominal edge values, NOT matched edge attenuation.
    fir = signal.firwin(801, [0.5, 4], fs=FS, pass_zero=False, window='hamming')
    def cfloat(v):
        return f'{float(v):.9e}f'
    header = '#pragma once\n#define PPG_STAGES 2\nstatic const float ppg_coeff[10] = {\n'
    header += ',\n'.join('    '+', '.join(map(cfloat, row)) for row in coeff)
    (out/'ppg_coeff.h').write_text(header+'\n};\n', encoding='utf-8')
    np.savetxt(out/'iir_sos.csv', sos, delimiter=',', header='b0,b1,b2,a0,a1,a2', comments='')
    np.savetxt(out/'fir_coeff.csv', fir, delimiter=',', header='b', comments='')

    f = np.linspace(0.01, 49.99, 20000)
    _, hi = signal.sosfreqz(sos, worN=f, fs=FS)
    _, hf = signal.freqz(fir, worN=f, fs=FS)
    gd_i = -np.gradient(np.unwrap(np.angle(hi)), 2*np.pi*f)
    # Synthetic steady heart rate = 72 BPM, harmonics + known additive noise.
    t = np.arange(120*int(FS))/FS
    clean = .12*np.sin(2*np.pi*1.2*t) + .025*np.sin(2*np.pi*2.4*t+.4)
    rng = np.random.default_rng(2026)
    noise = .10*np.sin(2*np.pi*.12*t) + .04*np.sin(2*np.pi*12*t) + .025*rng.normal(size=len(t))
    raw = clean + noise
    yi = signal.sosfilt(sos, raw)
    yf = signal.lfilter(fir, [1.0], raw)
    # Output SNR compares separately filtered clean/noise, after startup.
    # This isolates noise rejection and does NOT measure waveform distortion.
    keep = slice(2000, None)
    snr = lambda s, n: float(10*np.log10(np.mean(s[keep]**2)/np.mean(n[keep]**2)))
    snr_i = snr(signal.sosfilt(sos, clean), signal.sosfilt(sos, noise))
    snr_f = snr(signal.lfilter(fir, [1.0], clean), signal.lfilter(fir, [1.0], noise))
    y32 = df1_float32(raw, coeff)
    err = float(np.max(np.abs(y32-yi)))
    assert err < 1e-4, f'Float32 mismatch: {err}'
    poles = np.concatenate([np.roots([1, -c[3], -c[4]]) for c in coeff])
    assert np.max(np.abs(poles)) < 1
    # Numerical smoke test only, not the embedded detector validation.
    peaks, _ = signal.find_peaks(yi[2000:], distance=20, prominence=.06)
    bpm = float(60*FS/np.median(np.diff(peaks)))
    assert abs(bpm-72) < 1
    points = np.array([.1, .2, .5, .7, 1.2, 2, 3.5, 4, 6, 10, 40])
    _, pi = signal.sosfreqz(sos, worN=points, fs=FS)
    _, pf = signal.freqz(fir, worN=points, fs=FS)
    np.savetxt(out/'respuesta.csv', np.column_stack((points, 20*np.log10(abs(pi)), 20*np.log10(abs(pf)))),
               delimiter=',', header='Hz,IIR_dB,FIR_dB', comments='')
    metrics = dict(fs_Hz=FS, iir_final_order=4, fir_taps=len(fir),
        fir_delay_s=(len(fir)-1)/(2*FS), iir_group_delay_1_2Hz_s=float(np.interp(1.2,f,gd_i)),
        input_SNR_dB=snr(clean,noise), output_IIR_SNR_dB=snr_i, output_FIR_SNR_dB=snr_f,
        df1_float32_max_error_V=err, max_pole_radius=float(max(abs(poles))), synthetic_BPM=bpm,
        IIR_multiplications_per_sample=10, FIR_direct_multiplications_per_sample=len(fir),
        note='Synthetic data only. FIR and IIR do not meet a shared specification; no efficiency winner is established.')
    (out/'metricas.json').write_text(json.dumps(metrics, indent=2), encoding='utf-8')
    np.savetxt(out/'senal_sintetica.csv', np.column_stack((t, clean, raw, yi, yf)), delimiter=',',
               header='t_s,clean_V,raw_centered_V,iir_V,fir_V', comments='')
    fig, ax = plt.subplots(3, 1, figsize=(10, 10), constrained_layout=True)
    ax[0].plot(f, 20*np.log10(np.maximum(abs(hi),1e-10)), label='IIR Butterworth, orden 4')
    ax[0].plot(f, 20*np.log10(np.maximum(abs(hf),1e-10)), label='FIR Hamming, 801 coeficientes')
    ax[0].set(xlim=(0,12), ylim=(-100,3), xlabel='Frecuencia (Hz)', ylabel='Magnitud (dB)')
    ax[0].legend()
    ax[1].plot(f,gd_i,label='IIR'); ax[1].axhline(4,color='C1',label='FIR')
    ax[1].set(xlim=(.5,4),ylim=(0,4.3),xlabel='Frecuencia (Hz)',ylabel='Retardo de grupo (s)'); ax[1].legend()
    view = (t>=30)&(t<35)
    ax[2].plot(t[view],raw[view],alpha=.5,label='Entrada sintética centrada')
    ax[2].plot(t[view],yi[view],label='IIR causal'); ax[2].plot(t[view],yf[view],label='FIR causal, sin alinear')
    ax[2].set(xlabel='Tiempo (s)',ylabel='Voltios'); ax[2].legend()
    for a in ax: a.grid(alpha=.25)
    fig.suptitle('Exploración PPG: simulación, no medición; especificaciones no igualadas')
    fig.savefig(out/'comparacion.png',dpi=150)
    print(json.dumps(metrics,indent=2))

if __name__ == '__main__':
    main()
