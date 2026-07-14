"""
AnchorCS 导入/导出引擎
======================
ZIP 包结构:
  metadata.json   -- 版本、工具名、时间戳、统计
  spots.json      -- 全部点位数据（不含图片二进制）
  images/         -- 截图文件
    {id}_aim.png
    {id}_station.png

去重策略:
  站点级去重 -- 同地图 + 坐标距离 < tolerance 视为同一站点
  瞄点级去重 -- 同站点下 + 坐标距离 < tolerance 视为同一瞄点
"""

import os
import json
import zipfile
import tempfile
import time
import math
from typing import Optional

import db

# ── 常量 ─────────────────────────────────────────────

EXPORT_VERSION: str = "1.0"
TOOL_NAME: str = "AnchorCS"
MAX_ZIP_SIZE: int = 500 * 1024 * 1024  # 500 MB
POS_TOLERANCE: float = 10.0


# ── 内部工具 ──────────────────────────────────────────

def _distance(x1: float, y1: float, z1: float,
              x2: float, y2: float, z2: float) -> float:
    return math.sqrt((x1 - x2) ** 2 + (y1 - y2) ** 2 + (z1 - z2) ** 2)


def _get_all_props_for_export() -> list[dict]:
    """获取全部道具，含 tag_ids"""
    conn = db.get_db_connection()
    if not conn:
        return []
    cur = conn.cursor()
    try:
        cur.execute("""
            SELECT id, parent_id, map_name,
                   pos_x, pos_y, pos_z,
                   ang_pitch, ang_yaw, ang_roll,
                   image_filename, station_image_filename,
                   name, remark, created_at, updated_at
            FROM props ORDER BY id
        """)
        props = [dict(row) for row in cur.fetchall()]

        # 批量查 tags
        cur.execute("SELECT prop_id, tag_id FROM prop_tags")
        tag_map: dict[int, list[int]] = {}
        for row in cur.fetchall():
            tag_map.setdefault(row['prop_id'], []).append(row['tag_id'])

        for p in props:
            p['tag_ids'] = tag_map.get(p['id'], [])
            p['created_at'] = str(p['created_at']) if p['created_at'] else ''
            p['updated_at'] = str(p['updated_at']) if p['updated_at'] else ''

        return props
    finally:
        cur.close()
        conn.close()


def _get_all_tags_for_export() -> list[dict]:
    conn = db.get_db_connection()
    if not conn:
        return []
    cur = conn.cursor()
    try:
        cur.execute("SELECT id, map_name, name FROM tags ORDER BY id")
        return [dict(row) for row in cur.fetchall()]
    finally:
        cur.close()
        conn.close()


# ── 导出 ──────────────────────────────────────────────

def export_pack(
    map_name: Optional[str] = None,
    tag_ids: Optional[list[int]] = None,
) -> tuple[bool, str, Optional[str]]:
    """
    导出点位数据为 ZIP 文件。

    Returns:
        (success, message, zip_file_path)
        zip_file_path 为临时文件路径，调用方负责删除。
    """
    try:
        all_props = _get_all_props_for_export()
        all_tags = _get_all_tags_for_export()
    except Exception as e:
        return False, f"读取数据库失败: {e}", None

    if not all_props:
        return False, "数据库中没有点位数据", None

    # ── 过滤 ──
    if map_name:
        all_props = [p for p in all_props if p['map_name'] == map_name]
    if tag_ids:
        # 保留有匹配 tag 的站点及其子瞄点
        station_ids = {p['id'] for p in all_props
                       if p['parent_id'] is None
                       and any(t in tag_ids for t in p['tag_ids'])}
        all_props = [p for p in all_props
                     if p['id'] in station_ids
                     or p['parent_id'] in station_ids]

    if not all_props:
        return False, "筛选后没有匹配的点位数据", None

    # ── 构建 tag_id → tag_info 映射 ──
    tag_lookup = {t['id']: t for t in all_tags}

    # ── 构建 spots.json ──
    spots = []
    exported_ids = {p['id'] for p in all_props}

    for p in all_props:
        spot = {
            'old_id': p['id'],
            'old_parent_id': p['parent_id'],
            'type': 'station' if p['parent_id'] is None else 'aim',
            'map_name': p['map_name'],
            'pos': {'x': p['pos_x'], 'y': p['pos_y'], 'z': p['pos_z']},
            'ang': {'pitch': p['ang_pitch'], 'yaw': p['ang_yaw'], 'roll': p['ang_roll']},
            'name': p['name'] or '',
            'remark': p['remark'] or '',
            'tags': [tag_lookup[tid]['name'] for tid in p['tag_ids'] if tid in tag_lookup],
            'has_aim_image': p['image_filename'] is not None and p['image_filename'] != '',
            'has_station_image': p['station_image_filename'] is not None and p['station_image_filename'] != '',
            'created_at': p['created_at'],
        }
        spots.append(spot)

    # ── 构建 metadata.json ──
    maps_in_pack = sorted(set(s['map_name'] for s in spots))
    metadata = {
        'version': EXPORT_VERSION,
        'tool': TOOL_NAME,
        'export_time': time.strftime('%Y-%m-%dT%H:%M:%S'),
        'stats': {
            'total': len(spots),
            'stations': sum(1 for s in spots if s['type'] == 'station'),
            'aims': sum(1 for s in spots if s['type'] == 'aim'),
            'maps': maps_in_pack,
        },
    }

    # ── 写入 ZIP ──
    fd, zip_path = tempfile.mkstemp(suffix='.zip', prefix='anchorcs_export_')
    try:
        os.close(fd)

        with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zf:
            zf.writestr('metadata.json', json.dumps(metadata, ensure_ascii=False, indent=2))
            zf.writestr('spots.json', json.dumps(spots, ensure_ascii=False, indent=2))

            # 写入图片
            for p in all_props:
                pid = p['id']
                # 瞄点截图
                if p['image_filename']:
                    img_data = db.get_image_data(pid)
                    if img_data:
                        zf.writestr(f'images/{pid}_aim.png', img_data)
                # 站点截图
                if p['station_image_filename']:
                    station_data = db.get_station_image(pid)
                    if station_data:
                        zf.writestr(f'images/{pid}_station.png', station_data)

        size_mb = os.path.getsize(zip_path) / (1024 * 1024)
        msg = (f"导出成功: {metadata['stats']['stations']} 个站点, "
               f"{metadata['stats']['aims']} 个瞄点, "
               f"{len(maps_in_pack)} 张地图 ({size_mb:.1f} MB)")
        return True, msg, zip_path

    except Exception as e:
        if os.path.exists(zip_path):
            os.remove(zip_path)
        return False, f"写入 ZIP 失败: {e}", None


# ── 导入 ──────────────────────────────────────────────

def import_pack(
    zip_path: str,
    merge_strategy: str = 'skip',
) -> dict:
    """
    从 ZIP 文件导入点位数据。

    Args:
        zip_path: ZIP 文件路径
        merge_strategy: 冲突处理策略
            'skip'   -- 跳过已存在的（默认）
            'update' -- 更新已有站点的名称/备注

    Returns:
        dict with keys: success, message, stats, errors
    """
    stats = {'stations_created': 0, 'aims_created': 0,
             'stations_skipped': 0, 'aims_skipped': 0,
             'tags_created': 0, 'tags_merged': 0, 'images_imported': 0}
    errors: list[str] = []

    # ── 校验文件 ──
    if not os.path.exists(zip_path):
        return {'success': False, 'message': '文件不存在', 'stats': stats, 'errors': errors}

    file_size = os.path.getsize(zip_path)
    if file_size > MAX_ZIP_SIZE:
        return {'success': False, 'message': f'文件过大 ({file_size / 1024 / 1024:.0f} MB)，上限 {MAX_ZIP_SIZE // 1024 // 1024} MB',
                'stats': stats, 'errors': errors}

    if not zipfile.is_zipfile(zip_path):
        return {'success': False, 'message': '不是有效的 ZIP 文件', 'stats': stats, 'errors': errors}

    # ── 解压到临时目录 ──
    tmp_dir = tempfile.mkdtemp(prefix='anchorcs_import_')
    try:
        with zipfile.ZipFile(zip_path, 'r') as zf:
            # 安全检查：防止路径穿越
            for name in zf.namelist():
                if name.startswith('/') or '..' in name:
                    return {'success': False, 'message': f'ZIP 包含不安全路径: {name}',
                            'stats': stats, 'errors': errors}
            zf.extractall(tmp_dir)

        # ── 读取 metadata ──
        meta_path = os.path.join(tmp_dir, 'metadata.json')
        if not os.path.exists(meta_path):
            return {'success': False, 'message': 'ZIP 包缺少 metadata.json，不是有效的 AnchorCS 导出包',
                    'stats': stats, 'errors': errors}

        with open(meta_path, 'r', encoding='utf-8') as f:
            metadata = json.load(f)

        if metadata.get('tool') != TOOL_NAME:
            errors.append(f"警告: 此包由 '{metadata.get('tool', '?')}' 导出，可能存在兼容问题")

        # ── 读取 spots ──
        spots_path = os.path.join(tmp_dir, 'spots.json')
        if not os.path.exists(spots_path):
            return {'success': False, 'message': 'ZIP 包缺少 spots.json',
                    'stats': stats, 'errors': errors}

        with open(spots_path, 'r', encoding='utf-8') as f:
            spots = json.load(f)

        if not isinstance(spots, list) or not spots:
            return {'success': False, 'message': 'spots.json 为空或格式错误',
                    'stats': stats, 'errors': errors}

        images_dir = os.path.join(tmp_dir, 'images')

        # ── 分批导入：先站点，再瞄点 ──
        stations = [s for s in spots if s.get('type') == 'station' or s.get('old_parent_id') is None]
        aims = [s for s in spots if s.get('type') == 'aim' and s.get('old_parent_id') is not None]

        # old_id → new_id 映射
        id_map: dict[int, int] = {}

        # ── 导入标签（收集所有需要的标签） ──
        tag_name_cache: dict[tuple[str, str], int] = {}  # (map_name, tag_name) → tag_id
        conn = db.get_db_connection()
        if conn:
            cur = conn.cursor()
            cur.execute("SELECT id, map_name, name FROM tags")
            for row in cur.fetchall():
                tag_name_cache[(row['map_name'], row['name'])] = row['id']
            cur.close()
            conn.close()

        def ensure_tag(map_n: str, tag_n: str) -> Optional[int]:
            key = (map_n, tag_n)
            if key in tag_name_cache:
                return tag_name_cache[key]
            ok, tid = db.add_tag(map_n, tag_n)
            if ok:
                tag_name_cache[key] = tid
                stats['tags_created'] += 1
                return tid
            return None

        def load_image(old_id: int, img_type: str) -> Optional[bytes]:
            """从解压目录加载图片"""
            fname = f'{old_id}_{img_type}.png'
            fpath = os.path.join(images_dir, fname)
            if os.path.exists(fpath):
                with open(fpath, 'rb') as f:
                    return f.read()
            return None

        def apply_tags(prop_id: int, map_n: str, tag_names: list[str]) -> None:
            """给道具设置标签（替换全部）"""
            tids = []
            for tn in tag_names:
                tid = ensure_tag(map_n, tn)
                if tid:
                    tids.append(tid)
            if tids:
                db.update_prop_tags(prop_id, tids)

        def merge_tags(prop_id: int, map_n: str, imported_tag_names: list[str]) -> int:
            """合并标签：保留已有的，补充新的。返回新增标签数"""
            if not imported_tag_names:
                return 0
            # 获取该道具当前已有的 tag_id 列表
            existing = db.get_prop_tags(prop_id)
            existing_ids = {t['id'] for t in existing}
            existing_names = {t['name'] for t in existing}
            merged_count = 0
            new_ids = list(existing_ids)
            for tn in imported_tag_names:
                if tn not in existing_names:
                    tid = ensure_tag(map_n, tn)
                    if tid:
                        new_ids.append(tid)
                        existing_names.add(tn)
                        merged_count += 1
            if merged_count > 0:
                db.update_prop_tags(prop_id, new_ids)
                stats['tags_merged'] += merged_count
            return merged_count

        # ── 导入站点 ──
        for spot in stations:
            map_n = spot.get('map_name', '')
            pos = spot.get('pos', {})
            px, py, pz = pos.get('x', 0), pos.get('y', 0), pos.get('z', 0)

            # 去重检查
            existing_id = db.find_matching_station(map_n, px, py, pz, tolerance=POS_TOLERANCE)
            if existing_id:
                stats['stations_skipped'] += 1
                id_map[spot['old_id']] = existing_id
                if merge_strategy == 'update':
                    db.update_prop(existing_id, spot.get('name', ''), spot.get('remark', ''))
                # 始终合并标签（保留我的图片，补充新标签）
                merge_tags(existing_id, map_n, spot.get('tags', []))
                continue

            # 读图片
            img_data = load_image(spot['old_id'], 'aim')
            img_fn = f"{spot['old_id']}_aim.png" if img_data else ''

            ok, result = db.add_prop(
                map_name=map_n,
                pos_x=px, pos_y=py, pos_z=pz,
                ang_pitch=spot.get('ang', {}).get('pitch', 0),
                ang_yaw=spot.get('ang', {}).get('yaw', 0),
                ang_roll=spot.get('ang', {}).get('roll', 0),
                image_data=img_data,
                image_filename=img_fn,
                parent_id=None,
            )
            if ok:
                new_id = result
                id_map[spot['old_id']] = new_id
                stats['stations_created'] += 1
                if img_data:
                    stats['images_imported'] += 1

                # 更新名称和备注
                name = spot.get('name', '')
                remark = spot.get('remark', '')
                if name and name != 'new':
                    db.update_prop(new_id, name, remark)

                # 站点截图
                station_img = load_image(spot['old_id'], 'station')
                if station_img:
                    db.update_station_image(new_id, station_img, f"{spot['old_id']}_station.png")
                    stats['images_imported'] += 1

                # 标签
                apply_tags(new_id, map_n, spot.get('tags', []))
            else:
                errors.append(f"站点导入失败 (map={map_n}): {result}")

        # ── 导入瞄点 ──
        for spot in aims:
            old_parent = spot.get('old_parent_id')
            new_parent = id_map.get(old_parent)
            if not new_parent:
                errors.append(f"瞄点跳过: 找不到父站点 (old_parent_id={old_parent})")
                stats['aims_skipped'] += 1
                continue

            map_n = spot.get('map_name', '')
            pos = spot.get('pos', {})
            px, py, pz = pos.get('x', 0), pos.get('y', 0), pos.get('z', 0)

            # 瞄点级去重：在该站点下查找同坐标的瞄点
            existing_aim = _find_matching_aim(new_parent, px, py, pz, POS_TOLERANCE)
            if existing_aim:
                stats['aims_skipped'] += 1
                if merge_strategy == 'update':
                    db.update_prop(existing_aim, spot.get('name', ''), spot.get('remark', ''))
                # 始终合并标签（保留我的图片，补充新标签）
                merge_tags(existing_aim, map_n, spot.get('tags', []))
                continue

            img_data = load_image(spot['old_id'], 'aim')
            img_fn = f"{spot['old_id']}_aim.png" if img_data else ''

            ok, result = db.add_prop(
                map_name=map_n,
                pos_x=px, pos_y=py, pos_z=pz,
                ang_pitch=spot.get('ang', {}).get('pitch', 0),
                ang_yaw=spot.get('ang', {}).get('yaw', 0),
                ang_roll=spot.get('ang', {}).get('roll', 0),
                image_data=img_data,
                image_filename=img_fn,
                parent_id=new_parent,
            )
            if ok:
                new_id = result
                id_map[spot['old_id']] = new_id
                stats['aims_created'] += 1
                if img_data:
                    stats['images_imported'] += 1

                name = spot.get('name', '')
                remark = spot.get('remark', '')
                if name and name != 'new':
                    db.update_prop(new_id, name, remark)

                apply_tags(new_id, map_n, spot.get('tags', []))
            else:
                errors.append(f"瞄点导入失败 (map={map_n}): {result}")

        # ── 汇总 ──
        total_new = stats['stations_created'] + stats['aims_created']
        total_skip = stats['stations_skipped'] + stats['aims_skipped']
        msg_parts = []
        if total_new:
            msg_parts.append(f"新增 {total_new} 个点位 ({stats['stations_created']} 站点 + {stats['aims_created']} 瞄点)")
        if total_skip:
            msg_parts.append(f"跳过 {total_skip} 个已存在")
        if stats['tags_created']:
            msg_parts.append(f"新建 {stats['tags_created']} 个标签")
        if stats['tags_merged']:
            msg_parts.append(f"合并 {stats['tags_merged']} 个新标签到已有点位")
        if stats['images_imported']:
            msg_parts.append(f"导入 {stats['images_imported']} 张图片")
        if errors:
            msg_parts.append(f"{len(errors)} 个警告")

        message = '，'.join(msg_parts) if msg_parts else '无变化'

        return {
            'success': True,
            'message': f"导入完成: {message}",
            'stats': stats,
            'errors': errors,
        }

    except json.JSONDecodeError as e:
        return {'success': False, 'message': f'JSON 解析失败: {e}', 'stats': stats, 'errors': errors}
    except zipfile.BadZipFile:
        return {'success': False, 'message': 'ZIP 文件损坏', 'stats': stats, 'errors': errors}
    except Exception as e:
        return {'success': False, 'message': f'导入异常: {e}', 'stats': stats, 'errors': errors}
    finally:
        # 清理临时目录
        _cleanup_dir(tmp_dir)


def _find_matching_aim(parent_id: int, px: float, py: float, pz: float,
                       tolerance: float) -> Optional[int]:
    """在同一站点下查找坐标相同的瞄点"""
    conn = db.get_db_connection()
    if not conn:
        return None
    cur = conn.cursor()
    try:
        cur.execute("SELECT id, pos_x, pos_y, pos_z FROM props WHERE parent_id = ?", (parent_id,))
        for row in cur.fetchall():
            if _distance(px, py, pz, row['pos_x'], row['pos_y'], row['pos_z']) <= tolerance:
                return row['id']
        return None
    except Exception:
        return None
    finally:
        cur.close()
        conn.close()


def _cleanup_dir(path: str) -> None:
    """安全删除临时目录"""
    import shutil
    try:
        if os.path.isdir(path):
            shutil.rmtree(path, ignore_errors=True)
    except Exception:
        pass
