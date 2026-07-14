import os
import sys
import shutil
import sqlite3
from datetime import datetime

def get_db_path():
    if getattr(sys, 'frozen', False):
        app_dir = os.path.dirname(sys.executable)
        db_dir = os.path.join(app_dir, 'data')
        db_path = os.path.join(db_dir, 'cs2_props.db')
        
        if not os.path.exists(db_path):
            try:
                os.makedirs(db_dir, exist_ok=True)
                source_db = os.path.join(sys._MEIPASS, 'data', 'cs2_props.db')
                if os.path.exists(source_db):
                    shutil.copy2(source_db, db_path)
                    print(f"数据库已从打包资源复制到: {db_path}")
                else:
                    print(f"警告: 打包资源中未找到数据库: {source_db}")
            except Exception as e:
                print(f"复制数据库失败: {e}")
        
        return db_path
    else:
        return os.path.join(os.path.dirname(__file__), 'data', 'cs2_props.db')

DB_PATH = get_db_path()

def get_db_connection():
    try:
        os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        return conn
    except Exception as e:
        print(f"数据库连接错误: {e}")
        return None

def init_database():
    conn = get_db_connection()
    if not conn:
        return False
    
    cursor = conn.cursor()
    
    create_props_table = """
    CREATE TABLE IF NOT EXISTS props (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        parent_id INTEGER DEFAULT NULL,
        map_name TEXT NOT NULL,
        pos_x REAL NOT NULL,
        pos_y REAL NOT NULL,
        pos_z REAL NOT NULL,
        ang_pitch REAL NOT NULL,
        ang_yaw REAL NOT NULL,
        ang_roll REAL NOT NULL,
        image_data BLOB,
        image_filename TEXT,
        station_image BLOB,
        station_image_filename TEXT,
        name TEXT,
        remark TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    """
    
    create_tags_table = """
    CREATE TABLE IF NOT EXISTS tags (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        map_name TEXT NOT NULL,
        name TEXT NOT NULL,
        UNIQUE(map_name, name)
    );
    """
    
    create_prop_tags_table = """
    CREATE TABLE IF NOT EXISTS prop_tags (
        prop_id INTEGER,
        tag_id INTEGER,
        PRIMARY KEY(prop_id, tag_id)
    );
    """
    
    create_indexes = [
        "CREATE INDEX IF NOT EXISTS idx_map_name ON props(map_name)",
        "CREATE INDEX IF NOT EXISTS idx_parent_id ON props(parent_id)",
        "CREATE INDEX IF NOT EXISTS idx_created_at ON props(created_at)"
    ]
    
    try:
        cursor.execute(create_props_table)
        cursor.execute(create_tags_table)
        cursor.execute(create_prop_tags_table)
        
        for idx_sql in create_indexes:
            cursor.execute(idx_sql)
        
        conn.commit()
        print("数据库表初始化成功")
        return True
    except Exception as e:
        print(f"创建表失败: {e}")
        return False
    finally:
        cursor.close()
        conn.close()

def find_matching_station(map_name, pos_x, pos_y, pos_z, tolerance=10):
    conn = get_db_connection()
    if not conn:
        return None
    
    cursor = conn.cursor()
    
    try:
        cursor.execute("""
            SELECT id, pos_x, pos_y, pos_z 
            FROM props 
            WHERE map_name = ? AND parent_id IS NULL
        """, (map_name,))
        
        stations = cursor.fetchall()
        
        for station in stations:
            dx = abs(pos_x - station['pos_x'])
            dy = abs(pos_y - station['pos_y'])
            dz = abs(pos_z - station['pos_z'])
            
            if dx <= tolerance and dy <= tolerance and dz <= tolerance:
                return station['id']
        
        return None
    except Exception as e:
        print(f"查找站点失败: {e}")
        return None
    finally:
        cursor.close()
        conn.close()

def add_prop(map_name, pos_x, pos_y, pos_z, ang_pitch, ang_yaw, ang_roll, image_data=None, image_filename='', parent_id=None):
    conn = get_db_connection()
    if not conn:
        return False, "数据库连接失败"
    
    cursor = conn.cursor()
    
    insert_sql = """
    INSERT INTO props (map_name, pos_x, pos_y, pos_z, ang_pitch, ang_yaw, ang_roll, image_data, image_filename, name, parent_id)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """
    
    try:
        default_name = 'new'
        
        cursor.execute(insert_sql, (map_name, pos_x, pos_y, pos_z, ang_pitch, ang_yaw, ang_roll, image_data, image_filename, default_name, parent_id))
        conn.commit()
        prop_id = cursor.lastrowid
        return True, prop_id
    except Exception as e:
        print(f"插入数据失败: {e}")
        return False, str(e)
    finally:
        cursor.close()
        conn.close()

def get_props_by_map(map_name=None, tag_ids=None):
    conn = get_db_connection()
    if not conn:
        return []
    
    cursor = conn.cursor()
    
    try:
        if map_name:
            if tag_ids and len(tag_ids) > 0:
                placeholders = ','.join(['?'] * len(tag_ids))
                query = f"""
                    SELECT DISTINCT p.id, p.map_name, p.pos_x, p.pos_y, p.pos_z, p.ang_pitch, p.ang_yaw, p.ang_roll, 
                                   p.image_filename, p.station_image_filename, p.name, p.remark, p.parent_id, p.created_at
                    FROM props p
                    LEFT JOIN prop_tags pt ON p.id = pt.prop_id
                    WHERE p.map_name = ? AND (p.parent_id IS NULL OR pt.tag_id IN ({placeholders}))
                    ORDER BY p.created_at DESC
                """
                params = [map_name] + tag_ids
                cursor.execute(query, params)
            else:
                cursor.execute("""
                    SELECT id, map_name, pos_x, pos_y, pos_z, ang_pitch, ang_yaw, ang_roll, 
                           image_filename, station_image_filename, name, remark, parent_id, created_at
                    FROM props 
                    WHERE map_name = ? 
                    ORDER BY created_at DESC
                """, (map_name,))
        else:
            cursor.execute("""
                SELECT id, map_name, pos_x, pos_y, pos_z, ang_pitch, ang_yaw, ang_roll, 
                       image_filename, station_image_filename, name, remark, parent_id, created_at
                FROM props 
                ORDER BY created_at DESC
            """)
        
        rows = cursor.fetchall()
        
        result = []
        for row in rows:
            prop = dict(row)
            prop['tag_ids'] = []
            if prop['parent_id'] is not None:
                cursor.execute("SELECT tag_id FROM prop_tags WHERE prop_id = ?", (prop['id'],))
                tags = cursor.fetchall()
                prop['tag_ids'] = [t['tag_id'] for t in tags]
            result.append(prop)
        
        return result
    except Exception as e:
        print(f"查询数据失败: {e}")
        return []
    finally:
        cursor.close()
        conn.close()

def get_prop_by_id(prop_id):
    conn = get_db_connection()
    if not conn:
        return None
    
    cursor = conn.cursor()
    
    try:
        cursor.execute("SELECT * FROM props WHERE id = ?", (prop_id,))
        result = cursor.fetchone()
        return result
    except Exception as e:
        print(f"查询数据失败: {e}")
        return None
    finally:
        cursor.close()
        conn.close()

def update_prop(prop_id, name=None, remark=None):
    conn = get_db_connection()
    if not conn:
        return False, "数据库连接失败"
    
    cursor = conn.cursor()
    
    try:
        now = datetime.now().isoformat()
        
        if name and remark:
            cursor.execute("UPDATE props SET name = ?, remark = ?, updated_at = ? WHERE id = ?", (name, remark, now, prop_id))
        elif name:
            cursor.execute("UPDATE props SET name = ?, updated_at = ? WHERE id = ?", (name, now, prop_id))
        elif remark:
            cursor.execute("UPDATE props SET remark = ?, updated_at = ? WHERE id = ?", (remark, now, prop_id))
        
        conn.commit()
        return True, "更新成功"
    except Exception as e:
        print(f"更新数据失败: {e}")
        return False, str(e)
    finally:
        cursor.close()
        conn.close()

def delete_prop(prop_id):
    conn = get_db_connection()
    if not conn:
        return False, "数据库连接失败"
    
    cursor = conn.cursor()
    
    try:
        cursor.execute("DELETE FROM prop_tags WHERE prop_id = ?", (prop_id,))
        cursor.execute("DELETE FROM props WHERE id = ?", (prop_id,))
        conn.commit()
        return True, "删除成功"
    except Exception as e:
        print(f"删除数据失败: {e}")
        return False, str(e)
    finally:
        cursor.close()
        conn.close()

def get_all_maps():
    conn = get_db_connection()
    if not conn:
        return []
    
    cursor = conn.cursor()
    
    try:
        cursor.execute("SELECT DISTINCT map_name FROM props ORDER BY map_name")
        result = [row[0] for row in cursor.fetchall()]
        return result
    except Exception as e:
        print(f"查询地图失败: {e}")
        return []
    finally:
        cursor.close()
        conn.close()

def get_image_data(prop_id):
    conn = get_db_connection()
    if not conn:
        return None
    
    cursor = conn.cursor()
    
    try:
        cursor.execute("SELECT image_data FROM props WHERE id = ?", (prop_id,))
        result = cursor.fetchone()
        return result[0] if result else None
    except Exception as e:
        print(f"查询图片失败: {e}")
        return None
    finally:
        cursor.close()
        conn.close()

def get_station_image(prop_id):
    conn = get_db_connection()
    if not conn:
        return None
    
    cursor = conn.cursor()
    
    try:
        cursor.execute("SELECT station_image FROM props WHERE id = ?", (prop_id,))
        result = cursor.fetchone()
        return result[0] if result else None
    except Exception as e:
        print(f"查询站点图片失败: {e}")
        return None
    finally:
        cursor.close()
        conn.close()

def update_station_image(prop_id, image_data, image_filename):
    conn = get_db_connection()
    if not conn:
        return False, "数据库连接失败"
    
    cursor = conn.cursor()
    
    try:
        cursor.execute("UPDATE props SET station_image = ?, station_image_filename = ?, updated_at = ? WHERE id = ?", (image_data, image_filename, datetime.now().isoformat(), prop_id))
        conn.commit()
        return True, "更新成功"
    except Exception as e:
        print(f"更新站点图片失败: {e}")
        return False, str(e)
    finally:
        cursor.close()
        conn.close()

def get_all_tags(map_name=None):
    conn = get_db_connection()
    if not conn:
        return []
    
    cursor = conn.cursor()
    
    try:
        if map_name:
            cursor.execute("SELECT id, name, map_name FROM tags WHERE map_name = ? ORDER BY name", (map_name,))
        else:
            cursor.execute("SELECT id, name, map_name FROM tags ORDER BY name")
        return [dict(row) for row in cursor.fetchall()]
    except Exception as e:
        print(f"查询标签失败: {e}")
        return []
    finally:
        cursor.close()
        conn.close()

def add_tag(map_name, name):
    conn = get_db_connection()
    if not conn:
        return False, "数据库连接失败"
    
    cursor = conn.cursor()
    
    try:
        cursor.execute("INSERT OR IGNORE INTO tags (map_name, name) VALUES (?, ?)", (map_name, name))
        conn.commit()
        
        cursor.execute("SELECT id FROM tags WHERE map_name = ? AND name = ?", (map_name, name))
        result = cursor.fetchone()
        if result:
            return True, result[0]
        return False, "标签创建失败"
    except Exception as e:
        print(f"添加标签失败: {e}")
        return False, str(e)
    finally:
        cursor.close()
        conn.close()

def update_tag(tag_id, name):
    conn = get_db_connection()
    if not conn:
        return False, "数据库连接失败"
    
    cursor = conn.cursor()
    
    try:
        cursor.execute("UPDATE tags SET name = ? WHERE id = ?", (name, tag_id))
        conn.commit()
        return True, "更新成功"
    except Exception as e:
        print(f"更新标签失败: {e}")
        return False, str(e)
    finally:
        cursor.close()
        conn.close()

def get_prop_tags(prop_id):
    conn = get_db_connection()
    if not conn:
        return []
    
    cursor = conn.cursor()
    
    try:
        cursor.execute("""
            SELECT t.id, t.name 
            FROM tags t
            JOIN prop_tags pt ON t.id = pt.tag_id
            WHERE pt.prop_id = ?
            ORDER BY t.name
        """, (prop_id,))
        return [dict(row) for row in cursor.fetchall()]
    except Exception as e:
        print(f"查询道具标签失败: {e}")
        return []
    finally:
        cursor.close()
        conn.close()

def delete_tag(tag_id):
    conn = get_db_connection()
    if not conn:
        return False, "数据库连接失败"
    
    cursor = conn.cursor()
    
    try:
        cursor.execute("DELETE FROM prop_tags WHERE tag_id = ?", (tag_id,))
        cursor.execute("DELETE FROM tags WHERE id = ?", (tag_id,))
        conn.commit()
        return True, "删除成功"
    except Exception as e:
        print(f"删除标签失败: {e}")
        return False, str(e)
    finally:
        cursor.close()
        conn.close()

def update_prop_tags(prop_id, tag_ids):
    conn = get_db_connection()
    if not conn:
        return False, "数据库连接失败"
    
    cursor = conn.cursor()
    
    try:
        cursor.execute("DELETE FROM prop_tags WHERE prop_id = ?", (prop_id,))
        
        for tag_id in tag_ids:
            cursor.execute("INSERT INTO prop_tags (prop_id, tag_id) VALUES (?, ?)", (prop_id, tag_id))
        
        conn.commit()
        return True, "更新成功"
    except Exception as e:
        print(f"更新道具标签失败: {e}")
        return False, str(e)
    finally:
        cursor.close()
        conn.close()

def update_prop_image(prop_id, image_data, image_filename=''):
    conn = get_db_connection()
    if not conn:
        return False, "数据库连接失败"
    
    cursor = conn.cursor()
    
    try:
        cursor.execute("UPDATE props SET image_data = ?, image_filename = ?, updated_at = ? WHERE id = ?", (image_data, image_filename, datetime.now().isoformat(), prop_id))
        conn.commit()
        return True, "更新成功"
    except Exception as e:
        print(f"更新道具图片失败: {e}")
        return False, str(e)
    finally:
        cursor.close()
        conn.close()

if __name__ == "__main__":
    if init_database():
        print("数据库初始化成功！")
    else:
        print("数据库初始化失败！")
