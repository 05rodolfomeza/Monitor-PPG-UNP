"""Build from command line: python build_firmware.py --gcc PATH_TO_arm-none-eabi-gcc.exe"""
import argparse,subprocess,pathlib,shutil
p=pathlib.Path(__file__).resolve().parent
ap=argparse.ArgumentParser();ap.add_argument('--gcc',default=shutil.which('arm-none-eabi-gcc'));a=ap.parse_args()
if not a.gcc: ap.error('Indica --gcc con la ruta a arm-none-eabi-gcc.exe')
gcc=pathlib.Path(a.gcc);out=p/'build_vscode';out.mkdir(exist_ok=True)
incs=['Core/Inc','Drivers/STM32G4xx_HAL_Driver/Inc','Drivers/STM32G4xx_HAL_Driver/Inc/Legacy','Drivers/BSP/STM32G4xx_Nucleo','Drivers/CMSIS/Device/ST/STM32G4xx/Include','Drivers/CMSIS/Include']
flags=['-mcpu=cortex-m4','-mthumb','-mfpu=fpv4-sp-d16','-mfloat-abi=hard','-Os','-g3','-ffunction-sections','-fdata-sections','-Wall','-Wextra','-DUSE_NUCLEO_64','-DUSE_HAL_DRIVER','-DSTM32G474xx']+['-I'+str(p/x) for x in incs]
sources=list((p/'Core/Src').glob('*.c'))+list((p/'Drivers/STM32G4xx_HAL_Driver/Src').glob('*.c'))+list((p/'Drivers/BSP/STM32G4xx_Nucleo').glob('*.c'))+list((p/'Core/Startup').glob('*.s'))
objects=[]
for i,src in enumerate(sources):
 obj=out/(src.stem+'.o');objects.append(str(obj))
 subprocess.run([str(gcc),*flags,'-c',str(src),'-o',str(obj)],check=True)
elf=out/'PPG_G474RE_DAC.elf'
subprocess.run([str(gcc),*flags,*objects,'-T'+str(p/'STM32G474RETX_FLASH.ld'),'--specs=nano.specs','--specs=nosys.specs','-Wl,--gc-sections','-Wl,-Map='+str(out/'PPG_G474RE_DAC.map'),'-lm','-o',str(elf)],check=True)
for fmt,ext in [('binary','bin'),('ihex','hex')]:
 subprocess.run([str(gcc.with_name('arm-none-eabi-objcopy.exe')),'-O',fmt,str(elf),str(elf.with_suffix('.'+ext))],check=True)
subprocess.run([str(gcc.with_name('arm-none-eabi-size.exe')),str(elf)],check=True)
print('Firmware generado:',elf)
