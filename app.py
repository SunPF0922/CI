"""
本地文件上传网站
- 登录 → 上传文件 → 查看/下载文件
- 支持 zip / png 格式
- 默认账户: sunpf / 123456pf
"""

import os
import uuid
import time
import sqlite3
from functools import wraps

from flask import (
    Flask, render_template, request, redirect,
    url_for, session, send_from_directory, flash,
    g, abort
)
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

# ---------------------------------------------------------------------------
# 配置
# test CI流程验证
# ---------------------------------------------------------------------------
BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DATABASE = os.path.join(BASE_DIR, "database.db")
UPLOAD_FOLDER = os.path.join(BASE_DIR, "uploads")
ALLOWED_EXTENSIONS = {".zip", ".png"}
MAX_CONTENT_LENGTH = 50 * 1024 * 1024  # 50 MB

app = Flask(__name__)
app.config["SECRET_KEY"] = os.urandom(24).hex()  # 每次重启会刷新，生产环境应固定
app.config["MAX_CONTENT_LENGTH"] = MAX_CONTENT_LENGTH
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER

# ---------------------------------------------------------------------------
# 数据库工具
# ---------------------------------------------------------------------------

def get_db():
    """获取当前请求的数据库连接（按请求复用）"""
    if "db" not in g:
        g.db = sqlite3.connect(DATABASE)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA journal_mode=WAL")
    return g.db


@app.teardown_appcontext
def close_db(exception):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    """建表 & 插入默认用户（如不存在）"""
    os.makedirs(UPLOAD_FOLDER, exist_ok=True)

    conn = sqlite3.connect(DATABASE)
    c = conn.cursor()

    # 用户表
    c.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            username    TEXT UNIQUE NOT NULL,
            password    TEXT NOT NULL,
            created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # 文件表
    c.execute("""
        CREATE TABLE IF NOT EXISTS files (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            stored_name     TEXT UNIQUE NOT NULL,       -- 服务器上存储的文件名 (UUID)
            original_name   TEXT NOT NULL,               -- 用户上传时的原始文件名
            file_size       INTEGER NOT NULL DEFAULT 0,  -- 字节
            content_type    TEXT NOT NULL DEFAULT '',     -- MIME 类型
            uploader        TEXT NOT NULL,               -- 上传者用户名
            created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # 插入默认管理员（如不存在）
    c.execute("SELECT id FROM users WHERE username = ?", ("sunpf",))
    if c.fetchone() is None:
        hashed = generate_password_hash("123456pf")
        c.execute("INSERT INTO users (username, password) VALUES (?, ?)",
                  ("sunpf", hashed))
        print("[信息] 默认账户已创建: sunpf / 123456pf")

    conn.commit()
    conn.close()

# ---------------------------------------------------------------------------
# 登录校验装饰器
# ---------------------------------------------------------------------------

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "user_id" not in session:
            flash("请先登录", "warning")
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return decorated

# ---------------------------------------------------------------------------
# 工具函数
# ---------------------------------------------------------------------------

def allowed_file(filename):
    _, ext = os.path.splitext(filename.lower())
    return ext in ALLOWED_EXTENSIONS


def format_size(size_bytes):
    """人性化显示文件大小"""
    if size_bytes < 1024:
        return f"{size_bytes} B"
    elif size_bytes < 1024 ** 2:
        return f"{size_bytes / 1024:.1f} KB"
    else:
        return f"{size_bytes / 1024 ** 2:.1f} MB"

# ---------------------------------------------------------------------------
# 路由
# ---------------------------------------------------------------------------

@app.route("/")
def index():
    """根路径 → 已登录跳上传页，未登录跳登录页"""
    if "user_id" in session:
        return redirect(url_for("upload_page"))
    return redirect(url_for("login"))


# ----- 登录 / 登出 ----------------------------------------------------------

@app.route("/login", methods=["GET", "POST"])
def login():
    """登录页面"""
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        if not username or not password:
            flash("用户名和密码不能为空", "danger")
            return render_template("login.html")

        db = get_db()
        user = db.execute(
            "SELECT id, username, password FROM users WHERE username = ?",
            (username,)
        ).fetchone()

        if user and check_password_hash(user["password"], password):
            session["user_id"] = user["id"]
            session["username"] = user["username"]
            flash(f"欢迎回来，{user['username']}！", "success")
            return redirect(url_for("upload_page"))
        else:
            flash("用户名或密码错误", "danger")

    return render_template("login.html")


@app.route("/logout")
def logout():
    """登出"""
    session.clear()
    flash("已安全退出", "info")
    return redirect(url_for("login"))


# ----- 文件上传 ------------------------------------------------------------

@app.route("/upload", methods=["GET", "POST"])
@login_required
def upload_page():
    """文件上传页面（GET 显示表单，POST 处理上传）"""
    if request.method == "POST":
        # 检查是否有文件
        if "file" not in request.files:
            flash("没有选择文件", "danger")
            return redirect(url_for("upload_page"))

        file = request.files["file"]
        if file.filename == "":
            flash("没有选择文件", "danger")
            return redirect(url_for("upload_page"))

        # 校验格式
        if not allowed_file(file.filename):
            flash("仅支持 .zip 和 .png 格式的文件", "danger")
            return redirect(url_for("upload_page"))

        # 生成唯一存储名，避免重名冲突
        orig_name = secure_filename(file.filename)
        _, ext = os.path.splitext(orig_name.lower())
        stored_name = f"{uuid.uuid4().hex}{ext}"
        save_path = os.path.join(UPLOAD_FOLDER, stored_name)

        # 保存文件
        file.save(save_path)
        file_size = os.path.getsize(save_path)

        # 写入数据库
        db = get_db()
        db.execute(
            """INSERT INTO files (stored_name, original_name, file_size, content_type, uploader)
               VALUES (?, ?, ?, ?, ?)""",
            (stored_name, orig_name, file_size,
             file.content_type or "application/octet-stream",
             session["username"])
        )
        db.commit()

        flash(f"上传成功: {orig_name} ({format_size(file_size)})", "success")
        return redirect(url_for("upload_page"))

    # 查询最近 5 条上传记录
    db = get_db()
    recent_rows = db.execute(
        "SELECT stored_name, original_name, file_size, created_at "
        "FROM files ORDER BY created_at DESC LIMIT 5"
    ).fetchall()
    recent_files = []
    for r in recent_rows:
        recent_files.append({
            "stored_name": r["stored_name"],
            "original_name": r["original_name"],
            "file_size": format_size(r["file_size"]),
        })

    return render_template(
        "upload.html",
        username=session.get("username"),
        recent_files=recent_files,
    )


# ----- 文件列表 / 下载 ----------------------------------------------------

@app.route("/files")
@login_required
def file_list():
    """查看已上传的文件列表"""
    db = get_db()
    rows = db.execute(
        "SELECT id, stored_name, original_name, file_size, content_type, uploader, created_at "
        "FROM files ORDER BY created_at DESC"
    ).fetchall()

    files = []
    for r in rows:
        files.append({
            "id": r["id"],
            "stored_name": r["stored_name"],
            "original_name": r["original_name"],
            "file_size": format_size(r["file_size"]),
            "file_size_raw": r["file_size"],
            "content_type": r["content_type"],
            "uploader": r["uploader"],
            "created_at": r["created_at"],
        })

    return render_template("files.html", files=files, username=session.get("username"))


@app.route("/download/<filename>")
@login_required
def download_file(filename):
    """下载文件，filename 是 stored_name"""
    db = get_db()
    row = db.execute(
        "SELECT stored_name, original_name FROM files WHERE stored_name = ?",
        (filename,)
    ).fetchone()

    if row is None:
        abort(404)

    return send_from_directory(
        UPLOAD_FOLDER,
        filename,
        as_attachment=True,
        download_name=row["original_name"]
    )


# ----- 启动 ----------------------------------------------------------------

if __name__ == "__main__":
    init_db()
    app.run(host="127.0.0.1", port=5000, debug=True)
