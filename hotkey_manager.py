import os
import sys
import json
import subprocess
import threading
import time
import ctypes
import datetime

try:
    import keyboard
except ImportError:
    keyboard = None

try:
    import mss
except ImportError:
    mss = None

import file_watcher

_current_hotkey = None
_cfg_path = None
_lock = threading.Lock()

user32 = ctypes.windll.user32

if getattr(sys, 'frozen', False):
    _APP_DIR = os.path.dirname(sys.executable)
else:
    _APP_DIR = os.path.dirname(os.path.abspath(__file__))

LOG_FILE = os.path.join(_APP_DIR, 'hotkey.log')


def _screenshot_filename():
    """生成带时间戳的截图文件名"""
    ts = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
    return f'screenshot_{ts}.png'


def _log(msg):
    """同时写控制台和日志文件，方便排查热键问题"""
    ts = datetime.datetime.now().strftime('%H:%M:%S.%f')[:-3]
    line = f"[{ts}] {msg}"
    print(line)
    try:
        with open(LOG_FILE, 'a', encoding='utf-8') as f:
            f.write(line + '\n')
    except Exception:
        pass


def _find_cs2_window():
    hwnd = user32.FindWindowW(None, "Counter-Strike 2")
    if hwnd and user32.IsWindowVisible(hwnd):
        return hwnd
    return None


def _is_perfect_world_running():
    hwnd = user32.FindWindowW(None, "perfectworldarena.exe")
    return hwnd != 0


def _take_screenshot():
    """使用 mss 全屏截图，保存到项目内 screenshots/ 目录"""
    if not mss:
        _log("截图失败: mss 库未安装")
        return None
    try:
        screenshot_path = os.path.join(file_watcher.SCREENSHOT_DIR, _screenshot_filename())
        _log(f"截图目标路径: {screenshot_path}")
        _log(f"截图目录存在: {os.path.isdir(file_watcher.SCREENSHOT_DIR)}")
        with mss.mss() as sct:
            monitors = sct.monitors
            _log(f"检测到 {len(monitors)} 个显示器")
            sct.shot(output=screenshot_path, mon=-1)
        if os.path.exists(screenshot_path):
            size = os.path.getsize(screenshot_path)
            _log(f"截图成功: {screenshot_path} ({size} bytes)")
            return screenshot_path
        else:
            _log("截图失败: mss.shot 执行后文件不存在")
            return None
    except Exception as e:
        _log(f"截图异常: {type(e).__name__}: {e}")
        return None


_running = False


def _hotkey_callback():
    """一键完成：截图 → 激活CS2 → 执行VBS（截图存到文件夹，手动采集入库）"""
    global _running
    if _running:
        _log("热键防重入: 跳过")
        return
    _running = True

    try:
        _log("===== 热键触发 =====")

        pw_running = _is_perfect_world_running()
        cs2_hwnd = _find_cs2_window()
        _log(f"完美平台运行: {pw_running}, CS2窗口: {cs2_hwnd}")

        if pw_running and not cs2_hwnd:
            _log("退出: 游戏未运行或不在CS2中")
            return

        hwnd = cs2_hwnd
        if not hwnd:
            _log("退出: CS2 未检测到")
            return

        with _lock:
            cfg_path = _cfg_path

        _log(f"cfg_path: {cfg_path or '(空)'}")
        if not cfg_path:
            _log("退出: cfg_path 未配置")
            return

        # 1. 先截图（避免拍到后续 VBS 控制台）
        _log("步骤1: 开始截图...")
        screenshot_path = _take_screenshot()
        if not screenshot_path:
            _log("退出: 截图失败")
            return

        # 2. 激活 CS2 窗口
        _log("步骤2: 激活CS2窗口")
        user32.SetForegroundWindow(hwnd)
        time.sleep(0.1)

        # 3. 执行 VBS（写入坐标到 cfg 文件）
        _log("步骤3: 执行VBS...")
        vbs_path = os.path.join(cfg_path, 'teleport_script_executable.vbs')
        if not os.path.exists(vbs_path):
            _log(f"退出: VBS 不存在: {vbs_path}")
            return

        subprocess.Popen(
            ['cscript', '//Nologo', vbs_path],
            creationflags=subprocess.CREATE_NO_WINDOW
        )
        _log("VBS 已执行，截图已保存到文件夹，等待手动采集")
        _log("===== 热键流程结束 =====")
    finally:
        _running = False


def _bind(hotkey):
    global _current_hotkey
    if not keyboard:
        return False
    if _current_hotkey:
        try:
            keyboard.unhook_all()
        except Exception:
            pass
        _current_hotkey = None
    try:
        keyboard.add_hotkey(hotkey, _hotkey_callback, suppress=False)
        _current_hotkey = hotkey
        print(f"[Hotkey] bound to: {hotkey}")
        return True
    except Exception as e:
        print(f"[Hotkey] bind failed: {e}")
        return False


def update_hotkey(hotkey):
    return _bind(hotkey)


def update_cfg_path(cfg_path):
    global _cfg_path
    with _lock:
        _cfg_path = cfg_path


def start():
    global _cfg_path
    if not keyboard:
        print("[Hotkey] keyboard library not installed")
        return False
    if not mss:
        print("[Hotkey] mss library not installed, screenshot disabled")
    config_file = os.path.join(_APP_DIR, 'config.json')
    if os.path.exists(config_file):
        with open(config_file, 'r', encoding='utf-8') as f:
            config = json.load(f)
    else:
        config = {}
    _cfg_path = config.get('cfg_path', '')
    hotkey = config.get('hotkey', '-')
    if hotkey:
        return _bind(hotkey)
    return False
