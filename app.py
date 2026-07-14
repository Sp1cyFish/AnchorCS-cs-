import os
import sys
import json
import shutil
import base64
from flask import Flask, jsonify, request, render_template, send_file, Response, make_response
import db
import file_watcher
import hotkey_manager
import packager

app = Flask(__name__)

if getattr(sys, 'frozen', False):
    _APP_DIR = os.path.dirname(sys.executable)
else:
    _APP_DIR = os.path.dirname(os.path.abspath(__file__))

CONFIG_FILE = os.path.join(_APP_DIR, 'config.json')
DEFAULT_CONFIG = {
    'cs2_path': '',
    'cfg_path': '',
    'hotkey': '-',
    'first_run': True
}

def get_app_path():
    if hasattr(sys, '_MEIPASS'):
        return sys._MEIPASS
    return os.path.dirname(os.path.abspath(__file__))

def load_config():
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    return DEFAULT_CONFIG.copy()

def save_config(config):
    with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
        json.dump(config, f, indent=2)

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/icon/<filename>')
def serve_icon(filename):
    return send_file(os.path.join(get_app_path(), 'icon', filename))

@app.route('/favicon.ico')
def favicon():
    ico_path = os.path.join(get_app_path(), 'cs_tool.ico')
    if os.path.exists(ico_path):
        return send_file(ico_path, mimetype='image/x-icon')
    return '', 204

@app.route('/api/config')
def get_config():
    config = load_config()
    return jsonify({'config': config})

@app.route('/api/config', methods=['POST'])
def update_config():
    data = request.get_json()

    cs2_path = data.get('cs2_path', '')
    if cs2_path:
        cs2_dir = os.path.dirname(os.path.dirname(os.path.dirname(cs2_path)))
        cfg_path = os.path.join(cs2_dir, 'game', 'csgo', 'cfg')
    else:
        cfg_path = ''

    new_config = {
        'cs2_path': cs2_path,
        'cfg_path': cfg_path,
        'hotkey': data.get('hotkey', '-'),
        'first_run': False
    }

    save_config(new_config)

    file_watcher.set_paths(os.path.join(cfg_path, 'teleport_script_setpos.cfg'))

    hotkey_manager.update_hotkey(new_config.get('hotkey', '-'))
    hotkey_manager.update_cfg_path(cfg_path)
    
    return jsonify({'success': True, 'config': new_config})

@app.route('/api/setup', methods=['POST'])
def setup():
    data = request.get_json()
    
    cs2_path = data.get('cs2_path', '').strip()
    if not cs2_path:
        return jsonify({'success': False, 'message': '请输入CS2路径'}), 400
    
    if not cs2_path.lower().endswith('cs2.exe'):
        return jsonify({'success': False, 'message': 'CS2路径必须以cs2.exe结尾'}), 400
    
    cs2_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(cs2_path))))
    csgo_path = os.path.join(cs2_dir, 'game', 'csgo')
    cfg_path = os.path.join(csgo_path, 'cfg')
    
    app_path = get_app_path()
    old_path = 'E:\\SteamLibrary\\steamapps\\common\\Counter-Strike Global Offensive\\game\\csgo'
    
    vbs_content = ''
    vbs_src = os.path.join(app_path, 'teleport_script_executable.vbs', 'teleport_script_executable.vbs')
    if os.path.exists(vbs_src):
        try:
            with open(vbs_src, 'r', encoding='utf-8') as f:
                vbs_content = f.read()
        except:
            with open(vbs_src, 'r', encoding='gbk') as f:
                vbs_content = f.read()
        
        vbs_content = vbs_content.replace(old_path, csgo_path)
    
    ps1_content = ''
    ps1_src = os.path.join(app_path, 'teleport_script_read_log.ps1', 'teleport_script_read_log.ps1')
    if os.path.exists(ps1_src):
        try:
            with open(ps1_src, 'r', encoding='utf-8') as f:
                ps1_content = f.read()
        except:
            with open(ps1_src, 'r', encoding='gbk') as f:
                ps1_content = f.read()
        
        ps1_content = ps1_content.replace(old_path, csgo_path)
    
    hotkey = data.get('hotkey', '-')

    new_config = {
        'cs2_path': cs2_path,
        'cfg_path': cfg_path,
        'hotkey': hotkey,
        'first_run': False
    }

    save_config(new_config)

    file_watcher.set_paths(os.path.join(cfg_path, 'teleport_script_setpos.cfg'))

    hotkey_manager.update_cfg_path(cfg_path)
    hotkey_manager.update_hotkey(hotkey)

    app.config['SCRIPT_CONTENTS'] = {
        'vbs': vbs_content,
        'ps1': ps1_content,
        'cfg': ''
    }

    return jsonify({
        'success': True,
        'config': new_config,
        'cfg_path': cfg_path,
        'message': '配置成功！请下载脚本文件'
    })

@app.route('/api/download_script/<filename>')
def download_script(filename):
    script_contents = app.config.get('SCRIPT_CONTENTS', {})
    
    if filename == 'teleport_script_executable.vbs':
        content = script_contents.get('vbs', '')
        mimetype = 'text/vbs'
    elif filename == 'teleport_script_read_log.ps1':
        content = script_contents.get('ps1', '')
        mimetype = 'text/plain'
    elif filename == 'teleport_script_setpos.cfg':
        content = script_contents.get('cfg', '')
        mimetype = 'text/plain'
    else:
        return jsonify({'success': False, 'message': '文件不存在'}), 404
    
    if not content and filename != 'teleport_script_setpos.cfg':
        return jsonify({'success': False, 'message': '脚本内容为空'}), 404
    
    response = make_response(content)
    response.headers['Content-Disposition'] = f'attachment; filename={filename}'
    response.headers['Content-Type'] = mimetype
    return response

@app.route('/api/maps')
def get_maps():
    maps = db.get_all_maps()
    return jsonify({'maps': maps})

@app.route('/api/props')
def get_props():
    map_name = request.args.get('map')
    tag_ids = request.args.get('tags')
    tag_list = []
    if tag_ids:
        tag_list = [int(t) for t in tag_ids.split(',') if t.strip()]
    
    props = db.get_props_by_map(map_name, tag_list)
    
    for prop in props:
        prop['created_at'] = str(prop['created_at'])
    
    return jsonify({'props': props})

@app.route('/api/props/<int:prop_id>')
def get_prop(prop_id):
    prop = db.get_prop_by_id(prop_id)
    if prop:
        prop['created_at'] = str(prop['created_at'])
        prop['updated_at'] = str(prop['updated_at'])
        return jsonify({'prop': prop})
    return jsonify({'error': '道具不存在'}), 404

@app.route('/api/image/<int:prop_id>')
def get_image(prop_id):
    image_data = db.get_image_data(prop_id)
    if image_data:
        return Response(image_data, mimetype='image/png')
    return jsonify({'error': '图片不存在'}), 404

@app.route('/api/station_image/<int:prop_id>')
def get_station_image(prop_id):
    image_data = db.get_station_image(prop_id)
    if image_data:
        return Response(image_data, mimetype='image/png')
    return jsonify({'error': '站点图片不存在'}), 404

@app.route('/api/props/<int:prop_id>/station_image', methods=['POST'])
def upload_station_image(prop_id):
    if 'file' not in request.files:
        return jsonify({'success': False, 'message': '未上传文件'}), 400
    
    file = request.files['file']
    if file.filename == '':
        return jsonify({'success': False, 'message': '文件名不能为空'}), 400
    
    if file:
        image_data = file.read()
        success, message = db.update_station_image(prop_id, image_data, file.filename)
        return jsonify({'success': success, 'message': message})
    
    return jsonify({'success': False, 'message': '上传失败'}), 400

@app.route('/api/props/<int:prop_id>/image', methods=['PUT'])
def update_prop_image(prop_id):
    if 'file' not in request.files:
        return jsonify({'success': False, 'message': '未上传文件'}), 400
    
    file = request.files['file']
    if file.filename == '':
        return jsonify({'success': False, 'message': '文件名不能为空'}), 400
    
    if file:
        image_data = file.read()
        success, message = db.update_prop_image(prop_id, image_data, file.filename)
        return jsonify({'success': success, 'message': message})
    
    return jsonify({'success': False, 'message': '上传失败'}), 400

@app.route('/api/props/<int:prop_id>', methods=['PUT'])
def update_prop(prop_id):
    data = request.get_json()
    name = data.get('name')
    remark = data.get('remark')
    
    success, message = db.update_prop(prop_id, name, remark)
    return jsonify({'success': success, 'message': message})

@app.route('/api/props/<int:prop_id>', methods=['DELETE'])
def delete_prop(prop_id):
    success, message = db.delete_prop(prop_id)
    return jsonify({'success': success, 'message': message})

@app.route('/api/tags')
def get_tags():
    map_name = request.args.get('map_name')
    tags = db.get_all_tags(map_name)
    return jsonify({'tags': tags})

@app.route('/api/tags', methods=['POST'])
def add_tag():
    data = request.get_json()
    name = data.get('name')
    map_name = data.get('map_name')
    
    if not name or not map_name:
        return jsonify({'success': False, 'message': '标签名称和地图名称不能为空'}), 400
    
    success, result = db.add_tag(map_name, name)
    if success:
        return jsonify({'success': True, 'tag_id': result})
    return jsonify({'success': False, 'message': result}), 400

@app.route('/api/tags/<int:tag_id>', methods=['PUT'])
def update_tag(tag_id):
    data = request.get_json()
    name = data.get('name')
    
    if not name:
        return jsonify({'success': False, 'message': '标签名称不能为空'}), 400
    
    success, message = db.update_tag(tag_id, name)
    return jsonify({'success': success, 'message': message})

@app.route('/api/tags/<int:tag_id>', methods=['DELETE'])
def delete_tag(tag_id):
    success, message = db.delete_tag(tag_id)
    return jsonify({'success': success, 'message': message})

@app.route('/api/props/<int:prop_id>/tags')
def get_prop_tags(prop_id):
    tags = db.get_prop_tags(prop_id)
    return jsonify({'tags': tags})

@app.route('/api/props/<int:prop_id>/tags', methods=['POST'])
def update_prop_tags(prop_id):
    data = request.get_json()
    tag_ids = data.get('tag_ids', [])
    
    success, message = db.update_prop_tags(prop_id, tag_ids)
    return jsonify({'success': success, 'message': message})

@app.route('/api/scan')
def scan_files():
    db.init_database()
    maps = db.get_all_maps()
    props = db.get_props_by_map()
    tags = db.get_all_tags()
    
    for prop in props:
        prop['created_at'] = str(prop['created_at'])
    
    return jsonify({'maps': maps, 'props': props, 'tags': tags})

@app.route('/api/collect', methods=['POST'])
def collect_prop():
    result = file_watcher.collect_one_prop()
    return jsonify(result)

@app.route('/api/position')
def get_position():
    """实时读取 cfg 文件中的当前位置"""
    position, error = file_watcher.read_position()
    if position:
        return jsonify({'success': True, 'position': position})
    return jsonify({'success': False, 'error': error})

@app.route('/api/export', methods=['POST'])
def export_data():
    """导出点位数据为 ZIP 包，返回文件信息供前端下载"""
    data = request.get_json() or {}
    map_name = data.get('map') or None
    tag_ids = data.get('tag_ids') or None

    ok, msg, zip_path = packager.export_pack(map_name=map_name, tag_ids=tag_ids)
    if not ok:
        return jsonify({'success': False, 'message': msg}), 400

    ts = __import__('time').strftime('%Y%m%d_%H%M%S')
    filename = f'AnchorCS_export_{ts}.zip'

    return jsonify({
        'success': True,
        'message': msg,
        'file_path': zip_path,
        'filename': filename,
    })

@app.route('/api/cleanup_temp', methods=['POST'])
def cleanup_temp():
    """清理导出产生的临时文件"""
    data = request.get_json() or {}
    path = data.get('path', '')
    if path and os.path.isfile(path) and 'anchorcs_export_' in os.path.basename(path):
        try:
            os.remove(path)
            return jsonify({'success': True})
        except Exception:
            pass
    return jsonify({'success': False})

@app.route('/api/download_temp')
def download_temp():
    """浏览器模式：下载导出的临时 ZIP 文件，下载后自动清理"""
    path = request.args.get('path', '')
    name = request.args.get('name', 'AnchorCS_export.zip')
    if not path or not os.path.isfile(path) or 'anchorcs_export_' not in os.path.basename(path):
        return jsonify({'success': False, 'message': '文件不存在'}), 404

    def generate():
        with open(path, 'rb') as f:
            while True:
                chunk = f.read(8192)
                if not chunk:
                    break
                yield chunk
        # 下载完成后清理
        try:
            os.remove(path)
        except Exception:
            pass

    resp = Response(generate(), mimetype='application/zip')
    resp.headers['Content-Disposition'] = f'attachment; filename="{name}"'
    resp.headers['Content-Length'] = os.path.getsize(path)
    return resp

@app.route('/api/import', methods=['POST'])
def import_data():
    """从 ZIP 包导入点位数据"""
    if 'file' not in request.files:
        return jsonify({'success': False, 'message': '未上传文件'}), 400

    file = request.files['file']
    if not file.filename or not file.filename.lower().endswith('.zip'):
        return jsonify({'success': False, 'message': '请上传 .zip 文件'}), 400

    strategy = request.form.get('strategy', 'skip')

    # 保存到临时文件
    import tempfile
    fd, tmp_path = tempfile.mkstemp(suffix='.zip', prefix='anchorcs_import_')
    try:
        os.close(fd)
        file.save(tmp_path)

        result = packager.import_pack(tmp_path, merge_strategy=strategy)
        return jsonify(result)
    finally:
        try:
            os.remove(tmp_path)
        except Exception:
            pass

@app.route('/api/test-screenshot', methods=['POST'])
def test_screenshot():
    """诊断接口：测试截图功能并返回详细状态"""
    import mss as mss_mod
    diag = {
        'mss_installed': mss_mod is not None,
        'screenshot_dir': file_watcher.SCREENSHOT_DIR,
        'screenshot_dir_exists': os.path.isdir(file_watcher.SCREENSHOT_DIR),
        'cfg_file': file_watcher.CFG_FILE,
        'cfg_file_exists': os.path.isfile(file_watcher.CFG_FILE) if file_watcher.CFG_FILE else False,
        'hotkey_bound': hotkey_manager._current_hotkey,
        'cfg_path': hotkey_manager._cfg_path,
    }

    # 列出截图目录内容
    if diag['screenshot_dir_exists']:
        files = os.listdir(file_watcher.SCREENSHOT_DIR)
        diag['dir_files'] = files
    else:
        diag['dir_files'] = []

    # 尝试截图
    if mss_mod is not None:
        try:
            os.makedirs(file_watcher.SCREENSHOT_DIR, exist_ok=True)
            screenshot_path = os.path.join(file_watcher.SCREENSHOT_DIR, 'test_screenshot.png')
            with mss_mod.mss() as sct:
                diag['monitors'] = len(sct.monitors)
                sct.shot(output=screenshot_path, mon=-1)
            if os.path.exists(screenshot_path):
                diag['screenshot_success'] = True
                diag['screenshot_size'] = os.path.getsize(screenshot_path)
                diag['screenshot_path'] = screenshot_path
                os.remove(screenshot_path)
            else:
                diag['screenshot_success'] = False
                diag['screenshot_error'] = 'mss.shot 执行后文件不存在'
        except Exception as e:
            diag['screenshot_success'] = False
            diag['screenshot_error'] = str(e)
    else:
        diag['screenshot_success'] = False
        diag['screenshot_error'] = 'mss 库未安装'

    # 检查日志文件
    log_file = hotkey_manager.LOG_FILE
    if os.path.exists(log_file):
        try:
            with open(log_file, 'r', encoding='utf-8') as f:
                lines = f.readlines()
            diag['hotkey_log'] = ''.join(lines[-30:])  # 最后30行
        except Exception:
            diag['hotkey_log'] = '(读取失败)'
    else:
        diag['hotkey_log'] = '(日志文件不存在，热键尚未触发过)'

    return jsonify(diag)

if __name__ == '__main__':
    import threading

    db.init_database()

    config = load_config()
    if config.get('cfg_path'):
        file_watcher.init(os.path.join(config['cfg_path'], 'teleport_script_setpos.cfg'))

    port = int(os.getenv('APP_PORT', 8080))

    # 开发模式：APP_DEBUG=1 python app.py（保留浏览器 + 热重载）
    if os.environ.get('APP_DEBUG') == '1':
        import webbrowser

        def open_browser():
            if os.environ.get('WERKZEUG_RUN_MAIN') != 'true':
                return
            webbrowser.open(f'http://localhost:{port}')

        threading.Thread(target=open_browser, daemon=True).start()

        if os.environ.get('WERKZEUG_RUN_MAIN') == 'true':
            hotkey_manager.start()

        app.run(host='0.0.0.0', port=port, debug=True)
    else:
        # 生产模式：pywebview 原生窗口
        import time
        import shutil
        try:
            import webview
        except ImportError:
            print("pywebview 未安装，请运行: pip install pywebview")
            import sys
            sys.exit(1)

        class WebViewApi:
            """暴露给前端的原生能力"""
            def ping(self):
                """测试 API 是否可用"""
                return 'pong'

            def saveExport(self, temp_path, suggested_name):
                """弹出原生保存对话框，将临时 ZIP 复制到用户选择的位置"""
                result = window.create_file_dialog(
                    webview.SAVE_DIALOG,
                    save_filename=suggested_name,
                    file_types=('ZIP 压缩包 (*.zip)',),
                )
                if not result:
                    return {'saved': False}
                dest = result if isinstance(result, str) else result[0]
                try:
                    shutil.copy2(temp_path, dest)
                    return {'saved': True, 'path': dest}
                except Exception as e:
                    return {'saved': False, 'error': str(e)}

        def run_flask():
            app.run(host='127.0.0.1', port=port, debug=False, use_reloader=False)

        flask_thread = threading.Thread(target=run_flask, daemon=True)
        flask_thread.start()

        # 等 Flask 绑定端口
        time.sleep(0.5)

        hotkey_manager.start()

        # 设置 Windows 任务栏图标（必须在 create_window 之前调用）
        import ctypes as _ctypes
        _ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('cs2.prop.manager')

        window = webview.create_window(
            'AnchorCS',
            f'http://localhost:{port}',
            js_api=WebViewApi(),
            width=1400,
            height=900,
            min_size=(900, 600),
        )
        webview.start(gui='edgechromium')
