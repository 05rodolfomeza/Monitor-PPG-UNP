# Fotopletismografía con STM32G474RE

Universidad Nacional de Piura (UNP)  
Facultad de Ciencias, Escuela Profesional de Ingeniería Electrónica y Telecomunicaciones  
Curso de Procesamiento Digital de Señales  
Docente Mg. Carmen Aguirre Roosevelt Yonatan  
Piura, diciembre de 2026

## Integrantes

- Meza Guerra Rodolfo Daniel
- Seminario López Christian Rodolfo
- Niño Palacios Adrián
- Medina Gonzaga Hibrain Jean Pier

## 1. Descripción general del proyecto

El prototipo adquiere la señal óptica de un dedo mediante un LED infrarrojo SY-IR53PDT de 940 nm y un fotodiodo SFH 206 K enfrentados en una pinza de transmisión, amplifica las variaciones y estima la frecuencia de pulso. También admite una excitación de banco de 1 Hz. Esta prueba produjo una lectura de 60 BPM. En 120 pares de lecturas simultáneas de tres participantes, el error absoluto medio frente al oxímetro fue de 1,94 BPM. En 115 pares, la diferencia absoluta fue de hasta 5 BPM. Estas pruebas son de alcance académico. Proyecto académico de un solo canal, sin medición de SpO₂.

## 2. Hardware y acondicionamiento de señal

Dos MCP6002 acondicionan la señal. La carpeta hardware contiene el proyecto PDS_I de KiCad. R3 de 100 kΩ convierte la corriente del fotodiodo en tensión. U3A genera la referencia de TP1 a partir del divisor R1/R2. U3B reproduce la entrada en TP2. U1A acopla y amplifica con ganancia 11. U1B incorpora el pasabajos y la ganancia regulable. Las frecuencias de los polos son 0,498 y 4,98 Hz. Ajuste de banco comunicado de RV1 de 17,23 kΩ.

Con la alimentación desconectada, identificar los pines por número en el archivo PDS_I.kicad_pcb. Revisar la correspondencia física antes de conectar.

| Conector | Función |
|---|---|
| J2.1 y J2.2 | GND común y 3,3 V de la Nucleo. Seleccionar esta alimentación en SW1 para la prueba. |
| J1.1, J1.2 y J1.3 | GND, entrada V_RAW y 3,3 V respectivamente. |
| J5.1 | OUT (TP3) hacia PA0/A0. J5.2 está sin asignar en el diseño. |
| PA4/A2 | DAC1 hacia J1.2 solo en prueba eléctrica, con el sensor desconectado de la entrada. |

Para probar el sensor, retirar A2 de J1.2 antes de conectar la salida óptica. Mantener GND común. El DAC sigue generando internamente. El selector de señal permite elegir entre el DAC y el sensor. La alimentación por batería de la PCB no garantiza aislamiento del USB. Antes de una prueba con personas se debe verificar el aislamiento del conjunto y evitar el contacto eléctrico con el dedo.

## 3. Firmware del STM32

En firmware/Core/Src/main.c se programa ADC1 de 12 bits por consulta cada 10 ms nominales. SysTick actualiza DAC1 cada 1 ms con 1000 valores por periodo. El filtrado utiliza media móvil de cuatro muestras, seguimiento de fondo y suavizado exponencial. LPUART1 usa 115200 baudios y 8N1. Se envían T en ms, ADC, FILT, BPM y DAC. El código DAC es una consigna.

El programa principal está en [main.c](firmware/Core/Src/main.c). El proyecto incluye el archivo de enlace, el arranque y los controladores HAL, CMSIS y BSP. La salida del ADC llega al monitor a través del puerto virtual ST-LINK.

## 4. Aplicación de PC

[Monitor PPG V3](pc/monitor_ppg_v3_csv.py) utiliza las marcas de tiempo y el ADC crudo. Estima el nivel de fondo, suaviza la onda y detecta valles. Comprueba la regularidad de los intervalos antes de mostrar el pulso. La interfaz permite observar la señal y exportar CSV. [fft_v3.py](pc/fft_v3.py) calcula el espectro del registro. La banda global de potencia puede incluir deriva e interferencia.

## 5. Requisitos de reproducción

| Elemento | Versión o configuración de referencia |
|---|---|
| Plataforma | Windows, NUCLEO-G474RE, ST-LINK y cable USB de datos |
| Compilación | xPack GNU Arm Embedded GCC 15.2.1 con objcopy y size |
| Programación | STM32CubeProgrammer por ST-LINK |
| Python | 3.14 con Tkinter |
| Bibliotecas | NumPy 2.5.4, Matplotlib 3.11.2, SciPy 1.18.1 y pySerial 3.5 |
| Simulación | Proteus 8 Professional con modelo MCP6002 |
| Diseño de PCB | KiCad 10 |

### Preparación y compilación

Desde la raíz del proyecto en PowerShell, con arm-none-eabi-gcc en PATH, ejecutar estos comandos.

~~~powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe firmware/build_vscode.py
~~~

Si GCC está fuera de PATH, añadir al último comando la opción --gcc seguida de la ruta completa al ejecutable entre comillas. El archivo de salida es firmware/build_vscode/PPG_G474RE_DAC.hex. Para cargarlo, conectar la placa por ST-LINK, seleccionar el archivo HEX en STM32CubeProgrammer y programar la memoria. Esta operación sustituye el firmware anterior.

### Ejecución del monitor

~~~powershell
.\.venv\Scripts\python.exe pc/monitor_ppg_v3_csv.py
~~~

Cerrar otras aplicaciones que ocupen el puerto serie. Elegir el COM de la Nucleo, conectar e iniciar la medición. Para el ensayo de banco, seleccionar DAC. Para la medición óptica, seleccionar SENSOR y mantener el dedo inmóvil. Para exportar, pulsar Detener y elegir «Guardar T, ADC y FFT» en Archivo.

### Simulación analógica

Abrir [PPG-PDS1-V2](simulacion/proteus/PPG-PDS1-V2.pdsprj) en Proteus y ejecutar la simulación. La fuente ISINE de 50 nA a 1,25 Hz representa una fotocorriente de prueba. Observar la primera etapa en el osciloscopio virtual. La frecuencia de esta prueba equivale a 75 ciclos/min. El ensayo físico del DAC usa 1 Hz.

### Pruebas en computadora sin conectar la Nucleo

~~~powershell
.\.venv\Scripts\python.exe pc/prueba_detector_v3.py
.\.venv\Scripts\python.exe analisis/ppg_design.py --out analisis/resultados
.\.venv\Scripts\python.exe analisis/cadena.py
~~~

La primera prueba comprueba el detector con señales sintéticas. Las siguientes comparan el FIR Hamming de 801 coeficientes, el IIR Butterworth de cuarto orden y la cadena del firmware. Los filtros de referencia se evalúan en computadora. La placa ejecuta una media móvil y etapas recursivas.

El informe y los registros individuales se entregan por separado. Los componentes de terceros conservan sus licencias y avisos de autoría.
