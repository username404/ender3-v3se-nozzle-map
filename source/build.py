#!/usr/bin/env python3
"""
Build NM1g.bin from source. Linux x86-64, Python 3.8+, git. No PlatformIO.

    python3 build.py [work_dir]

Downloads (once) the compiler, the libraries and navaismo/Ender-3V3-SE v1.1.0, applies
nozzle-map.patch, compiles with the flags of the env STM32F103RET6_creality and compares
the result with ../firmware/NM1g.bin. The build is reproducible, the hashes must be equal.
"""
import concurrent.futures as cf, glob, hashlib, os, subprocess, sys, tarfile, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, 'work'))
EPOCH = '1798635600'  # 2026-12-30 13:00:00 UTC, the date printed by M115
GCC_URL = ('https://github.com/xpack-dev-tools/arm-none-eabi-gcc-xpack/releases/download/'
           'v7.3.1-1.2/xpack-arm-none-eabi-gcc-7.3.1-1.2-linux-x64.tgz')
REPOS = {
    'marlin':          ('https://github.com/navaismo/Ender-3V3-SE',              'fe8e437023e3490e2f32fb9aa30e756f80afba12'),
    'maple':           ('https://github.com/rogerclarkmelbourne/Arduino_STM32',  'de925dc2ac5f8ba7c85b721098b8e34d2888e6b9'),
    'SoftwareSerialM': ('https://github.com/FYSETC/SoftwareSerialM',             '77d27414920f1b498a5136c19d4ecca42d41591f'),
    'TMCStepper':      ('https://github.com/teemuatlut/TMCStepper',              'c425c40f0adfa24c1c21ce7d6428bcffc2c921ae'),
}

def run(*c, cwd=None):
    subprocess.run(c, cwd=cwd, check=True)

def fetch():
    os.makedirs(WORK, exist_ok=True)
    for name, (url, rev) in REPOS.items():
        d = os.path.join(WORK, name)
        if os.path.isdir(d + '/.git') and subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=d, capture_output=True, text=True).stdout.strip() == rev:
            continue
        print('fetch', name, flush=True)
        run('git', 'init', '-q', d)
        run('git', 'fetch', '-q', '--depth', '1', url, rev, cwd=d)
        run('git', '-c', 'advice.detachedHead=false', 'checkout', '-q', '-f', 'FETCH_HEAD', cwd=d)
    d = os.path.join(WORK, 'marlin')
    run('git', 'reset', '-q', '--hard', REPOS['marlin'][1], cwd=d)
    run('git', 'clean', '-fdq', cwd=d)
    run('git', 'apply', os.path.join(HERE, 'nozzle-map.patch'), cwd=d)
    if not glob.glob(WORK + '/gcc/**/bin/arm-none-eabi-gcc', recursive=True):
        print('fetch arm-none-eabi-gcc 7.3.1', flush=True)
        tgz = os.path.join(WORK, 'gcc.tgz')
        urllib.request.urlretrieve(GCC_URL, tgz)
        with tarfile.open(tgz) as t:
            t.extractall(WORK + '/gcc', **({'filter': 'data'} if hasattr(tarfile, 'data_filter') else {}))
        os.remove(tgz)

fetch()
SRC, OUT, M = WORK + '/marlin', WORK + '/out', WORK + '/maple/STM32F1'
V = M + '/variants/generic_stm32f103r'
G = glob.glob(WORK + '/gcc/**/bin/arm-none-eabi-gcc', recursive=True)[0][:-3]
os.makedirs(OUT, exist_ok=True)
ENV = {**os.environ, 'SOURCE_DATE_EPOCH': EPOCH, 'LC_ALL': 'C'}

# GCC 7 refuses "static inline __always_inline" of the Marlin serial driver without this
FIX = OUT + '/always_inline.h'
open(FIX, 'w').write('#include <sys/cdefs.h>\n#undef __always_inline\n#define __always_inline __attribute__((__always_inline__))\n')

LIBS = [p for p in [M + '/libraries/EEPROM', M + '/libraries/Servo/src', M + '/libraries/Wire', M + '/libraries/Wire/utility',
                    M + '/libraries/SDIO/src', M + '/libraries/USBComposite', M + '/libraries/STM32ADC/src', M + '/libraries/STM32ADC/src/utility',
                    WORK + '/SoftwareSerialM', WORK + '/SoftwareSerialM/src', WORK + '/TMCStepper/src', WORK + '/TMCStepper/src/source'] if os.path.isdir(p)]
INC = [SRC, SRC + '/Marlin', SRC + '/include', SRC + '/Marlin/src/HAL/STM32F1', M + '/cores/maple', M + '/cores/maple/avr',
       M + '/system/libmaple', M + '/system/libmaple/include', M + '/system/libmaple/stm32f1/include',
       M + '/system/libmaple/usb/stm32f1', M + '/system/libmaple/usb/usb_lib', V] + LIBS
DEF = ['DEBUG_LEVEL=DEBUG_NONE', 'BOARD_generic_stm32f103r', 'VECT_TAB_ADDR=0x08007000', 'ERROR_LED_PORT=GPIOB', 'ERROR_LED_PIN=1',
       'F_CPU=72000000L', 'ARDUINO=10808', 'ARDUINO_ARCH_STM32F1', 'ARDUINO_ARCH_STM32', 'ARDUINO_GENERIC_STM32F103R', 'MCU_STM32F103RE',
       '__STM32F1__', 'STM32F1', 'STM32F103xE', 'CONFIG_MAPLE_MINI_NO_DISABLE_DEBUG=1', 'USART_RX_BUF_SIZE=128', 'USART_TX_BUF_SIZE=64',
       'TEMP_TIMER_CHAN=4', '__MARLIN_FIRMWARE__', 'NDEBUG', 'TARGET_STM32F1', 'PLATFORMIO=60116']
CPU = ['-Os', '-mcpu=cortex-m3', '-mthumb']
C = ['-g3', *CPU, '-march=armv7-m', '-ffunction-sections', '-fdata-sections', '-nostdlib', '--param', 'max-inline-insns-single=500', '-fsigned-char',
     '-fno-move-loop-invariants', '-fno-strict-aliasing', '--specs=nano.specs', '--specs=nosys.specs', '-MMD', '-MP', '-fmax-errors=5', '-w']
CXX = ['-std=gnu++14', '-fno-rtti', '-fno-exceptions', '-fabi-version=0', '-fno-use-cxa-atexit', '-fno-threadsafe-statics', '-Wno-register']

def compile_one(s):
    o = OUT + '/' + hashlib.md5(os.path.relpath(s, WORK).encode()).hexdigest()[:12] + '_' + os.path.basename(s) + '.o'
    if s.endswith('.S'):   c = [G + 'gcc', '-x', 'assembler-with-cpp', *C]
    elif s.endswith('.c'): c = [G + 'gcc', '-std=gnu11', *C]
    else:                  c = [G + 'g++', *C, *CXX]
    if s.endswith('STM32F1/MarlinSerial.cpp'): c += ['-include', FIX]
    p = subprocess.run(c + ['-D' + d for d in DEF] + ['-I' + i for i in INC] + ['-c', s, '-o', o], capture_output=True, text=True, env=ENV)
    return o, p.returncode, s + '\n' + p.stderr[:1500]

# The order matters: the linker keeps the first copy of every weak function
files = [os.path.join(WORK, l) for l in open(HERE + '/sources.txt').read().split()]
print('compile', len(files), 'files', flush=True)
with cf.ThreadPoolExecutor(os.cpu_count()) as ex: res = list(ex.map(compile_one, files))
bad = [r for r in res if r[1]]
if bad: sys.exit('\n'.join(b[2] for b in bad[:10]))
elf, binary = OUT + '/firmware.elf', OUT + '/firmware.bin'
subprocess.run([G + 'g++', *CPU, '-ffreestanding', '--specs=nano.specs', '--specs=nosys.specs', '-u_printf_float', '-Wl,--gc-sections',
                '-Wl,-T' + SRC + '/buildroot/share/PlatformIO/ldscripts/creality.ld', '-L' + V + '/ld', '-Wl,-Map,' + OUT + '/output.map',
                '-Wl,--check-sections', '-Wl,--unresolved-symbols=report-all', '-Wl,--warn-common', '-o', elf, *[r[0] for r in res],
                '-Wl,--start-group', '-lgcc', '-lm', '-lc', '-lstdc++', '-Wl,--end-group'], check=True, env=ENV)
subprocess.run([G + 'objcopy', '-O', 'binary', elf, binary], check=True)
sha = lambda p: hashlib.sha256(open(p, 'rb').read()).hexdigest()
ref = os.path.join(HERE, '..', 'firmware', 'NM1g.bin')
print(binary, os.path.getsize(binary), 'bytes\nsha256', sha(binary))
if os.path.exists(ref): print('identical to firmware/NM1g.bin' if sha(ref) == sha(binary) else 'DIFFERS from firmware/NM1g.bin ' + sha(ref))
