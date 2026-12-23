"""电脑端：只读检查 + 离线自测 + 安装手势贪吃蛇（沿用 fresh_lens / rehab_coach 约定）。

用法（在开发包根目录执行）：
  python -B gesture_snake/install.py check      # 只读核对本地文件、id 与语法（不连设备）
  python -B gesture_snake/install.py selftest   # 跑 test_local.py 离线逻辑测试（不连设备、不联网）
  python -B gesture_snake/install.py install    # 核对后输入 yes 安装并刷新首页
  python -B gesture_snake/install.py update     # 已安装时更新三件套并刷新首页
"""
import base64
import json
import shlex
import struct
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / 'skills/maixpy/scripts'))

APP_ID = 'gesture_snake'
APP_NAME = '手势贪吃蛇'

PRE = r'''
import base64, json, sys, os, pathlib, platform, stat, subprocess, time
from pathlib import Path
apps = Path('/maixapp/apps')
refresh = apps / 'gen_app_info.py'
app = apps / '__APP_ID__'
busy = Path('/maixapp/modelbest/run/busy')
def check(ok, msg):
    if not ok:
        raise SystemExit(msg)
check(platform.machine() == 'aarch64' and apps.is_dir() and os.geteuid() == 0,
      '目标不是预期的 PineaCAM，或未用 root 登录。未执行操作。')
'''.replace('__APP_ID__', APP_ID)

STATUS = r'''
print('目标为 aarch64，已找到 /maixapp/apps。')
print('首页刷新脚本', '可用' if refresh.is_file() else '未找到')
print('应用目录', '已存在，未覆盖' if app.exists() or app.is_symlink() else '可新建')
print('资源标记', '已占用，请先结束其他应用' if busy.exists() else '无')
'''

INSTALL = r'''
check(refresh.is_file(), '缺少首页刷新脚本，已停止。')
check(not app.exists() and not app.is_symlink(), '同名目录已存在，未覆盖。请先确认旧版本，必要时手动备份移出。')
check(not busy.exists(), '设备忙，请先退出其他程序。')
data = json.load(sys.stdin)
names = {'main.py', 'icon.png', 'app.yaml'}
check(set(data) == names, '文件清单不匹配。')
files = {name: base64.b64decode(data[name], validate=True) for name in names}
check(files['app.yaml'].splitlines()[0] == b'id: __APP_ID__', '元数据不匹配。')
check(files['icon.png'].startswith(b'\x89PNG'), '图标不是 PNG。')
compile(files['main.py'], 'main.py', 'exec')
def rebuild():
    result = subprocess.run([sys.executable, str(refresh)], cwd=apps, capture_output=True, timeout=30)
    return result.returncode == 0
app.mkdir(mode=0o755)
try:
    for name, chunk in files.items():
        with (app / name).open('xb') as f:
            f.write(chunk)
        check((app / name).read_bytes() == chunk, '文件写入校验失败。')
    check(rebuild(), '首页刷新失败，撤回本次安装。')
except BaseException:
    for name in names:
        path = app / name
        if path.is_file() and not path.is_symlink() and path.read_bytes() == files[name]:
            path.unlink()
    try:
        app.rmdir()
    except OSError:
        pass
    try:
        rebuild()
    except Exception:
        pass
    raise
print('已新建 __APP_ID__（main.py / app.yaml / icon.png），核对文件并刷新首页列表。')
'''.replace('__APP_ID__', APP_ID)

UPDATE = r'''
check(refresh.is_file(), '缺少首页刷新脚本，已停止。')
check(app.is_dir() and not app.is_symlink(), '应用目录不存在，请先执行 install。')
meta = (app / 'app.yaml').read_text(errors='replace').splitlines()
check(bool(meta) and meta[0] == 'id: __APP_ID__', '目标目录不是本应用，未覆盖。')
check(not busy.exists(), '设备忙，请先退出应用再更新。')
data = json.load(sys.stdin)
names = {'main.py', 'icon.png', 'app.yaml'}
check(set(data) == names, '文件清单不匹配。')
files = {name: base64.b64decode(data[name], validate=True) for name in names}
check(files['app.yaml'].splitlines()[0] == b'id: __APP_ID__', '元数据不匹配。')
check(files['icon.png'].startswith(bytes([137, 80, 78, 71])), '图标不是 PNG。')
compile(files['main.py'], 'main.py', 'exec')
def rebuild():
    result = subprocess.run([sys.executable, str(refresh)], cwd=apps, capture_output=True, timeout=30)
    return result.returncode == 0
backup = {}
for name in names:
    src = app / name
    if src.is_file():
        backup[name] = src.read_bytes()
try:
    for name, chunk in files.items():
        tmp = app / (name + '.new')
        with tmp.open('wb') as f:
            f.write(chunk)
        check(tmp.read_bytes() == chunk, '写入校验失败。')
        os.replace(tmp, app / name)
    check(rebuild(), '首页刷新失败，已回滚。')
except BaseException:
    for name, old in backup.items():
        with (app / name).open('wb') as f:
            f.write(old)
    try:
        rebuild()
    except Exception:
        pass
    raise
print('已更新 __APP_ID__ 并刷新首页列表。')
'''.replace('__APP_ID__', APP_ID)


def package():
    files = {}
    for name in ('main.py', 'app.yaml', 'icon.png'):
        path = HERE / name
        if path.is_symlink() or not path.is_file():
            sys.exit('缺少 %s，三件套不完整。' % name)
        raw = path.read_bytes()
        if name == 'main.py':
            compile(raw, 'main.py', 'exec')
        elif name == 'app.yaml':
            meta = raw.decode('utf-8').splitlines()
            ids = [s for s in meta if s.strip().startswith('id:')]
            if not meta or meta[0] != ('id: ' + APP_ID) or ids != ['id: ' + APP_ID] or 'icon: icon.png' not in meta:
                sys.exit('app.yaml 的 id 或图标不匹配。')
        elif name == 'icon.png':
            if len(raw) < 24 or not raw.startswith(b'\x89PNG\r\n\x1a\n') or 0 in struct.unpack('>II', raw[16:24]):
                sys.exit('icon.png 不是有效 PNG。')
        files[name] = base64.b64encode(raw).decode('ascii')
    return json.dumps(files).encode()


def call(dev, script, data=b''):
    from maixpy_skill.ssh import ssh_command, command_env
    args = ssh_command(dev, 'python3 -c ' + shlex.quote(PRE + script))
    args = ['StrictHostKeyChecking=yes' if a == 'StrictHostKeyChecking=accept-new' else a for a in args]
    result = subprocess.run(args, input=data, env=command_env(dev), timeout=90)
    if result.returncode:
        sys.exit('未完成，请检查上面的提示。')


def selftest():
    result = subprocess.run([sys.executable, '-B', str(HERE / 'test_local.py')])
    if result.returncode:
        sys.exit('selftest 失败，请查看上面的输出。')
    print('selftest OK：离线逻辑测试全部通过（电脑端，未连设备、未联网）。')


def main():
    action = sys.argv[1] if len(sys.argv) > 1 else 'check'
    if action == 'selftest':
        selftest()
        return
    if action == 'check':
        package()
        print('已核对 main.py / app.yaml / icon.png，id、PNG 文件头与 Python 语法检查通过。仅检查电脑文件。')
        return
    if action not in ('install', 'update'):
        sys.exit('用法: install.py check|selftest|install|update')
    from maixpy_skill.config import get_device, ConfigError
    try:
        dev = get_device(cwd=ROOT)
    except ConfigError:
        sys.exit('请先在开发包根目录配置设备。')
    if dev.device_class != 'maixcam2' or dev.user != 'root':
        sys.exit('请选择 root 用户和 maixcam2 机型。')
    print('目标设备', dev.host, flush=True)
    call(dev, STATUS)
    if '--yes' not in sys.argv:
        verb = '新增' if action == 'install' else '更新'
        if input('%s应用 %s（%s）并刷新首页，核对目标后输入 yes 继续 ' % (verb, APP_NAME, APP_ID)).strip() != 'yes':
            sys.exit('已取消。')
    call(dev, INSTALL if action == 'install' else UPDATE, package())


if __name__ == '__main__':
    main()
