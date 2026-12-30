"""Build the GitHub Pages demo into dist/: the normal frontend plus the app as a zip.

python browser_demo/build.py && python -m http.server -d dist
"""

import shutil
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
URL = "https://njeri-max.github.io/hr-policy-copilot/"
CDN = "https://cdn.jsdelivr.net"
HEAD = f"""  <meta http-equiv="Content-Security-Policy" content="default-src 'self'; \
script-src 'self' {CDN} 'wasm-unsafe-eval'; connect-src 'self' {CDN}; base-uri 'none'">
  <meta name="description" content="Ask an HR policy question and see \
the clause behind the answer.">
  <meta property="og:title" content="HR Policy Copilot">
  <meta property="og:description" content="It cites the clause, does the sum, or finds \
you a person. It never guesses.">
  <meta property="og:image" content="{URL}preview.png">
  <meta name="twitter:card" content="summary_large_image">
  <script src="demo.js" defer></script>
"""


def replace_once(text: str, old: str, new: str) -> str:
    if text.count(old) != 1:
        raise SystemExit(f"frontend/index.html should contain {old!r} exactly once")
    return text.replace(old, new)


def main() -> None:
    shutil.rmtree(DIST, ignore_errors=True)
    shutil.copytree(ROOT / "frontend", DIST)
    shutil.copy(ROOT / "browser_demo" / "demo.js", DIST)
    for name in ("preview.png", "demo.mp4"):
        shutil.copy(ROOT / "docs" / name, DIST)

    page = (DIST / "index.html").read_text(encoding="utf-8")
    script = '  <script src="app.js" defer></script>\n'
    page = replace_once(page, script, HEAD + script)
    banner = (ROOT / "browser_demo" / "banner.html").read_text(encoding="utf-8")
    page = replace_once(page, "  <main>\n", banner + "  <main>\n")
    (DIST / "index.html").write_text(page, encoding="utf-8")

    with zipfile.ZipFile(DIST / "bundle.zip", "w", zipfile.ZIP_DEFLATED) as bundle:
        for path in sorted([*ROOT.glob("app/*.py"), *ROOT.glob("data/policies/*.md")]):
            bundle.write(path, path.relative_to(ROOT))


if __name__ == "__main__":
    main()
