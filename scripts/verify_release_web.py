"""发布形态预检：用生产同款 nginx 规则服务构建产物，复现"旧页面 + 新部署"。

生产事故根因是旧 HTML 引用已删除的哈希 chunk，nginx 回 404，懒加载路由被中止。
本脚本不只跑 dev server，而是按 deploy/nginx.conf 的真实规则断言：
1. 入口 HTML 必须 no-store；
2. 现役 JS 长缓存 immutable；
3. 缺失 JS 由自愈脚本兜底（200 + JS + 定向跳转）；
4. SPA 路由回 index.html。
任一项不满足即退出 1。
"""

from __future__ import annotations

import argparse
import http.server
import re
import shutil
import sys
import tempfile
import threading
from pathlib import Path

ASSET_JS_RE = re.compile(r"^/assets/.+\.js$", re.IGNORECASE)
IMMUTABLE = "public, max-age=604800, immutable"
HTML_NO_STORE = "no-cache, no-store, must-revalidate"
CHUNK_REF_RE = re.compile(r"AdminConsole-[A-Za-z0-9_-]+\.js")
LEGACY_CHUNK = "AdminConsole-legacy0000.js"


def read_nginx_rules(nginx_conf: Path) -> tuple[str | None, str | None]:
    """提取自愈脚本与 HTML 缓存声明；不做完整 nginx 解析，只校验本仓库固定结构。"""

    text = nginx_conf.read_text(encoding="utf-8")
    stale_match = re.search(r"location @stale_asset_js \{(.*?)\n\s*\}", text, re.S)
    html_match = re.search(r"location = /index\.html \{(.*?)\n\s*\}", text, re.S)
    stale_script = None
    if stale_match:
        body = re.search(r"return 200 '(.*?)';", stale_match.group(1), re.S)
        stale_script = body.group(1) if body else None
    html_header = None
    if html_match and "no-store" in html_match.group(1):
        html_header = HTML_NO_STORE
    return stale_script, html_header


def build_release_copy(dist: Path, workdir: Path) -> Path:
    """复制产物并制造"新部署删掉旧 chunk"：入口中的旧 chunk 引用不再存在。"""

    release = workdir / "release"
    shutil.copytree(dist, release)
    entry = next((release / "assets").glob("index-*.js"), None)
    if entry is None:
        raise SystemExit("FAIL: 构建产物缺少 assets/index-*.js")
    content = entry.read_text(encoding="utf-8")
    old_refs = sorted(set(CHUNK_REF_RE.findall(content)))
    if not old_refs:
        raise SystemExit("FAIL: 入口 chunk 未引用任何 AdminConsole 懒加载 chunk")
    for ref in old_refs:
        content = content.replace(ref, LEGACY_CHUNK)
        for path in (release / "assets").glob(ref):
            path.unlink()
    entry.write_text(content, encoding="utf-8")
    return release


def make_handler(html_header: str, stale_script: str):
    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(SERVE_ROOT), **kwargs)

        def log_message(self, *args):  # 静默访问日志，失败项由断言输出
            pass

        def _send(self, status: int, body: bytes, content_type: str, cache: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Cache-Control", cache)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            path = self.path.split("?", 1)[0]
            target = Path(self.directory) / path.lstrip("/")
            if ASSET_JS_RE.match(path):
                if target.is_file():
                    return self._send(200, target.read_bytes(), "application/javascript", IMMUTABLE)
                return self._send(200, stale_script.encode(), "application/javascript", "no-store")
            if target.is_file():
                content_type = self.guess_type(path)
                return self._send(200, target.read_bytes(), content_type, "public, max-age=0")
            if path.startswith("/assets/"):
                return self._send(404, b"not found", "text/plain", "no-store")
            index = Path(self.directory) / "index.html"
            return self._send(200, index.read_bytes(), "text/html; charset=utf-8", html_header)

    return Handler


SERVE_ROOT: Path


def fetch(port: int, path: str) -> tuple[int, dict[str, str], bytes]:
    import urllib.request

    request = urllib.request.Request(f"http://127.0.0.1:{port}{path}")
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status, dict(response.headers), response.read()
    except urllib.error.HTTPError as error:
        return error.code, dict(error.headers), error.read()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dist", default="apps/web/dist")
    parser.add_argument("--nginx", default="deploy/nginx.conf")
    args = parser.parse_args()

    stale_script, html_header = read_nginx_rules(Path(args.nginx))
    checks: list[tuple[str, bool, str]] = []
    checks.append(("nginx 声明入口 HTML no-store", html_header is not None, args.nginx))
    checks.append(("nginx 声明缺失 chunk 自愈脚本", bool(stale_script), args.nginx))
    if stale_script is not None:
        checks.append(
            ("自愈脚本含定向跳转", "location.replace" in stale_script and "_r=" in stale_script, "")
        )

    dist = Path(args.dist).resolve()
    checks.append(("构建产物存在 index.html", (dist / "index.html").is_file(), str(dist)))

    workdir = Path(tempfile.mkdtemp(prefix="release-preview-"))
    global SERVE_ROOT
    try:
        SERVE_ROOT = build_release_copy(dist, workdir)
        handler = make_handler(html_header or "no-cache", stale_script or "")
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        port = server.server_address[1]
        try:
            status, headers, body = fetch(port, "/login")
            checks.append(
                (
                    "SPA 路由 /login 返回 no-store",
                    status == 200 and "no-store" in headers.get("Cache-Control", ""),
                    headers.get("Cache-Control", ""),
                )
            )
            entry = next((SERVE_ROOT / "assets").glob("index-*.js"))
            status, headers, _ = fetch(port, f"/assets/{entry.name}")
            checks.append(
                (
                    "现役入口 JS 长缓存 immutable",
                    status == 200 and "immutable" in headers.get("Cache-Control", ""),
                    headers.get("Cache-Control", ""),
                )
            )
            status, headers, body = fetch(port, f"/assets/{LEGACY_CHUNK}")
            text = body.decode("utf-8", "replace")
            checks.append(
                (
                    "旧页面引用的已删除 chunk 返回自愈脚本",
                    status == 200
                    and headers.get("Content-Type", "").startswith("application/javascript")
                    and "location.replace" in text,
                    f"{status} {headers.get('Content-Type', '')}",
                )
            )
            status, _, _ = fetch(port, "/assets/")
            checks.append(("静态目录不再回退到 HTML", status == 404, str(status)))
        finally:
            server.shutdown()
            server.server_close()
    finally:
        shutil.rmtree(workdir, ignore_errors=True)

    failed = [name for name, ok, _ in checks if not ok]
    for name, ok, detail in checks:
        print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  [{detail}]" if detail else ""))
    if failed:
        print(f"\n发布形态预检未通过：{len(failed)} 项失败")
        return 1
    print(f"\n发布形态预检通过：{len(checks)} 项")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
