#!/usr/bin/env python3
"""图片拍摄日期重命名工具 — GUI 版本。
首次运行自动下载 ExifTool，之后离线使用。"""

import ctypes
import io
import os
import re
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import zipfile


# ================================================================
#  配置
# ================================================================
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp"}
APP_TITLE = "图片拍摄日期重命名工具"


# ================================================================
#  工具函数：获取 exiftool 安装目录（.exe 同目录 / 脚本同目录）
# ================================================================
def _get_app_dir():
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def _test_exiftool(path):
    try:
        r = subprocess.run([path, "-ver"], capture_output=True, timeout=15)
        return r.returncode == 0 and r.stdout.strip()
    except Exception:
        return False


def _get_exiftool_version_and_urls():
    import urllib.request
    version = None
    urls = []
    try:
        with urllib.request.urlopen("https://exiftool.org/ver.txt", timeout=15) as resp:
            ver = resp.read().decode("utf-8", errors="ignore").strip()
        if re.match(r"^\d+\.\d+$", ver):
            version = ver
    except Exception:
        pass
    if not version:
        try:
            with urllib.request.urlopen("https://exiftool.org/", timeout=30) as resp:
                html = resp.read().decode("utf-8", errors="ignore")
            m = re.search(r'exiftool-(\d+\.\d+)_64\.zip', html)
            if m:
                version = m.group(1)
        except Exception:
            pass
    if version:
        ver = version
        urls = [
            f"https://master.dl.sourceforge.net/project/exiftool/exiftool-{ver}_64.zip?viasf=1",
            f"https://downloads.sourceforge.net/project/exiftool/exiftool-{ver}_64.zip",
            f"https://versaweb.dl.sourceforge.net/project/exiftool/exiftool-{ver}_64.zip",
            f"https://sourceforge.net/projects/exiftool/files/exiftool-{ver}_64.zip/download",
        ]
    return version, urls


def _download_with_curl(url, dest_path):
    try:
        subprocess.run(
            ["curl", "-L", "--retry", "2", "-o", dest_path,
             "-H", "User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
             "--connect-timeout", "30", "--max-time", "300", url],
            check=True, timeout=310,
        )
        with open(dest_path, "rb") as f:
            return f.read(2) == b"PK"
    except Exception:
        return False


def find_or_download_exiftool(status_callback=None):
    """查找或下载 ExifTool，返回可执行文件路径。"""
    app_dir = _get_app_dir()

    # 1. 检查 app 目录
    local = os.path.join(app_dir, "exiftool.exe")
    if _test_exiftool(local):
        return local

    # 2. 检查 PATH
    for cmd in ("exiftool", "exiftool.exe"):
        if _test_exiftool(cmd):
            return cmd

    # 3. 下载
    if status_callback:
        status_callback("正在获取 ExifTool 最新版本...")
    version, urls = _get_exiftool_version_and_urls()
    if not version:
        raise RuntimeError("无法获取 ExifTool 版本信息，请检查网络。")

    for i, url in enumerate(urls):
        if status_callback:
            status_callback(f"正在下载 ExifTool ({i+1}/{len(urls)})...")
        tmp = os.path.join(app_dir, "_exiftool_download.zip")
        if _download_with_curl(url, tmp):
            break
        try:
            os.remove(tmp)
        except Exception:
            pass
    else:
        raise RuntimeError("ExifTool 下载失败，请检查网络后重试。")

    if status_callback:
        status_callback("正在解压...")
    try:
        with zipfile.ZipFile(tmp) as zf:
            all_names = zf.namelist()
            prefix = ""
            roots = {n.split("/")[0] for n in all_names if "/" in n}
            if len(roots) == 1:
                candidate = roots.pop()
                if all(n.startswith(candidate + "/") or n == candidate + "/" for n in all_names):
                    prefix = candidate + "/"
            for member in all_names:
                if member.endswith("/"):
                    continue
                rel = member[len(prefix):] if prefix else member
                target = os.path.join(app_dir, rel)
                os.makedirs(os.path.dirname(target), exist_ok=True)
                with zf.open(member) as src, open(target, "wb") as dst:
                    dst.write(src.read())
            for name in all_names:
                base = os.path.basename(name)
                if "exiftool(-k)" in base and base.endswith(".exe"):
                    rel = name[len(prefix):] if prefix else name
                    src = os.path.join(app_dir, rel)
                    dst = os.path.join(app_dir, "exiftool.exe")
                    if os.path.abspath(src) != os.path.abspath(dst):
                        if os.path.exists(dst):
                            os.remove(dst)
                        os.rename(src, dst)
                    break
        os.remove(tmp)
    except Exception as e:
        raise RuntimeError(f"解压失败: {e}")

    if not _test_exiftool(local):
        raise RuntimeError("ExifTool 安装验证失败。")

    return local


# ================================================================
#  重命名逻辑
# ================================================================
def get_date_original(filepath, exiftool):
    try:
        result = subprocess.run(
            [exiftool, "-DateTimeOriginal", "-s", "-s", "-s", filepath],
            capture_output=True, text=True, timeout=30,
        )
        if result.returncode != 0 or not result.stdout.strip():
            return None
        m = re.match(r"(\d{4})[: -](\d{2})[: -](\d{2})", result.stdout.strip())
        if m:
            return m.group(1) + m.group(2) + m.group(3)
    except Exception:
        pass
    return None


def scan_folder(directory, exiftool):
    """扫描目录，返回 [(old_name, new_name), ...] 和 [(filename, reason), ...]"""
    image_files = sorted([
        f for f in os.listdir(directory)
        if os.path.isfile(os.path.join(directory, f))
        and os.path.splitext(f)[1].lower() in IMAGE_EXTS
    ])
    if not image_files:
        return [], [("未找到支持的图片文件 (.jpg/.jpeg/.png/.bmp)", "")]

    plans = []
    skipped = []
    for filename in image_files:
        filepath = os.path.join(directory, filename)
        date_str = get_date_original(filepath, exiftool)
        if not date_str:
            skipped.append((filename, "无 EXIF 拍摄日期"))
            continue
        plans.append((filename, date_str, os.path.splitext(filename)[1].lower()))

    if not plans:
        return [], skipped

    total = len(plans)
    width = max(4, len(str(total)))

    rename_list = []
    seen_new = set()
    for i, (old_name, date_str, ext) in enumerate(plans, start=1):
        new_name = f"IMG_{date_str}_{str(i).zfill(width)}{ext}"
        if new_name in seen_new:
            skipped.append((old_name, f"目标名重复: {new_name}"))
        elif os.path.exists(os.path.join(directory, new_name)):
            skipped.append((old_name, f"目标文件已存在: {new_name}"))
        else:
            seen_new.add(new_name)
            rename_list.append((old_name, new_name))

    return rename_list, skipped


# ================================================================
#  GUI
# ================================================================
class RenameApp:
    def __init__(self, root):
        self.root = root
        self.root.title(APP_TITLE)
        self.root.geometry("700x520")
        self.root.minsize(500, 400)
        self.root.resizable(True, True)

        self.exiftool = None
        self.current_dir = None
        self.rename_plan = []
        self.skipped = []

        self._setup_ui()
        self._init_exiftool()

    def _setup_ui(self):
        # 顶部：文件夹选择
        top_frame = ttk.Frame(self.root, padding=10)
        top_frame.pack(fill=tk.X)

        ttk.Label(top_frame, text="文件夹:").pack(side=tk.LEFT)
        self.dir_var = tk.StringVar()
        dir_entry = ttk.Entry(top_frame, textvariable=self.dir_var, state="readonly")
        dir_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(5, 5))
        ttk.Button(top_frame, text="选择文件夹", command=self._select_folder).pack(side=tk.LEFT)

        # 中间：预览列表
        mid_frame = ttk.Frame(self.root, padding=(10, 0, 10, 0))
        mid_frame.pack(fill=tk.BOTH, expand=True)

        ttk.Label(mid_frame, text="预览:").pack(anchor=tk.W)

        list_frame = ttk.Frame(mid_frame)
        list_frame.pack(fill=tk.BOTH, expand=True, pady=(5, 5))

        columns = ("old", "arrow", "new")
        self.tree = ttk.Treeview(list_frame, columns=columns, show="headings", height=15)
        self.tree.heading("old", text="原文件名")
        self.tree.heading("arrow", text="")
        self.tree.heading("new", text="新文件名")
        self.tree.column("old", width=250, minwidth=150)
        self.tree.column("arrow", width=40, minwidth=40)
        self.tree.column("new", width=250, minwidth=150)

        scrollbar = ttk.Scrollbar(list_frame, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        # 跳过信息
        self.skip_label = ttk.Label(mid_frame, text="", foreground="gray")
        self.skip_label.pack(anchor=tk.W, pady=(0, 5))

        # 底部：操作按钮 + 状态栏
        bottom_frame = ttk.Frame(self.root, padding=10)
        bottom_frame.pack(fill=tk.X)

        self.count_label = ttk.Label(bottom_frame, text="")
        self.count_label.pack(side=tk.LEFT)

        self.rename_btn = ttk.Button(bottom_frame, text="开始重命名", command=self._do_rename, state=tk.DISABLED)
        self.rename_btn.pack(side=tk.RIGHT)

        # 状态栏
        self.status_var = tk.StringVar(value="正在初始化...")
        status_bar = ttk.Label(
            self.root, textvariable=self.status_var,
            relief=tk.SUNKEN, anchor=tk.W, padding=(5, 2),
        )
        status_bar.pack(fill=tk.X, side=tk.BOTTOM)

        # 进度条
        self.progress = ttk.Progressbar(self.root, mode="indeterminate")

    def _init_exiftool(self):
        def task():
            try:
                self.exiftool = find_or_download_exiftool(
                    status_callback=lambda msg: self.root.after(0, self._set_status, msg)
                )
                self.root.after(0, self._set_status, "就绪 — 请选择图片文件夹")
            except Exception as e:
                self.root.after(0, self._set_status, f"初始化失败: {e}")
                self.root.after(0, lambda: messagebox.showerror("错误", str(e)))
        threading.Thread(target=task, daemon=True).start()

    def _select_folder(self):
        folder = filedialog.askdirectory(title="选择图片文件夹")
        if folder:
            self._load_folder(folder)

    def _load_folder(self, folder):
        if not self.exiftool:
            messagebox.showwarning("提示", "ExifTool 尚未初始化完成，请稍候。")
            return

        self.current_dir = folder
        self.dir_var.set(folder)
        self._set_status(f"正在扫描 {folder} ...")

        # 清空
        for item in self.tree.get_children():
            self.tree.delete(item)

        try:
            rename_list, skipped = scan_folder(folder, self.exiftool)
        except Exception as e:
            messagebox.showerror("扫描失败", str(e))
            self._set_status("扫描失败")
            return

        self.rename_plan = rename_list
        self.skipped = skipped

        for old, new in rename_list:
            self.tree.insert("", tk.END, values=(old, "→", new))

        total = len(rename_list)
        if total > 0:
            self.count_label.config(text=f"共 {total} 个文件")
            self.rename_btn.config(state=tk.NORMAL)
            self._set_status(f"就绪 — {total} 个文件待重命名")
        else:
            self.count_label.config(text="无文件")
            self.rename_btn.config(state=tk.DISABLED)
            self._set_status("未找到可重命名的文件")

        # 跳过信息
        if skipped:
            skip_texts = [f"{f} ({r})" for f, r in skipped]
            self.skip_label.config(text="跳过: " + " | ".join(skip_texts[:5]) +
                                   ("..." if len(skip_texts) > 5 else ""))
        else:
            self.skip_label.config(text="")

    def _do_rename(self):
        if not self.rename_plan:
            return

        n = len(self.rename_plan)
        if not messagebox.askyesno("确认", f"即将重命名 {n} 个文件，确定吗？"):
            return

        self.rename_btn.config(state=tk.DISABLED)
        self.progress.pack(fill=tk.X, side=tk.BOTTOM, before=self.root.children.get(self.status_var))
        self.progress.start()

        ok = 0
        for old_name, new_name in self.rename_plan:
            old_path = os.path.join(self.current_dir, old_name)
            new_path = os.path.join(self.current_dir, new_name)
            try:
                os.rename(old_path, new_path)
                ok += 1
            except OSError as e:
                print(f"FAIL: {old_name} -> {new_name} ({e})")

        self.progress.stop()
        self.progress.pack_forget()
        self._set_status(f"完成 — {ok}/{n} 个文件已重命名")
        messagebox.showinfo("完成", f"成功重命名 {ok}/{n} 个文件。")
        self.rename_plan = []

    def _set_status(self, msg):
        self.status_var.set(msg)


# ================================================================
#  入口
# ================================================================
def main():
    root = tk.Tk()

    # 支持拖拽文件夹到 .exe 图标（命令行参数）
    if len(sys.argv) > 1:
        folder = sys.argv[1]
        if os.path.isdir(folder):
            app = RenameApp(root)
            root.after(500, lambda: app._load_folder(folder))
        else:
            app = RenameApp(root)
    else:
        app = RenameApp(root)

    root.mainloop()


if __name__ == "__main__":
    main()
