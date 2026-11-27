"""Mirror the public GitHub catalog into its dedicated Web Station directory."""
import argparse
import hashlib
import io
import json
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlparse
from urllib.request import Request, urlopen
from zipfile import ZipFile

REPOSITORY = "friendsheep911/qinghai-road-cost-info"
DIRECTORY = "qinghai-road-cost-info"
FILES = ("style.css", "app.js", "catalog.js", "index.html")


def fetch(url):
    request = Request(url, headers={"User-Agent": "QinghaiRoadCatalogSync/1.0"})
    with urlopen(request, timeout=20) as response:
        if urlparse(response.geturl()).netloc != urlparse(url).netloc:
            raise ValueError("下载跳转到了其他域名")
        content = response.read(2 * 1024 * 1024 + 1)
    if not content or len(content) > 2 * 1024 * 1024:
        raise ValueError("发布文件为空或超过 2 MiB")
    return content


def sync(destination):
    if not destination.is_absolute() or destination.name != DIRECTORY or destination.is_symlink():
        raise ValueError("目标必须是 Web Station 下独立的 qinghai-road-cost-info 绝对目录")
    if not destination.parent.is_dir():
        raise ValueError("Web Station 文档根目录不存在")
    cache_slot = int(time.time()) // 60
    archive = fetch(f"https://codeload.github.com/{REPOSITORY}/zip/refs/heads/main?check={cache_slot}")
    assets = {}
    with ZipFile(io.BytesIO(archive)) as snapshot:
        for name in FILES:
            item = snapshot.getinfo(f"{DIRECTORY}-main/{name}")
            if not 0 < item.file_size <= 2 * 1024 * 1024:
                raise ValueError(f"发布文件大小无效：{name}")
            assets[name] = snapshot.read(item)
    digest = hashlib.sha256()
    for name, content in assets.items():
        digest.update(name.encode("ascii"))
        digest.update(hashlib.sha256(content).digest())
    revision = digest.hexdigest()
    marker = destination / "revision.txt"
    if marker.is_file() and marker.read_text(encoding="ascii").strip() == revision and all(
        (destination / name).is_file() for name in FILES
    ):
        print(f"NAS 已是当前版本 {revision[:12]}")
        return

    catalog = assets["catalog.js"].decode("utf-8").strip()
    prefix = "window.roadCostCatalog = "
    if not catalog.startswith(prefix) or not catalog.endswith(";"):
        raise ValueError("目录格式检查失败")
    entries = json.loads(catalog[len(prefix):-1])["issues"]
    if not entries or not isinstance(entries, list):
        raise ValueError("目录没有期刊记录")
    html = assets["index.html"].decode("utf-8")
    if "<title>青海公路工程造价管理信息系统</title>" not in html:
        raise ValueError("首页标题检查失败")

    destination.mkdir(exist_ok=True)
    with TemporaryDirectory(prefix=".sync-", dir=destination) as directory:
        staged = Path(directory)
        for name, content in assets.items():
            (staged / name).write_bytes(content)
        (staged / marker.name).write_text(revision + "\n", encoding="ascii")
        for name in (*FILES, marker.name):
            (staged / name).replace(destination / name)
    print(f"NAS 已同步 {revision[:12]}，共 {len(entries)} 期。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, help="Web Station 站点子目录的绝对路径")
    sync(parser.parse_args().destination)
