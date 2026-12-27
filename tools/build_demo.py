"""Build a static, browser-only edition. Copy only named public resources."""
import hashlib
import json
from pathlib import Path
import shutil
import tarfile
import urllib.request

OUT = Path("build/pages")
RUNTIME = OUT / "runtime"
VERSION = "0.27.7"
SHA256 = "89d5d952675eb08e11286e52c7238f1248ce71726e896db9703e73bef23dc343"
FILES = ("rescue/__init__.py", "rescue/api.py", "rescue/agent.py", "rescue/desk.py",
         "rescue/tms.py", "rescue/guard.py", "config/brands.json", "config/copy.txt", "tools/browser_demo.py")


def download(url, target, checksum):
    data = target.read_bytes() if target.exists() else urllib.request.urlopen(url, timeout=60).read()
    if hashlib.sha256(data).hexdigest() != checksum:
        raise ValueError(f"Unexpected checksum for {target.name}")
    target.write_bytes(data)


def build():
    RUNTIME.mkdir(parents=True, exist_ok=True)
    archive = OUT.parent / "pyodide.tgz"
    download(f"https://registry.npmjs.org/pyodide/-/pyodide-{VERSION}.tgz", archive, SHA256)
    with tarfile.open(archive) as package:
        for name in ("pyodide.js","pyodide.asm.js","pyodide.asm.wasm","python_stdlib.zip","pyodide-lock.json"):
            (RUNTIME / name).write_bytes(package.extractfile("package/" + name).read())
    packages = json.loads((RUNTIME / "pyodide-lock.json").read_bytes())["packages"]
    for name in ("sqlite3", "hashlib", "openssl"):
        entry = packages[name]
        file = entry["file_name"]
        download(f"https://cdn.jsdelivr.net/pyodide/v{VERSION}/full/{file}", RUNTIME / file, entry["sha256"])
    for name in ("styles.css", "app.js", "demo.js"):
        shutil.copyfile(Path("frontend") / name, OUT / name)
    shell = Path("frontend/index.html").read_text(encoding="utf8")
    shell = shell.replace('href="/styles.css"', 'href="./styles.css"')
    shell = shell.replace('<script src="/app.js"></script>', """
<dialog id="boot"><h2>Opening Rescue</h2>
<p id="progress">Loading the delivery desk and 15 sample shipments…</p></dialog>
<script src="./demo.js"></script><script src="./app.js"></script>""")
    (OUT / "index.html").write_text(shell,encoding="utf8")
    sources = {name: Path(name).read_text(encoding="utf8") for name in FILES}
    (OUT / "engine.json").write_text(json.dumps(sources),encoding="utf8")


if __name__ == "__main__":
    build()
