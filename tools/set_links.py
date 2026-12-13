"""Set the project links once; they appear everywhere (web app footer, README).

Usage (any subset):
  python tools/set_links.py --live https://arcsense.vercel.app \
      --youtube https://youtu.be/XXXX --drive-video https://drive.google.com/... \
      --drive-repo https://drive.google.com/... --github https://github.com/you/arcsense \
      --deck https://drive.google.com/...
"""
import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LINKS = ROOT / "web" / "links.json"
README = ROOT / "README.md"
KEYS = [("live", "Live app"), ("video_youtube", "Demo video (YouTube)"), ("video_drive", "Demo video (Google Drive)"),
        ("repo_drive", "Code ZIP (Google Drive)"), ("github", "GitHub repository"), ("deck", "Pitch deck")]


def main():
    ap = argparse.ArgumentParser()
    for flag, key in [("--live", "live"), ("--youtube", "video_youtube"), ("--drive-video", "video_drive"),
                      ("--drive-repo", "repo_drive"), ("--github", "github"), ("--deck", "deck")]:
        ap.add_argument(flag, dest=key)
    a = vars(ap.parse_args())
    links = json.loads(LINKS.read_text()) if LINKS.exists() else {}
    links.update({k: v for k, v in a.items() if v})
    LINKS.write_text(json.dumps(links, indent=1))
    table = "\n".join(f"| {label} | {links.get(k) or '_to be added_'} |" for k, label in KEYS)
    block = f"<!-- LINKS:START -->\n| Link | URL |\n|---|---|\n{table}\n<!-- LINKS:END -->"
    text = README.read_text()
    text = re.sub(r"<!-- LINKS:START -->.*?<!-- LINKS:END -->", block, text, flags=re.S)
    README.write_text(text)
    print(json.dumps(links, indent=1))


if __name__ == "__main__":
    main()
