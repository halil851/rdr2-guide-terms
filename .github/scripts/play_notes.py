"""Publish only public listing notes. No Play Console credentials required."""
import concurrent.futures
import html
import json
from pathlib import Path
import re
import urllib.request

PACKAGE = "com.halildikisli.rdr2guide"
LOCALES = "en-US tr-TR de-DE fr-FR es-ES es-419 it-IT ja-JP ko-KR pl-PL pt-BR ar-SA zh-Hans".split()
OUTPUT = Path("android-release-notes.json")


def parse(page, package=PACKAGE):
    match = re.search(r"""AF_initDataCallback\(\{key: ['"]ds:5['"].*?data:(.*?),\s*sideChannel:""", page, re.S)
    if not match:
        raise ValueError("Play listing data missing")
    payload = json.loads(match[1])[1]
    if payload[3]["12"][0][0] != package:
        raise ValueError("Unexpected app")
    data = payload[2]

    def field(n):
        if isinstance(data[-1], dict) and str(n) in data[-1]:
            return data[-1][str(n)]
        return data[n - 1] if n <= len(data) and not isinstance(data[n - 1], dict) else None

    version = field(141)[0][0][0]
    if not re.fullmatch(r"\d+(?:\.\d+){1,3}", version):
        raise ValueError("Unexpected version")
    notes = field(145)
    if not notes:
        return version, ""
    body = re.sub(r"<br\s*/?>", "\n", notes[1][1], flags=re.I)
    return version, html.unescape(re.sub(r"<[^>]+>", "", body)).strip()[:2000]


def fetch(locale):
    lang, region = locale.split("-")
    country = {"419": "MX", "Hans": "TW"}.get(region, region)
    language = locale if locale in ("es-419", "zh-Hans", "pt-BR") else lang
    url = f"https://play.google.com/store/apps/details?id={PACKAGE}&hl={language}&gl={country}"
    with urllib.request.urlopen(url, timeout=20) as response:
        return parse(response.read().decode("utf-8"))


def sync():
    previous = json.loads(OUTPUT.read_text()) if OUTPUT.exists() else {}
    versions = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        tasks = {tag: pool.submit(fetch, tag) for tag in LOCALES}
        for tag, task in tasks.items():
            try:
                version, body = task.result()
            except Exception as exc:
                print(tag, "lookup failed", exc)
                continue
            print(tag, version, len(body), "characters")
            versions.setdefault(version, {})
            if body:
                versions[version][tag] = body
    if not versions:
        raise RuntimeError("No valid Play responses")
    key = lambda v: tuple(map(int, v.split(".")))
    latest = max(versions, key=key)
    if previous and key(previous["version"]) > key(latest):
        return
    notes = previous["notes"] if previous.get("version") == latest else {}
    notes.update(versions[latest])
    result = {"version": latest, "notes": notes}
    OUTPUT.write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    sync()
