import os
import sys
import re
import glob
import time
import db

CFG_FILE = None

if getattr(sys, 'frozen', False):
    # 打包为 exe 时，目录取 exe 所在位置（用户可见）
    PROJECT_DIR = os.path.dirname(sys.executable)
else:
    # 脚本运行时，取脚本所在目录
    PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))

SCREENSHOT_DIR = os.path.join(PROJECT_DIR, 'screenshots')

def init(cfg_file):
    global CFG_FILE
    CFG_FILE = cfg_file
    os.makedirs(SCREENSHOT_DIR, exist_ok=True)
    print(f"截图目录: {SCREENSHOT_DIR}")

def set_paths(cfg_file, screenshot_dir=None):
    global CFG_FILE
    CFG_FILE = cfg_file
    os.makedirs(SCREENSHOT_DIR, exist_ok=True)

def parse_position_data(content):
    pattern = r'map:\s*(\w+)\s+pos:\s*([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+ang:\s*([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)'
    match = re.match(pattern, content.strip())
    if match:
        return {
            'map_name': match.group(1),
            'pos_x': float(match.group(2)),
            'pos_y': float(match.group(3)),
            'pos_z': float(match.group(4)),
            'ang_pitch': float(match.group(5)),
            'ang_yaw': float(match.group(6)),
            'ang_roll': float(match.group(7))
        }
    return None

def get_latest_screenshot():
    if not SCREENSHOT_DIR:
        return None
    
    image_extensions = ['*.png', '*.jpg', '*.jpeg', '*.gif', '*.bmp', '*.tiff', '*.webp']
    all_images = []
    
    for ext in image_extensions:
        pattern = os.path.join(SCREENSHOT_DIR, ext)
        all_images.extend(glob.glob(pattern))
    
    if not all_images:
        return None
    
    all_images.sort(key=os.path.getmtime, reverse=True)
    return all_images[0]

def read_position():
    if not CFG_FILE or not os.path.exists(CFG_FILE):
        return None, "位置文件不存在"
    
    for attempt in range(3):
        try:
            fd = os.open(CFG_FILE, os.O_RDONLY | os.O_BINARY | getattr(os, 'O_SHARE_DELETE', 0) | getattr(os, 'O_SHARE_READ', 0) | getattr(os, 'O_SHARE_WRITE', 0))
            try:
                with os.fdopen(fd, 'r', encoding='utf-8') as f:
                    content = f.read()
            except:
                os.close(fd)
                raise
            
            position = parse_position_data(content)
            if position:
                return position, None
            return None, "无法解析位置数据"
        except PermissionError:
            if attempt < 2:
                time.sleep(0.2)
                continue
            return None, "位置文件被占用，请稍后重试"
        except Exception as e:
            return None, f"读取位置文件失败: {e}"

def collect_one_prop():
    position, pos_error = read_position()
    if not position:
        return {'success': False, 'message': pos_error}

    if position['map_name'].lower() == 'unknown':
        return {'success': False, 'message': '地图名识别为 unknown，游戏内数据未正确获取，请确认 cfg 文件内容'}

    screenshot_path = get_latest_screenshot()
    if not screenshot_path:
        return {'success': False, 'message': '未找到截图文件'}

    try:
        with open(screenshot_path, 'rb') as f:
            image_data = f.read()

        map_name = position['map_name']
        pos_x = position['pos_x']
        pos_y = position['pos_y']
        pos_z = position['pos_z']

        parent_id = db.find_matching_station(map_name, pos_x, pos_y, pos_z, tolerance=10)

        if parent_id:
            print(f"找到匹配站点 ID: {parent_id}，创建为瞄点")
        else:
            print("未找到匹配站点，创建为新站点")

        success, result = db.add_prop(
            map_name=map_name,
            pos_x=pos_x,
            pos_y=pos_y,
            pos_z=pos_z,
            ang_pitch=position['ang_pitch'],
            ang_yaw=position['ang_yaw'],
            ang_roll=position['ang_roll'],
            image_data=image_data,
            image_filename=os.path.basename(screenshot_path),
            parent_id=parent_id
        )

        if success:
            os.remove(screenshot_path)
            is_station = parent_id is None
            prop_type = "瞄点" if parent_id else "站点"
            message = f"保存成功（{prop_type}），ID: {result}"
            print(f"[OK] {message}")
            print(f"已删除原截图文件: {screenshot_path}")
            return {
                'success': True,
                'message': message,
                'map_name': map_name,
                'prop_id': result,
                'is_station': is_station
            }
        else:
            print(f"[FAIL] 保存失败: {result}")
            return {'success': False, 'message': f"保存失败: {result}"}

    except Exception as e:
        print(f"处理截图失败: {e}")
        return {'success': False, 'message': f"处理截图失败: {e}"}

if __name__ == "__main__":
    db.init_database()

    print("=" * 60)
    print("  CS2 道具手动采集器")
    print("=" * 60)
    print(f"位置文件: {CFG_FILE}")
    print(f"截图目录: {SCREENSHOT_DIR}")
    print("=" * 60)

    result = collect_one_prop()
    if result.get('success'):
        print(f"[OK] {result['message']}")
    else:
        print(f"[FAIL] {result['message']}")
