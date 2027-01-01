#!/usr/bin/env python3
"""Stage a verified public-only snapshot; never write to either legacy repo."""
import argparse
import hashlib
import html
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import tarfile
import urllib.error
import urllib.parse
import urllib.request

SOURCES = {
    "cdn": ("macau-bus-data", "gh-pages", ""),
    "bus": ("macau-bus-data", "main", "sources/bus-catalogue/"),
    "dsat": ("macau-gtfs-data", "main", "sources/dsat/"),
}
ROOT_JSON = {
    "bus-stops.json", "bus_departure_baseline.json",
    "corridor-baseline-manifest.json", "journey-detours.json",
    "journey-seasonal-service.json", "mini-macau-bus-service-hours.json",
    "model-manifest.json", "official-geometry-manifest.json", "operators.json",
    "parking_analytics.json", "predict_results.json", "road-runtime-manifest.json",
    "route-metadata.json", "route-stops.json", "route_polylines.json",
    "segment_times.json", "segment_times_v2.json", "static-bus-manifest.json",
}
BUS_FILES = {"bus-stops.json", "operators.json", "route-metadata.json",
             "route-stops.json", "segment_times.json"}
DSAT_FILES = {"bus-stops.json", "operators.json", "route-metadata.json",
              "route-stops.json", "dsat-data/BUS_POLE.csv", "dsat-data/ROUTE_NETWORK.csv"}
REQUIRED = {
    "cdn": {"bus-stops.json", "operators.json", "route-metadata.json", "route-stops.json",
            "route_polylines.json", "static-bus-manifest.json", "official-geometry-manifest.json",
            "segment_times.json", "segment_times_v2.json", "model-manifest.json",
            "journey-seasonal-service.json", "journey-detours.json", "lrt/lrt-manifest.json",
            "road-runtime-manifest.json", "models/eta/latest.json"},
    "bus": BUS_FILES,
    "dsat": DSAT_FILES,
}
SAFE_DIRS = {"corridor-baseline", "lrt", "models", "road-eta"}
# Fail closed if private/raw material is accidentally placed under a public prefix.
BLOCKED_PATH_TOKENS = {"raw", "logs", "deep_scan", "private", "secrets", "credentials",
                       "token", "tokens", "capture", "captures", "observations", "research"}
MAX_BLOB = 90 * 1024 * 1024
MAX_ARCHIVE = 400 * 1024 * 1024
FROZEN_DSAT_DIR = Path(__file__).resolve().parent.parent / "source-data/dsat"
FROZEN_DSAT_COMMIT = "9ef2472d586eedb401b33aacc8ef1f06a0b7d45b"

def safe_path(path):
    p = PurePosixPath(path)
    return (not p.is_absolute() and all(re.fullmatch(r"[A-Za-z0-9_.-]+", q)
            and q not in {".", "..", ".git"} and not q.startswith(".")
            for q in p.parts))

def allowed(kind, path):
    if not safe_path(path):
        return False
    tokens = set(re.split(r"[/_.-]", path.lower()))
    if tokens.intersection(BLOCKED_PATH_TOKENS):
        return False
    if kind == "bus":
        return path in BUS_FILES
    if kind == "dsat":
        return path in DSAT_FILES
    if path in ROOT_JSON or path == "journey-baseline-v1.json.gz":
        return True
    if re.fullmatch(r"route_polylines_[0-9]{8}_[0-9a-f]+\.(?:audit\.|manifest\.)?json", path):
        return True
    p = PurePosixPath(path)
    return (p.parts[0] in SAFE_DIRS and len(p.parts) > 1
            and (path.endswith(".json") or path.endswith(".json.gz") or path.endswith(".glb")))

def http(url, max_bytes, token=None):
    headers = {"User-Agent": "ParkGo-public-transit-mirror/1", "Accept": "*/*"}
    if token and url.startswith("https://api.github.com/"):
        headers["Authorization"] = "Bearer " + token
        headers["Accept"] = "application/vnd.github+json"
    req = urllib.request.Request(url, headers=headers)
    try:
        response = urllib.request.urlopen(req, timeout=60)
    except urllib.error.HTTPError as exc:
        if token and exc.code in (401, 403, 404):
            return http(url, max_bytes)
        raise
    with response:
        result = response.read(max_bytes + 1)
        if len(result) > max_bytes:
            raise ValueError("download exceeds size bound")
        return result

def api_json(path):
    return json.loads(http("https://api.github.com/repos/ChiHin-Lio/" + path,
                           8 * 1024 * 1024, os.getenv("GH_TOKEN")))

def get_tree(kind, offline):
    if kind == "dsat":
        raise ValueError("historical DSAT source is local-only")
    repo, branch, _ = SOURCES[kind]
    if offline:
        pin = json.loads((offline / "pins.json").read_text())[kind]
        tree = json.loads((offline / (kind + ".tree.json")).read_text())
    else:
        pin = api_json(repo + "/branches/" + branch)["commit"]["sha"]
        tree = api_json(repo + "/git/trees/" + pin + "?recursive=true")
    if not re.fullmatch("[0-9a-f]{40}", pin) or tree.get("truncated") is not False:
        raise ValueError("unverified commit or truncated Git tree")
    blobs = {}
    rejected = []
    for item in tree["tree"]:
        if item["type"] != "blob":
            continue
        path = item["path"]
        if allowed(kind, path):
            if item["mode"] != "100644" or item["size"] < 0 or item["size"] > MAX_BLOB:
                raise ValueError("unexpected public data blob: " + path)
            if path in blobs:
                raise ValueError("duplicate input " + path)
            blobs[path] = item
        elif kind == "cdn":
            # The serving branch is intentionally strict: any new path requires review.
            rejected.append(path)
    if rejected:
        raise ValueError("unrecognized Pages artifacts: " + ", ".join(rejected))
    if not REQUIRED[kind].issubset(blobs):
        raise ValueError("required data missing: " + ", ".join(sorted(REQUIRED[kind] - blobs.keys())))
    return pin, blobs

def read_archive(kind, pin, blobs, offline):
    if kind == "dsat":
        raise ValueError("historical DSAT source is local-only")
    repo, _, _ = SOURCES[kind]
    # Full serving archive contains only files already publicly served. For catalogue
    # inputs download selected raw blobs only; never download their historical raw logs.
    if offline:
        archive = (offline / (kind + ".tar.gz")).read_bytes()
    elif kind == "cdn":
        archive = http("https://codeload.github.com/ChiHin-Lio/" + repo + "/tar.gz/" + pin, MAX_ARCHIVE)
    else:
        return {path: http("https://raw.githubusercontent.com/ChiHin-Lio/" + repo
                           + "/" + pin + "/" + urllib.parse.quote(path), MAX_BLOB)
                for path in blobs}
    files = {}
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
        for member in tar:
            _, sep, path = member.name.partition("/")
            if not sep or path not in blobs:
                continue
            if not member.isfile() or member.size != blobs[path]["size"] or path in files:
                raise ValueError("unsafe or inconsistent public archive member " + path)
            files[path] = tar.extractfile(member).read()
    if set(files) != set(blobs):
        raise ValueError("archive/tree mismatch")
    return files

def git_blob_sha(data):
    return hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()

def verify_data(kind, pin, blobs, files):
    for path, data in files.items():
        if len(data) != blobs[path]["size"] or git_blob_sha(data) != blobs[path]["sha"]:
            raise ValueError("Git blob integrity failure: " + kind + "/" + path)
        if path.endswith(".json"):
            try:
                json.loads(data)
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ValueError("invalid JSON: " + path) from exc
        elif path.endswith(".glb"):
            if data[:4] != b"glTF":
                raise ValueError("invalid binary glTF: " + path)
        elif path.endswith(".json.gz"):
            if data[:2] != b"\x1f\x8b":
                raise ValueError("invalid gzip: " + path)

def read_frozen_dsat(root=FROZEN_DSAT_DIR):
    """Read the pinned six-file historical public source; never call the old repo."""
    snapshot = json.loads((root / "SNAPSHOT.json").read_text(encoding="utf-8"))
    if (snapshot.get("schemaVersion") != 1 or
        snapshot.get("status") != "historical-source-snapshot-not-live-feed" or
        snapshot.get("repo") != "ChiHin-Lio/macau-gtfs-data" or
        snapshot.get("branch") != "main" or
        snapshot.get("commit") != FROZEN_DSAT_COMMIT or
        set(snapshot.get("files", {})) != DSAT_FILES):
        raise ValueError("unexpected frozen DSAT provenance or file set")
    actual = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}
    if actual != DSAT_FILES | {"SNAPSHOT.json"}:
        raise ValueError("unexpected file in frozen DSAT snapshot")
    blobs, files = {}, {}
    for path, item in snapshot["files"].items():
        target = root / path
        if (not allowed("dsat", path) or target.is_symlink() or
            not target.resolve().is_relative_to(root.resolve())):
            raise ValueError("unsafe frozen DSAT path: " + path)
        data = target.read_bytes()
        if hashlib.sha256(data).hexdigest() != item["sha256"]:
            raise ValueError("frozen DSAT SHA-256 mismatch: " + path)
        blobs[path] = {"size": item["bytes"], "sha": item["gitBlobSha"]}
        files[path] = data
    verify_data("dsat", FROZEN_DSAT_COMMIT, blobs, files)
    return FROZEN_DSAT_COMMIT, blobs, files

def write_index(out, manifest):
    links = [
        ("巴士站點", "bus-stops.json"), ("路線資料", "route-metadata.json"),
        ("站序", "route-stops.json"), ("官方路線幾何", "route_polylines.json"),
        ("輕軌時刻表清單", "lrt/lrt-manifest.json"), ("ETA 模型清單", "models/eta/latest.json"),
        ("道路模型清單", "road-runtime-manifest.json"), ("DSAT 來源站點", "sources/dsat/bus-stops.json"),
        ("DSAT 來源路線", "sources/dsat/route-metadata.json"),
        ("完整 SHA-256 來源清單", "_mirror-manifest.json"),
    ]
    rows = "\n".join(f'<li><a href="{html.escape(url)}">{html.escape(label)}</a></li>' for label, url in links)
    (out / "index.html").write_text(f"""<!doctype html><html lang="zh-Hant"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>澳門交通開放資料 | Macau Transit Data</title>
<style>body{{font:16px system-ui;max-width:760px;margin:40px auto;padding:0 20px;color:#163b34}}a{{color:#166453}}li{{margin:10px 0}}small{{color:#555}}</style>
<h1>澳門交通開放資料</h1><p>Macau Transit Data · ParkGo 公共資料鏡像</p>
<p>巴士、輕軌、路線幾何及公開 ETA 資產。不是官方 GTFS feed。舊資料入口保持不變。</p>
<ul>{rows}</ul><small>已驗證 {len(manifest['files'])} 個公開檔案；來源版本與 SHA-256 請參閱完整清單。</small>
</html>
""", encoding="utf-8")
    (out / ".nojekyll").write_bytes(b"")

def stage(out, offline=None):
    if out.exists() and any(out.iterdir()):
        raise ValueError("output must be new or empty")
    out.mkdir(parents=True, exist_ok=True)
    manifest = {"schemaVersion": 1, "mode": "verified-public-shadow-mirror",
                "notes": ["No official GTFS feed is claimed.",
                          "Root serving files retain original bytes, including existing absolute legacy URLs in road-runtime-manifest.json.",
                          "raw_logs, deep_scan, research notebooks and private capture material excluded."],
                "sources": {}, "files": {}}
    for kind, (repo, branch, prefix) in SOURCES.items():
        if kind == "dsat":
            pin, blobs, files = read_frozen_dsat()
        else:
            pin, blobs = get_tree(kind, offline)
            files = read_archive(kind, pin, blobs, offline)
            verify_data(kind, pin, blobs, files)
        manifest["sources"][kind] = {"repo": "ChiHin-Lio/" + repo, "branch": branch,
                                      "commit": pin, "files": len(files)}
        for path, data in sorted(files.items()):
            dest = prefix + path
            if dest in manifest["files"]:
                raise ValueError("collision: " + dest)
            target = out / dest
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            manifest["files"][dest] = {"source": kind, "sourcePath": path,
                                        "bytes": len(data), "gitBlobSha": blobs[path]["sha"],
                                        "sha256": hashlib.sha256(data).hexdigest()}
    # The older DSAT/raw-source files never override newer canonical root serving files.
    write_index(out, manifest)
    (out / "_mirror-manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return manifest

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--offline", type=Path, help="for replay of locally pinned, public snapshots")
    a = p.parse_args()
    manifest = stage(a.output, a.offline)
    print(json.dumps({"files": len(manifest["files"]), "sources": manifest["sources"]}, indent=2))

if __name__ == "__main__":
    main()
