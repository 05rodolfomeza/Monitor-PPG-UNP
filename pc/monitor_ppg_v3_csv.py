import re
import time
from collections import deque
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

import numpy as np
import serial
import serial.tools.list_ports
import matplotlib
matplotlib.use("TkAgg")
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg


from statistics import median
from math import exp


class DetectorV3:
    """Señal a 100 Hz. Intervalos en segundos, amplitud en cuentas ADC."""
    def __init__(self, t=0):
        self.inicio = self.desde = self.proximo = t
        self.t = self.raw = self.base = self.f1 = self.f2 = None
        self.onda = deque()
        self.rr = deque(maxlen=5)
        self.ultimo = self.bpm = self.candidato = None
        self.validado = -100
        self.estado = "ESTABILIZANDO"
        self.amplitud = self.cresta = 0.
        self.armado = False
        self.ac = None

    def _correlacion(self, periodo):
        # Interpolar en una rejilla uniforme y comprobar el periodo de los valles.
        a = np.asarray(self.onda)
        grid = np.arange(max(a[0,0], self.t-4*periodo), self.t, .02)
        if len(grid)*.02 < 2.35*periodo:
            return 0.
        y = np.interp(grid, a[:,0], a[:,1])
        k = round(periodo/.02)
        u, v = y[k:], y[:-k]
        u, v = u-u.mean(), v-v.mean()
        return float(u@v / max(1e-9, np.linalg.norm(u)*np.linalg.norm(v)))

    def _evaluar(self, tp):
        anterior = self.ultimo
        self.ultimo = tp
        if anterior is None:
            return
        rr = tp-anterior
        if rr > 1.55:
            self.rr.clear()
            self.bpm = None
            return
        self.rr.append(rr)
        if len(self.rr)<3:
            return
        centro = median(self.rr)
        buenos = [r for r in self.rr if abs(r-centro)<=.20*centro]
        if len(buenos) >= 3 and rr in buenos and .35 <= centro <= 1.5:
            periodo = median(buenos)
            self.ac = self._correlacion(periodo)
            if self.ac >= .45:
                self.bpm = 60/periodo
                self.validado = tp
                self.estado = "MIDIENDO"
                return
        self.estado = "SEÑAL INESTABLE"

    def muestra(self, t, x, factor, minimo):
        dt = .01 if self.t is None else t-self.t
        saturado = x <= 5 or x >= 4090
        salto = self.raw is not None and abs(x-self.raw)>180
        if saturado or salto or dt>.25 or dt<0:
            self.__init__(t)
            self.estado = "SATURACIÓN" if saturado else "SEÑAL INESTABLE"
        if self.base is None:
            self.base = self.f1 = self.f2 = float(x)
            self.inicio = self.desde = t
        self.raw,self.t = x,t
        alpha = 1-exp(-max(dt,0)/.038)
        self.f1 += alpha*(x-self.f1)
        self.f2 += alpha*(self.f1-self.f2)
        self.base += (1-exp(-max(dt,0)/.34))*(self.f2-self.base)
        y = self.f2-self.base
        self.onda.append((t,y))
        while self.onda[0][0]<t-6.1:
            self.onda.popleft()
        if saturado:
            return y,None
        if t>=self.proximo:
            lo,hi = np.percentile([v for ts,v in self.onda if ts>=t-1.65],[10,90])
            self.amplitud = float(hi-lo)
            self.proximo = t+.08
        if self.amplitud>480 or abs(y)>500:
            self.__init__(t)
            self.estado = "SEÑAL INESTABLE"
            return y,None
        if t-self.inicio>1.2 and self.amplitud<12:
            self.bpm = self.ultimo = self.candidato = None
            self.rr.clear()
            self.armado = False
            self.cresta = 0
            self.desde = t
            self.estado = "SIN DEDO"
            return y,None
        if self.estado == "SIN DEDO":
            self.inicio = t
            self.onda = deque((ts,v) for ts,v in self.onda if ts>=t-.2)
        if self.estado in ("SIN DEDO","SATURACIÓN") or t-self.inicio<.2:
            self.estado = "ESTABILIZANDO"
        if self.ultimo is not None and t-self.ultimo>1.7:
            self.ultimo = self.bpm = None
            self.rr.clear()
            self.estado = "SEÑAL INESTABLE"
        self.cresta = max(y,self.cresta)
        nivel = max(5.,self.amplitud*.21)*factor
        if y>nivel*.45:
            self.armado = True
        valle = None
        if self.armado and y < -nivel and self.candidato is None:
            self.candidato = (t,y)
        if self.candidato is not None:
            tp,bajo = self.candidato
            if y<=bajo:
                self.candidato = (t,y)
            elif t-tp>=.065 and y-bajo>=max(2.,self.amplitud*.12):
                self.candidato = None
                self.armado = False
                if self.cresta-bajo>=max(11.,self.amplitud*.45) and (
                    self.ultimo is None or tp-self.ultimo>=minimo-1e-6):
                    valle = (tp,bajo)
                    self._evaluar(tp)
                self.cresta = y
        # Nunca presentar una estimación retenida como una medición actual.
        if self.bpm is not None:
            edad = t-self.validado
            if edad>min(2.6,2.2*60/self.bpm+.18):
                self.bpm = None
                self.estado = "SEÑAL INESTABLE"
            elif self.estado!="MIDIENDO" or edad>1.35*60/self.bpm+.12:
                self.estado = "BPM ANTERIOR"
        elif t-self.inicio>6 and self.ultimo is None:
            self.estado = "SEÑAL INESTABLE"
        return y,valle


class MonitorPPGProfesional:
    PATRONES = {
        k: re.compile(rf"\b{k}:\s*(-?\d+(?:\.\d+)?)", re.I)
        for k in ("ADC", "BPM", "T", "DAC")
    }

    def __init__(self, root: tk.Tk):
        self.root = root
        self.inicio = None
        self.root.title("V3 CSV + FFT · Frecuencia cardíaca")
        self.root.geometry("1280x760")
        self.root.minsize(1024, 650)
        self.root.configure(bg="#070d09")

        self.ser: serial.Serial | None = None
        self.conectado = self.pausado = False
        self.auto_escala = self.mostrar_picos = True
        self.buffer_serial = b""
        self.y_min_manual, self.y_max_manual = -120.0, 120.0
        self.ultima_muestra_t = 0.0

        self.max_muestras = 12500
        self.registro_uart = deque(maxlen=self.max_muestras)
        self.dac = deque(maxlen=self.max_muestras)
        self.tiempos = deque(maxlen=self.max_muestras)
        self.valores_adc = deque(maxlen=self.max_muestras)
        self.valores_filtrados = deque(maxlen=self.max_muestras)
        self.picos_t = deque(maxlen=200)
        self.picos_y = deque(maxlen=200)
        self._reset_variables_senal()
        self._configurar_estilos()
        self._construir_interfaz()
        self._actualizar_puertos()
        self.root.protocol("WM_DELETE_WINDOW", self._cerrar)

        self.root.after(15, self._leer_puerto_serial)
        self.root.after(55, self._actualizar_grafica)

    def _reset_variables_senal(self):
        self.detector = DetectorV3()
        self.ultima_muestra_t = 0
        for buf in (self.registro_uart,self.dac,self.tiempos,self.valores_adc,self.valores_filtrados,self.picos_t,self.picos_y):
            buf.clear()
        self.device_last_ms = None
        self.device_elapsed_ms = 0
        self.total_picos = 0
        self.t_inicio = self.t_sesion_inicio = time.monotonic()

    # =========================================================================
    # ESTILOS Y FÁBRICAS DE WIDGETS
    # =========================================================================
    def _configurar_estilos(self):
        style = ttk.Style()
        style.theme_use("clam")
        style.configure(
            "COM.TCombobox", fieldbackground="#14261b", background="#1b3324",
            foreground="#e2f1e8", arrowcolor="#39ff14", bordercolor="#2e7d32",
            lightcolor="#2e7d32", darkcolor="#1b3324"
        )
        style.map("COM.TCombobox", fieldbackground=[("readonly", "#14261b")],
                  foreground=[("readonly", "#e2f1e8")])

    def _panel(self, parent, titulo: str, bg="#0b150e", border="#1e5631"):
        marco = tk.Frame(parent, bg=bg, highlightbackground=border, highlightthickness=1, bd=0)
        tk.Label(marco, text=f" {titulo} ", bg=bg, fg="#7ee081",
                 font=("Segoe UI", 9, "bold")).place(x=10, y=-9)
        return marco

    def _btn(self, parent, texto, cmd, bg="#1565c0", fg="#ffffff", abg="#1e88e5", padx=10, **kw):
        return tk.Button(
            parent, text=texto, bg=bg, fg=fg, activebackground=abg, activeforeground="#ffffff",
            relief=tk.FLAT, font=("Segoe UI", 9, "bold"), padx=padx, pady=3,
            cursor="hand2", command=cmd, **kw
        )

    def _slider(self, parent, texto, var, vmin, vmax, res, fmt):
        fila = tk.Frame(parent, bg="#0b170f")
        fila.pack(fill=tk.X, pady=1)
        tk.Label(fila, text=texto, bg="#0b170f", fg="#cbd5e1",
                 font=("Segoe UI", 8, "bold"), width=22, anchor="w").pack(side=tk.LEFT)
        lbl = tk.Label(fila, text=fmt.format(var.get()), bg="#0f291a", fg="#39ff14",
                       font=("Consolas", 9, "bold"), width=6, relief=tk.SOLID, bd=1)
        tk.Scale(
            fila, from_=vmin, to=vmax, resolution=res, orient=tk.HORIZONTAL, variable=var,
            showvalue=False, bg="#0b170f", fg="#39ff14", troughcolor="#163020",
            activebackground="#39ff14", highlightthickness=0, bd=0, length=150,
            command=lambda v: lbl.config(text=fmt.format(float(v)))
        ).pack(side=tk.LEFT, padx=6)
        lbl.pack(side=tk.LEFT)

    # =========================================================================
    # INTERFAZ GRÁFICA
    # =========================================================================
    def _construir_interfaz(self):
        menubar = tk.Menu(self.root, bg="#0d1911", fg="#d1fae5",
                          activebackground="#1b4332", activeforeground="#ffffff", bd=0)
        for nombre, items in [
            ("Archivo", [("Guardar T, ADC y FFT...", self._guardar_fft), ("Exportar CSV...", self._exportar_csv), None, ("Salir", self._cerrar)]),
            ("Ayuda", [("Acerca de", self._mostrar_ayuda)])
        ]:
            m = tk.Menu(menubar, tearoff=0, bg="#0d1911", fg="#d1fae5", activebackground="#1b4332")
            for it in items:
                m.add_command(label=it[0], command=it[1]) if it else m.add_separator()
            menubar.add_cascade(label=nombre, menu=m)
        self.root.config(menu=menubar)

        main = tk.Frame(self.root, bg="#070d09", padx=10, pady=8)
        main.pack(fill=tk.BOTH, expand=True)

        # 1. CONTROLES SUPERIORES
        p_ctrl = self._panel(main, "Controles", bg="#09120c", border="#1f6f3b")
        p_ctrl.pack(fill=tk.X, pady=(6, 8), ipady=6)
        c_in = tk.Frame(p_ctrl, bg="#09120c")
        c_in.pack(fill=tk.X, padx=10, pady=(10, 4))

        # Serial
        box_ser = self._panel(c_in, "Conexión Serial", bg="#0b170f")
        box_ser.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 6), ipady=4)
        f_ser = tk.Frame(box_ser, bg="#0b170f")
        f_ser.pack(fill=tk.X, padx=10, pady=(12, 6))
        tk.Label(f_ser, text="Puerto COM:", bg="#0b170f", fg="#cbd5e1",
                 font=("Segoe UI", 9, "bold")).pack(side=tk.LEFT, padx=(0, 6))
        self.combo_com = ttk.Combobox(f_ser, width=10, state="readonly",
                                      style="COM.TCombobox", font=("Consolas", 9, "bold"))
        self.combo_com.pack(side=tk.LEFT, padx=(0, 6))
        self._btn(f_ser, "↻ Actualizar", self._actualizar_puertos, bg="#1b4332",
                  fg="#e2f1e8", abg="#2d6a4f", padx=8).pack(side=tk.LEFT, padx=3)
        self.btn_conectar = self._btn(f_ser, "⚡ Conectar", self._conectar_serial)
        self.btn_conectar.pack(side=tk.LEFT, padx=3)
        self.btn_desconectar = self._btn(f_ser, "🔌 Desconectar", self._desconectar_serial,
                                         bg="#1e3a5f", fg="#cbd5e1", abg="#2b4c7e", state=tk.DISABLED)
        self.btn_desconectar.pack(side=tk.LEFT, padx=3)

        # Detección
        box_det = self._panel(c_in, "Configuración de Detección", bg="#0b170f")
        box_det.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=6, ipady=4)
        det_in = tk.Frame(box_det, bg="#0b170f")
        det_in.pack(fill=tk.X, padx=10, pady=(10, 4))
        self.var_umbral = tk.DoubleVar(value=1.0)
        self.var_intervalo = tk.DoubleVar(value=0.40)
        self._slider(det_in, "UMBRAL DE DETECCIÓN", self.var_umbral, 0.5, 2.5, 0.1, "{:.1f}x")
        self._slider(det_in, "INTERVALO MÍNIMO", self.var_intervalo, 0.35, 1.20, 0.05, "{:.2f} s")

        # Estado
        box_est = self._panel(c_in, "Estado", bg="#0b170f")
        box_est.pack(side=tk.LEFT, fill=tk.BOTH, padx=(6, 0), ipady=4)
        est_in = tk.Frame(box_est, bg="#0b170f")
        est_in.pack(fill=tk.BOTH, expand=True, padx=14, pady=(14, 6))
        self.lbl_estado_conexion = tk.Label(est_in, text="● Desconectado", bg="#0b170f",
                                            fg="#f87171", font=("Segoe UI", 10, "bold"), anchor="w")
        self.lbl_estado_conexion.pack(anchor="w")
        self.lbl_estado_senal = tk.Label(est_in, text="Señal: INACTIVA", bg="#0b170f",
                                         fg="#94a3b8", font=("Segoe UI", 10, "bold"), anchor="w")
        self.lbl_estado_senal.pack(anchor="w", pady=(4, 0))
        self.lbl_adc = tk.Label(est_in, text="ADC: --", bg="#0b170f", fg="#cbd5e1",
                                font=("Consolas", 9), anchor="w")
        self.lbl_adc.pack(anchor="w", pady=(4, 0))

        # 2. BARRA DE HERRAMIENTAS
        tb = tk.Frame(main, bg="#070d09")
        tb.pack(fill=tk.X, pady=(2, 4))
        self.btn_pausar = self._btn(tb, "❚❚ Pausar", self._toggle_pausa)
        self.btn_pausar.pack(side=tk.LEFT, padx=(0, 4))
        self._btn(tb, "🔍 +", lambda: self._zoom(0.35), padx=8).pack(side=tk.LEFT, padx=2)
        self._btn(tb, "🔍 -", lambda: self._zoom(0.70), padx=8).pack(side=tk.LEFT, padx=2)
        self.btn_autoescala = self._btn(tb, "✓ Auto escala", self._activar_autoescala)
        self.btn_autoescala.pack(side=tk.LEFT, padx=4)
        self.btn_med = tk.Button(tb, text="Iniciar medición", command=self._medir, bg="#117851",fg="white")
        self.btn_med.pack(side=tk.LEFT,padx=4)
        self._btn(tb, "✎ Limpiar", self._limpiar_datos).pack(side=tk.LEFT, padx=2)
        self.var_picos = tk.BooleanVar(value=True)
        tk.Checkbutton(
            tb, text="Mostrar valles", variable=self.var_picos, bg="#070d09", fg="#cbd5e1",
            selectcolor="#14261b", activebackground="#070d09", activeforeground="#39ff14",
            font=("Segoe UI", 9, "bold"), command=self._toggle_picos
        ).pack(side=tk.LEFT, padx=10)

        self.vista = ttk.Combobox(tb,values=["ADC crudo", "PPG filtrada", "Consigna DAC", "Sensor (dedo)"],state="readonly",width=16)
        self.vista.current(3)
        self.vista.pack(side=tk.LEFT,padx=4)
        self.vista.bind("<<ComboboxSelected>>", self._cambiar_vista)
        # 3. GRÁFICA MATPLOTLIB
        plot_box = self._panel(main, "Fotopletismografía - Tiempo Real", bg="#050a07", border="#1f6f3b")
        plot_box.pack(fill=tk.BOTH, expand=True, pady=(4, 8))
        self.fig = Figure(figsize=(10, 4.5), dpi=100)
        self.ax = self.fig.subplots()
        self.aviso = self.ax.text(.5, .5, "", ha="center", va="center",
            transform=self.ax.transAxes, color="#fbbf24", fontsize=16,
            fontweight="bold", visible=False)
        self.fig.patch.set_facecolor("#050a07")
        self.ax.set_facecolor("#040805")
        self.ax.set_title("Fotopletismografía - Tiempo Real", color="#cbd5e1", fontsize=11, pad=10)
        self.ax.set_xlabel("Tiempo (s)", color="#94a3b8", fontsize=9)
        self.ax.set_ylabel("Amplitud (cuentas)", color="#94a3b8", fontsize=9)
        self.ax.tick_params(colors="#7ee081", labelsize=8)
        for sp in self.ax.spines.values():
            sp.set_color("#1e5631")
        self.ax.grid(True, which="major", color="#123d20", linewidth=0.7)
        self.ax.grid(True, which="minor", color="#0a2413", linestyle=":", linewidth=0.5)
        self.ax.minorticks_on()
        self.linea_onda, = self.ax.plot([], [], color="#39ff14", linewidth=2.0)
        self.scatter_picos, = self.ax.plot([], [], "o", color="#ff4d6d", markersize=6)
        self.ax.set_xlim(0, 10)
        self.ax.set_ylim(-120, 120)
        self.canvas = FigureCanvasTkAgg(self.fig, master=plot_box)
        self.canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True, padx=8, pady=(12, 8))

        # 4. MÉTRICAS EN TIEMPO REAL
        p_met = self._panel(main, "Métricas en Tiempo Real", bg="#09120c", border="#1f6f3b")
        p_met.pack(fill=tk.X, pady=2, ipady=6)
        m_in = tk.Frame(p_met, bg="#09120c")
        m_in.pack(fill=tk.X, padx=14, pady=(10, 4))

        tk.Label(m_in, text="Frecuencia Cardíaca:", bg="#09120c", fg="#cbd5e1",
                 font=("Segoe UI", 12, "bold")).pack(side=tk.LEFT, padx=(0, 8))
        self.lbl_bpm_grande = tk.Label(m_in, text="--", bg="#061209", fg="#39ff14",
                                       font=("Consolas", 26, "bold"), width=5, relief=tk.SOLID,
                                       bd=1, highlightbackground="#2e7d32", highlightthickness=1)
        self.lbl_bpm_grande.pack(side=tk.LEFT)
        tk.Label(m_in, text="BPM", bg="#09120c", fg="#cbd5e1",
                 font=("Segoe UI", 12, "bold")).pack(side=tk.LEFT, padx=(8, 28))

        self.lbl_picos_count = tk.Label(m_in, text="Valles: 0", bg="#09120c", fg="#cbd5e1",
                                        font=("Segoe UI", 11, "bold"))
        self.lbl_picos_count.pack(side=tk.LEFT, padx=(0, 24))
        self.lbl_tiempo_sesion = tk.Label(m_in, text="Tiempo: 00:00", bg="#09120c", fg="#cbd5e1",
                                          font=("Segoe UI", 11, "bold"))
        self.lbl_tiempo_sesion.pack(side=tk.LEFT)

    # =========================================================================
    # CALLBACKS Y CONTROL SERIAL
    # =========================================================================
    def _cerrar(self):
        self._desconectar_serial()
        self.root.destroy()

    def _actualizar_puertos(self):
        puertos = [p.device for p in serial.tools.list_ports.comports()]
        self.combo_com["values"] = puertos
        self.combo_com.set(("COM3" if "COM3" in puertos else puertos[0]) if puertos else "")

    def _conectar_serial(self):
        puerto = self.combo_com.get().strip()
        if not puerto:
            return messagebox.showwarning("Puerto no seleccionado", "Selecciona un puerto COM válido.")
        try:
            if self.ser and self.ser.is_open:
                self.ser.close()
            self.ser = serial.Serial(port=puerto, baudrate=115200, timeout=0)
            self.ser.reset_input_buffer()
            self._reset_variables_senal()
            self.conectado = True
            self.buffer_serial = b""
            self.t_sesion_inicio = time.monotonic()
            self.lbl_estado_conexion.config(text="● Conectado", fg="#39ff14")
            self.btn_conectar.config(state=tk.DISABLED)
            self.btn_desconectar.config(state=tk.NORMAL)
        except Exception as e:
            self.conectado = False
            messagebox.showerror("Error de conexión", f"No se pudo abrir {puerto}:\n{e}")

    def _desconectar_serial(self):
        if self.inicio is not None: self._medir()
        self.conectado = False
        if self.ser:
            try:
                self.ser.close()
            except Exception:
                pass
            self.ser = None
        self.lbl_estado_conexion.config(text="● Desconectado", fg="#f87171")
        self.lbl_estado_senal.config(text="Señal: INACTIVA", fg="#94a3b8")
        self.btn_conectar.config(state=tk.NORMAL)
        self.btn_desconectar.config(state=tk.DISABLED)

    def _toggle_pausa(self):
        self.pausado = not self.pausado
        self.btn_pausar.config(text="▶ Reanudar" if self.pausado else "❚❚ Pausar")

    def _zoom(self, factor: float):
        self.auto_escala = False
        self.btn_autoescala.config(text="Auto escala")
        ymin, ymax = self.ax.get_ylim()
        c, half = 0.5 * (ymin + ymax), factor * (ymax - ymin)
        self.y_min_manual, self.y_max_manual = c - half, c + half
        self.ax.set_ylim(self.y_min_manual, self.y_max_manual)
        self.canvas.draw_idle()

    def _cambiar_vista(self, event=None):
        self.aviso.set_visible(False)
        self._activar_autoescala()

    def _activar_autoescala(self):
        self.auto_escala = True
        self.btn_autoescala.config(text="✓ Auto escala")

    def _toggle_picos(self):
        self.mostrar_picos = self.var_picos.get()
        if not self.mostrar_picos:
            self.scatter_picos.set_data([], [])
        self.canvas.draw_idle()

    def _medir(self):
        if self.inicio is not None:
            self.inicio = None
            self.btn_med.config(text="Iniciar medición")
            self.lbl_bpm_grande.config(text="--")
            return
        if not self.conectado:
            return messagebox.showinfo("PPG","Conecta el puerto COM primero.")
        self.ser.reset_input_buffer()
        self._limpiar_datos()
        if self.pausado: self._toggle_pausa()
        self.buffer_serial = b""
        self.inicio = time.monotonic()
        self.btn_med.config(text="Detener")

    def _limpiar_datos(self):
        self._reset_variables_senal()
        self.aviso.set_visible(False)
        self.lbl_bpm_grande.config(text="--")
        self.lbl_picos_count.config(text="Valles: 0")
        self.lbl_tiempo_sesion.config(text="Tiempo: 00:00")
        self.linea_onda.set_data([], [])
        self.scatter_picos.set_data([], [])
        self.canvas.draw_idle()

    def _guardar_fft(self):
        import csv
        from fft_v3 import analizar
        if self.inicio is not None:
            return messagebox.showinfo("Registro","Pulsa Detener antes de guardar.")
        datos=list(self.registro_uart)
        if not datos or any(t is None for t,x in datos):
            return messagebox.showwarning("Registro","Se necesitan tramas con T y ADC del STM32.")
        ruta=filedialog.asksaveasfilename(defaultextension=".csv",initialfile=time.strftime("PPG_%Y%m%d_%H%M%S.csv"),filetypes=[("CSV","*.csv")])
        if not ruta: return
        try:
            with open(ruta,"w",newline="",encoding="utf-8") as f:
                w=csv.writer(f)
                w.writerow(["T","ADC"])
                w.writerows((int(t),int(x)) for t,x in datos)
        except OSError as e:
            return messagebox.showerror("Error de escritura",str(e))
        try:
            res=analizar(ruta)
        except Exception as e:
            return messagebox.showwarning("CSV guardado sin análisis",f"{ruta}\n{e}")
        messagebox.showinfo("CSV y FFT guardados",res+"\n\n"+ruta)

    def _exportar_csv(self):
        if not self.tiempos:
            return messagebox.showinfo("Sin datos", "No hay muestras capturadas para exportar.")
        ruta = filedialog.asksaveasfilename(defaultextension=".csv", filetypes=[("Archivo CSV", "*.csv")],
                                            initialfile="registro_ppg_v3.csv")
        if ruta:
            with open(ruta, "w", encoding="utf-8") as f:
                f.write("tiempo_s,adc_crudo,ppg_filtrado,dac_comando\n")
                f.writelines(f"{t:.4f},{a},{p:.2f},{d:g}\n" for t, a, p, d in
                             zip(self.tiempos, self.valores_adc, self.valores_filtrados,self.dac))
            messagebox.showinfo("Exportado", f"Datos guardados en:\n{ruta}")

    def _mostrar_ayuda(self):
        messagebox.showinfo("Monitor PPG V3", "Usa SENSOR en la caja y Sensor (dedo) en el monitor. Los puntos rojos marcan valles. Se requieren al menos tres intervalos regulares y autocorrelación suficiente. BPM ANTERIOR indica una lectura previa en amarillo durante un máximo de 2,6 s. SIN DEDO también puede indicar poca señal. Si aparece SEÑAL INESTABLE, revisa el contacto y mantén la mano quieta. Para inspeccionar la señal usa PPG filtrada o ADC crudo. El programa desconoce la posición del interruptor. El CSV conserva hasta 12500 muestras. Para la FFT, detén tras 65 a 120 s estables y elige Archivo → Guardar T, ADC y FFT. Prototipo educativo.")

    def _procesar_muestra(self, adc_val: int, bpm_stm=None, timestamp_ms=None,dac=None):
        ahora = time.monotonic()
        if self.inicio is None or ahora < self.inicio:
            return
        if timestamp_ms is not None:
            stamp = int(timestamp_ms) & 0xffffffff
            if self.device_last_ms is None:
                self.device_elapsed_ms = 0
            else:
                delta = (stamp - self.device_last_ms) & 0xffffffff
                if delta > 60000:  # device reset or long interruption
                    self._reset_variables_senal()
                else:
                    self.device_elapsed_ms += delta
            self.device_last_ms = stamp
            t_rel = self.device_elapsed_ms / 1000.0
        else:
            t_rel = ahora - self.t_inicio
        if self.tiempos and (t_rel-self.tiempos[-1]>.25 or ahora-self.ultima_muestra_t>1):
            self.detector = DetectorV3(t_rel)
        self.ultima_muestra_t = ahora
        y,pico = self.detector.muestra(t_rel,adc_val,self.var_umbral.get(),self.var_intervalo.get())
        self.registro_uart.append((timestamp_ms,adc_val))
        self.tiempos.append(t_rel)
        self.valores_adc.append(adc_val)
        self.dac.append(float("nan") if dac is None else dac)
        self.valores_filtrados.append(y)
        if pico is not None:
            self.picos_t.append(pico[0])
            self.picos_y.append(pico[1])
            self.total_picos += 1

    def _leer_puerto_serial(self):
        if self.conectado and self.ser and self.ser.is_open :
            try:
                if self.ser.in_waiting > 0:
                    self.buffer_serial += self.ser.read(min(self.ser.in_waiting, 8192))
                    if len(self.buffer_serial) > 65536:
                        self.buffer_serial = b""
                    while b"\n" in self.buffer_serial:
                        linea_b, self.buffer_serial = self.buffer_serial.split(b"\n", 1)
                        linea = linea_b.decode("ascii", errors="ignore").strip()
                        if not linea:
                            continue
                        if linea.isdigit() and 0 <= int(linea) <= 4095:
                            self._procesar_muestra(int(linea))
                        else:
                            vals = {k: float(m.group(1)) for k, pat in self.PATRONES.items()
                                    if (m := pat.search(linea))}
                            if "ADC" in vals and 0 <= int(vals["ADC"]) <= 4095:
                                self._procesar_muestra(int(vals["ADC"]), vals.get("BPM"), vals.get("T"),vals.get("DAC"))
            except Exception:
                self._desconectar_serial()
        self.root.after(15, self._leer_puerto_serial)

    # =========================================================================
    # REFRESCO DE GRÁFICA Y MÉTRICAS
    # =========================================================================
    def _actualizar_grafica(self):
        if self.inicio is None or time.monotonic() < self.inicio or not self.tiempos:
            state = ("Detenido · CSV disponible" if self.tiempos else "Pulsa Iniciar medición") if self.inicio is None else ("Esperando ADC" if time.monotonic() >= self.inicio else "Estabilizando · %d s" % int(1+self.inicio-time.monotonic()))
            self.lbl_estado_senal.config(text=state,fg="#fbbf24")
            self.lbl_bpm_grande.config(text="--")
            self.root.after(100,self._actualizar_grafica)
            return
        if not self.pausado and self.tiempos:
            sensor = self.vista.current() == 3
            modo = 1 if sensor else self.vista.current()
            t_arr = np.array(self.tiempos)
            y_arr = np.array((self.valores_adc,self.valores_filtrados,self.dac)[modo])
            estado = self.detector.estado if time.monotonic()-self.ultima_muestra_t < 1 else "SIN DATOS"
            if not sensor and estado == "SIN DEDO":
                estado = "SEÑAL DÉBIL"
            ocultar = sensor and estado in ("SIN DEDO","SIN DATOS","SATURACIÓN")
            self.aviso.set_visible(ocultar)
            self.aviso.set_text(estado if ocultar else "")
            titulo = ["PA0 / A0 · salida medida de la PCB", "PA0 / A0 · filtrado en Python", "PA4 / A2 · consigna digital del DAC (no mide voltaje)"][modo]
            if modo==2 and not np.isfinite(y_arr[-1]):
                titulo="Sin datos DAC · revisa el firmware cargado"
            self.ax.set_title(titulo)
            self.linea_onda.set_color("#62caf7" if modo==2 else "#39ff14")
            t_min, t_max = max(0.0, t_arr[-1] - 10.0), max(10.0, t_arr[-1])
            desde = max(t_min, self.detector.desde) if sensor and not ocultar else t_min
            mostrar = (t_arr >= desde) & (not ocultar)
            vis = y_arr[mostrar]

            vis = vis[np.isfinite(vis)]
            self.linea_onda.set_data(t_arr[mostrar], y_arr[mostrar])
            self.ax.set_xlim(t_min, t_max)

            if not ocultar and modo==1 and self.mostrar_picos and self.picos_t:
                pt, py = np.array(self.picos_t), np.array(self.picos_y)
                self.scatter_picos.set_data(pt[pt >= desde], py[pt >= desde])
            else:
                self.scatter_picos.set_data([], [])

            if self.auto_escala and len(vis):
                p5, p95 = (vis.min(),vis.max())
                c, sr = 0.5 * (p5 + p95), max(25.0, 0.5 * (p95 - p5) * 1.45)
                self.ax.set_ylim(c - sr, c + sr)
            else:
                self.ax.set_ylim(self.y_min_manual, self.y_max_manual)

            valido = estado == "MIDIENDO" and modo != 2
            self.lbl_estado_senal.config(text=estado if modo!=2 else "CONSIGNA DAC",
                                         fg="#39ff14" if valido else "#fbbf24")
            previo = estado == "BPM ANTERIOR" and modo != 2
            self.lbl_bpm_grande.config(text=str(round(self.detector.bpm)) if valido or previo else "--",
                                      fg="#fbbf24" if previo else "#39ff14")
            raw = np.array(self.valores_adc)[t_arr >= t_arr[-1]-1.6]
            self.lbl_adc.config(text=f"ADC: {raw[-1]} | {raw.min()}..{raw.max()}")
            self.lbl_picos_count.config(text=f"Valles: {self.total_picos}")
            mins, rem = divmod(int(time.monotonic() - self.t_sesion_inicio), 60)
            self.lbl_tiempo_sesion.config(text=f"Tiempo: {mins:02d}:{rem:02d}")
            self.canvas.draw_idle()

        self.root.after(55, self._actualizar_grafica)


if __name__ == "__main__":
    root = tk.Tk()
    MonitorPPGProfesional(root)
    root.mainloop()
