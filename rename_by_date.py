#!/usr/bin/env python3
"""批量重命名图片文件，根据 EXIF 拍摄日期生成 IMG_YYYYMMDD_序号.后缀 格式。
首次运行时会自动下载安装 ExifTool（需联网）。"""

import os
import re
import subprocess
import sys

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp"}


# ================================================================
#  ExifTool 查找与自动下载
# ================================================================

def _test_exiftool(path):
    """验证 exiftool 是否可正常工作。"""
    try:
        r = subprocess.run([path, "-ver"], capture_output=True, timeout=15)
        return r.returncode == 0 and r.stdout.strip()
    except Exception:
        return False


def _get_exiftool_version_and_urls():
    """获取最新版本号，返回 (version, [候选URL列表]) 或 (None, [])。"""
    import urllib.request

    version = None
    urls = []

    # 1. 从 exiftool.org/ver.txt 获取版本号
    try:
        with urllib.request.urlopen("https://exiftool.org/ver.txt", timeout=15) as resp:
            ver = resp.read().decode("utf-8", errors="ignore").strip()
        if re.match(r"^\d+\.\d+$", ver):
            version = ver
    except Exception:
        pass

    # 2. 如果上面失败，从首页 HTML 提取版本号
    if not version:
        try:
            with urllib.request.urlopen("https://exiftool.org/", timeout=30) as resp:
                html = resp.read().decode("utf-8", errors="ignore")
            # 从 SourceForge 链接提取版本号
            m = re.search(r'exiftool-(\d+\.\d+)_64\.zip', html)
            if m:
                version = m.group(1)
        except Exception:
            pass

    if version:
        ver = version
        # 构造多种下载链接（按优先级排序）
        urls = [
            # 直接镜像链接（绕过 SourceForge 的 HTML 重定向页）
            f"https://master.dl.sourceforge.net/project/exiftool/exiftool-{ver}_64.zip?viasf=1",
            f"https://downloads.sourceforge.net/project/exiftool/exiftool-{ver}_64.zip",
            f"https://versaweb.dl.sourceforge.net/project/exiftool/exiftool-{ver}_64.zip",
            # SourceForge 标准链接
            f"https://sourceforge.net/projects/exiftool/files/exiftool-{ver}_64.zip/download",
            # GitHub mirror (SourceForge project mirror)
            f"https://cfhcable.dl.sourceforge.net/project/exiftool/exiftool-{ver}_64.zip",
        ]

    return version, urls


def _download_with_curl(url, dest_path):
    """使用系统自带的 curl 下载文件。返回 True 如果下载的是有效 zip。"""
    try:
        subprocess.run(
            ["curl", "-L", "--retry", "2", "-o", dest_path,
             "-H", "User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
             "--connect-timeout", "30", "--max-time", "300",
             url],
            check=True, timeout=310,
            # curl 自身会输出进度信息
        )
        with open(dest_path, "rb") as f:
            header = f.read(2)
            return header == b"PK"
    except subprocess.CalledProcessError:
        return False
    except Exception:
        return False


def download_exiftool(script_dir):
    """下载并安装 ExifTool 到脚本所在目录。"""
    import io
    import zipfile

    print("\n" + "=" * 50)
    print("  First run - Auto-installing ExifTool")
    print("=" * 50)

    print("\n[1/3] Finding latest version...")
    version, urls = _get_exiftool_version_and_urls()

    if not version or not urls:
        print("\n  Cannot determine ExifTool version.")
        print("  Please check your network and try again.")
        print("  Manual download: https://exiftool.org/")
        input("\nPress Enter to exit...")
        sys.exit(1)

    print(f"  Latest version: {version}")

    # 下载
    print("[2/3] Downloading (~11MB)...")
    print("  Trying multiple download sources...\n")

    zip_data = None
    for i, url in enumerate(urls):
        print(f"  [{i+1}/{len(urls)}] {url.split('/')[-2]}")
        tmp = os.path.join(script_dir, "_exiftool_download.zip")
        try:
            if _download_with_curl(url, tmp):
                with open(tmp, "rb") as f:
                    zip_data = f.read()
                os.remove(tmp)
                print("  -> OK\n")
                break
            else:
                # 不是 zip，检查是否 HTML 错误页面
                with open(tmp, "rb") as f:
                    preview = f.read(200)
                os.remove(tmp)
                if preview[:1] == b"<":
                    print("  -> Got HTML page instead of zip (mirror may be blocked)\n")
                else:
                    print(f"  -> Not a valid zip file (header: {preview[:20]})\n")
        except Exception as e:
            print(f"  -> Error: {e}\n")
            try:
                os.remove(tmp)
            except Exception:
                pass
            continue

    if not zip_data:
        print("-" * 50)
        print("  All download sources failed.")
        print("  This may be due to network restrictions.")
        print()
        print("  Please download manually:")
        print(f"  1. Open https://exiftool.org/ in your browser")
        print(f"  2. Download the Windows 64-bit zip")
        print(f"  3. Extract ALL files to:")
        print(f"     {script_dir}")
        print(f"  4. Make sure exiftool.exe and exiftool_files/ folder")
        print(f"     are in the same directory")
        print(f"  5. Run rename_by_date.py again")
        input("\nPress Enter to exit...")
        sys.exit(1)

    # 解压
    print("[3/3] Extracting...")
    try:
        with zipfile.ZipFile(io.BytesIO(zip_data)) as zf:
            all_names = zf.namelist()

            # 去除顶层目录前缀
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
                target = os.path.join(script_dir, rel)
                os.makedirs(os.path.dirname(target), exist_ok=True)
                with zf.open(member) as src, open(target, "wb") as dst:
                    dst.write(src.read())

            # 重命名 exiftool(-k).exe -> exiftool.exe
            for name in all_names:
                base = os.path.basename(name)
                if "exiftool(-k)" in base and base.endswith(".exe"):
                    rel = name[len(prefix):] if prefix else name
                    src = os.path.join(script_dir, rel)
                    dst = os.path.join(script_dir, "exiftool.exe")
                    if os.path.abspath(src) != os.path.abspath(dst):
                        if os.path.exists(dst):
                            os.remove(dst)
                        os.rename(src, dst)
                    break
    except Exception as e:
        print(f"\n  Extraction failed: {e}")
        input("\nPress Enter to exit...")
        sys.exit(1)

    # 验证
    exe_path = os.path.join(script_dir, "exiftool.exe")
    if not _test_exiftool(exe_path):
        print("\n  ExifTool installed but verification failed.")
        print("  Make sure exiftool_files/ folder is in the same directory.")
        input("\nPress Enter to exit...")
        sys.exit(1)

    ver = _test_exiftool(exe_path)
    ver_str = ver.decode() if isinstance(ver, bytes) else ver
    print(f"  ExifTool {ver_str} installed successfully.\n")
    return exe_path


def find_exiftool():
    """查找 exiftool，找不到则自动下载。"""
    script_dir = os.path.dirname(os.path.abspath(__file__))

    local = os.path.join(script_dir, "exiftool.exe" if sys.platform == "win32" else "exiftool")
    if _test_exiftool(local):
        return local

    for cmd in ("exiftool", "exiftool.exe"):
        if _test_exiftool(cmd):
            return cmd

    if sys.platform == "win32":
        return download_exiftool(script_dir)

    print("Error: ExifTool not found.")
    print("  macOS: brew install exiftool")
    print("  Linux: sudo apt install exiftool")
    sys.exit(1)


# ================================================================
#  重命名逻辑
# ================================================================

def get_date_original(filepath, exiftool):
    """获取文件的 DateTimeOriginal，返回 'YYYYMMDD' 字符串或 None。"""
    try:
        result = subprocess.run(
            [exiftool, "-DateTimeOriginal", "-s", "-s", "-s", filepath],
            capture_output=True, text=True, timeout=30,
        )
        if result.returncode != 0:
            return None
        value = result.stdout.strip()
        if not value:
            return None
        match = re.match(r"(\d{4})[: -](\d{2})[: -](\d{2})", value)
        if match:
            return match.group(1) + match.group(2) + match.group(3)
    except (subprocess.TimeoutExpired, OSError):
        pass
    return None


def pad_width(count):
    """确定编号补零位数：至少 4 位，超过 4 位按实际位数。"""
    return max(4, len(str(count)))


def main():
    directory = sys.argv[1] if len(sys.argv) > 1 else "."

    if not os.path.isdir(directory):
        print(f"[ERROR] Directory not found: {directory}")
        sys.exit(1)

    exiftool = find_exiftool()

    # 收集当前目录下的图片文件（不递归）
    image_files = sorted([
        f for f in os.listdir(directory)
        if os.path.isfile(os.path.join(directory, f))
        and os.path.splitext(f)[1].lower() in IMAGE_EXTS
    ])

    if not image_files:
        print("No image files found (.jpg/.jpeg/.png/.bmp).")
        return

    # 读取日期，构建重命名计划
    plan = []       # [(old_name, new_name)]
    skipped = []    # [(filename, reason)]

    for filename in image_files:
        filepath = os.path.join(directory, filename)
        date_str = get_date_original(filepath, exiftool)
        if not date_str:
            skipped.append((filename, "no EXIF date"))
            continue

        _, ext = os.path.splitext(filename)
        plan.append((filename, date_str, ext.lower()))

    if not plan:
        print("No files with valid EXIF shooting date found.")
        return

    # 生成新文件名（IMG_YYYYMMDD_序号.后缀）
    width = pad_width(len(plan))
    final_plan = []
    seen_new = set()
    for i, (old_name, date_str, ext) in enumerate(plan, start=1):
        seq = str(i).zfill(width)
        new_name = f"IMG_{date_str}_{seq}{ext}"
        if new_name in seen_new:
            skipped.append((old_name, f"duplicate target: {new_name}"))
        elif os.path.exists(os.path.join(directory, new_name)):
            skipped.append((old_name, f"target exists: {new_name}"))
        else:
            seen_new.add(new_name)
            final_plan.append((old_name, new_name))

    if not final_plan:
        print("No files to rename after conflict check.")
        return

    # 打印预览
    print("\nPreview:")
    print("-" * 50)
    for old_name, new_name in final_plan:
        print(f"  {old_name}  ->  {new_name}")
    print("-" * 50)

    if skipped:
        print("\nSkipped:")
        for filename, reason in skipped:
            print(f"  {filename}  ({reason})")

    print(f"\n{len(final_plan)} file(s) to rename.")

    # 确认
    try:
        answer = input("\nConfirm rename? (y/n): ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        print("\nCancelled.")
        return

    if answer != "y":
        print("Cancelled.")
        return

    # 执行
    renamed = 0
    for old_name, new_name in final_plan:
        old_path = os.path.join(directory, old_name)
        new_path = os.path.join(directory, new_name)
        try:
            os.rename(old_path, new_path)
            print(f"  OK  {old_name}  ->  {new_name}")
            renamed += 1
        except OSError as e:
            print(f"  FAIL  {old_name}  ->  {new_name}  ({e})")

    print(f"\nDone: {renamed} file(s) renamed.")


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception:
        import traceback
        print("\n" + "=" * 50)
        print("  UNEXPECTED ERROR - Please report this:")
        print("=" * 50)
        traceback.print_exc()
        print("\nPress Enter to exit...")
        input()
