#!/usr/bin/env python3
"""Create, verify, and safely restore X-5 Global Space Data Archive backups."""
from __future__ import annotations
import argparse, datetime as dt, hashlib, json, shutil, tarfile, tempfile
from pathlib import Path, PurePosixPath

def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()

def create_backup(source: Path, output: Path) -> dict:
    source = source.resolve()
    if not source.is_dir():
        raise ValueError(f"Archive source directory does not exist: {source}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="x5-archive-backup-") as temp_name:
        staging = Path(temp_name) / "global-archive"
        shutil.copytree(source, staging, ignore=shutil.ignore_patterns("*.tmp", "*.partial", ".DS_Store"))
        files = []
        for path in sorted(p for p in staging.rglob("*") if p.is_file()):
            files.append({"path": path.relative_to(staging).as_posix(), "size_bytes": path.stat().st_size, "sha256": sha256(path)})
        manifest = {
            "schema_version": "1.0", "project": "X-5 GLOBAL SPACE DATA ARCHIVE",
            "created_at_utc": dt.datetime.now(dt.timezone.utc).isoformat().replace("+00:00", "Z"),
            "file_count": len(files), "total_bytes": sum(x["size_bytes"] for x in files), "files": files,
        }
        (staging / "backup-manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temporary = output.with_name(output.name + ".tmp")
        with tarfile.open(temporary, "w:gz") as archive:
            archive.add(staging, arcname="global-archive", recursive=True)
        temporary.replace(output)
    return manifest

def restore_backup(archive_path: Path, output: Path) -> dict:
    archive_path, output = archive_path.resolve(), output.resolve()
    if output.exists():
        raise ValueError(f"Restore destination already exists; refusing to overwrite: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="x5-archive-restore-") as temp_name:
        staging_root = Path(temp_name)
        staging = staging_root / "global-archive"
        staging.mkdir()
        with tarfile.open(archive_path, "r:gz") as archive:
            for member in archive.getmembers():
                name = PurePosixPath(member.name)
                if name.is_absolute() or ".." in name.parts or not name.parts or name.parts[0] != "global-archive":
                    raise ValueError(f"Unsafe path in backup: {member.name}")
                if not (member.isdir() or member.isfile()):
                    raise ValueError(f"Unsupported special file in backup: {member.name}")
                target = staging_root.joinpath(*name.parts)
                if member.isdir():
                    target.mkdir(parents=True, exist_ok=True)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    source = archive.extractfile(member)
                    if source is None:
                        raise ValueError(f"Cannot read backup member: {member.name}")
                    with source, target.open("wb") as destination:
                        shutil.copyfileobj(source, destination)
        manifest_path = staging / "backup-manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest.get("schema_version") != "1.0" or not isinstance(manifest.get("files"), list):
            raise ValueError("Unsupported or malformed backup manifest")
        expected = {}
        for item in manifest["files"]:
            relative = PurePosixPath(item.get("path", ""))
            if relative.is_absolute() or ".." in relative.parts or not relative.parts:
                raise ValueError(f"Unsafe path in backup manifest: {item.get('path')}")
            expected[relative.as_posix()] = item
        actual = {p.relative_to(staging).as_posix(): p for p in staging.rglob("*") if p.is_file() and p.name != "backup-manifest.json"}
        if set(actual) != set(expected):
            raise ValueError("Backup file inventory does not match its manifest")
        for relative, path in actual.items():
            item = expected[relative]
            if path.stat().st_size != item.get("size_bytes") or sha256(path) != item.get("sha256"):
                raise ValueError(f"Backup integrity check failed: {relative}")
        if len(expected) != manifest.get("file_count"):
            raise ValueError("Backup manifest file count is inconsistent")
        shutil.copytree(staging, output)
    return manifest

def self_test() -> None:
    with tempfile.TemporaryDirectory(prefix="x5-backup-test-") as temp_name:
        root = Path(temp_name)
        source = root / "source" / "global-archive"
        source.mkdir(parents=True)
        (source / "latest-status.json").write_text('{"ok":true}\n', encoding="utf-8")
        (source / "timeseries").mkdir()
        (source / "timeseries" / "2026-12-04.json").write_text('[{"source":"test"}]\n', encoding="utf-8")
        backup, restored = root / "snapshot.tar.gz", root / "restored" / "global-archive"
        manifest = create_backup(source, backup)
        verified = restore_backup(backup, restored)
        if manifest["file_count"] != 2 or verified["file_count"] != 2:
            raise RuntimeError("Backup self-test file count mismatch")
        for path in source.rglob("*"):
            if path.is_file() and path.read_bytes() != (restored / path.relative_to(source)).read_bytes():
                raise RuntimeError(f"Backup self-test content mismatch: {path}")
    print("X-5 backup self-test OK: creation, SHA-256 verification, and restore.")

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("create")
    create.add_argument("--source", type=Path, default=Path("data/global-archive"))
    create.add_argument("--output", type=Path, required=True)
    restore = sub.add_parser("restore")
    restore.add_argument("--archive", type=Path, required=True)
    restore.add_argument("--output", type=Path, required=True, help="New destination directory; must not exist")
    sub.add_parser("self-test")
    args = parser.parse_args()
    if args.command == "create":
        manifest = create_backup(args.source, args.output)
        print(json.dumps({"backup": str(args.output), "file_count": manifest["file_count"], "total_bytes": manifest["total_bytes"], "created_at_utc": manifest["created_at_utc"]}, ensure_ascii=False))
    elif args.command == "restore":
        manifest = restore_backup(args.archive, args.output)
        print(json.dumps({"restored_to": str(args.output), "file_count": manifest["file_count"], "created_at_utc": manifest["created_at_utc"], "integrity": "SHA-256 verified"}, ensure_ascii=False))
    else:
        self_test()

if __name__ == "__main__":
    main()
