#!/usr/bin/env python3
"""Join exact-head Maven publication shards, with fail-closed cross-variant checks."""
import argparse
import base64
import hashlib
import json
import os
import posixpath
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
import zipfile

MANIFEST = "central-shard-manifest.json"
PAYLOAD_TYPES = {".aar", ".jar", ".klib", ".module", ".pom", ".zip"}
CHECKSUMS = ("md5", "sha1", "sha256", "sha512")
SAFE = re.compile(r"[A-Za-z0-9._-]+")


def fail(message):
    raise SystemExit(message)


def digest(path, algorithm="sha256"):
    with path.open("rb") as data:
        return hashlib.file_digest(data, algorithm).hexdigest()


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def identity(args):
    if not re.fullmatch("[0-9a-f]{40}", args.head):
        fail("Expected an exact 40-character Git SHA")
    if not all(SAFE.fullmatch(text) and text not in {".", ".."} for text in (args.name, args.version, *args.group.split("."))):
        fail("Invalid Maven coordinate")
    if args.version.endswith("-SNAPSHOT"):
        fail("Central release shards must not be SNAPSHOTs")
    return {key: getattr(args, key) for key in ("head", "group", "name", "version")}


def publication_ids(value):
    ids = value.split(",")
    if not all(re.fullmatch("[A-Za-z][A-Za-z0-9]*", item) for item in ids) or len(set(ids)) != len(ids):
        fail(f"Invalid or duplicate publication IDs: {value}")
    return set(ids)


def artifact_coordinate(relative, meta):
    path = PurePosixPath(relative)
    prefix = tuple(meta["group"].split("."))
    if path.parts[:len(prefix)] != prefix or len(path.parts) != len(prefix) + 3:
        fail(f"Unexpected Maven staged path: {relative}")
    artifact, version, filename = path.parts[-3:]
    name = meta["name"]
    if not (artifact == name or artifact.startswith(name + "-")) or not SAFE.fullmatch(artifact):
        fail(f"Unexpected Maven artifact: {artifact}")
    if version != meta["version"] or not filename.startswith(f"{artifact}-{version}") or not SAFE.fullmatch(filename):
        fail(f"Unexpected publication version or filename: {relative}")
    return artifact


def inventory(root, meta):
    if not root.is_dir() or root.is_symlink():
        fail(f"Missing shard directory: {root}")
    artifacts = {}
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            fail(f"Symbolic links are not allowed in a publication shard: {path}")
        if path.is_dir() or path.name == MANIFEST:
            continue
        if not path.is_file():
            fail(f"Not a regular file: {path}")
        if path.name.startswith("maven-metadata.xml") or path.suffix in {f".{c}" for c in CHECKSUMS}:
            continue
        relative = path.relative_to(root).as_posix()
        artifact = artifact_coordinate(relative, meta)
        tooling_metadata = f"{meta['name']}-{meta['version']}-kotlin-tooling-metadata.json"
        if path.suffix not in PAYLOAD_TYPES and (artifact != meta["name"] or path.name != tooling_metadata):
            fail(f"Unexpected file in staged publication: {path}")
        artifacts[relative] = digest(path)
    if not artifacts:
        fail(f"No Maven artifacts staged at {root}")
    return artifacts


def coordinates(files, meta):
    return {artifact_coordinate(path, meta) for path in files}


def check_publications(files, meta, ids):
    name = meta["name"]
    specials = {"wasmJs": "wasm-js", "wasmWasi": "wasm-wasi"}
    expected = {name if item == "kotlinMultiplatform" else name + "-" + specials.get(item, item.lower()) for item in ids}
    actual = coordinates(files, meta)
    if len(expected) != len(ids) or actual != expected:
        fail(f"Unexpected staged coordinates: missing {sorted(expected - actual)}; extra {sorted(actual - expected)}")


def write_manifest(args):
    root = args.shard
    meta = identity(args)
    ids = publication_ids(args.publications)
    files = inventory(root, meta)
    coords = coordinates(files, meta)
    check_publications(files, meta, ids)
    receipt = {**meta, "publications": sorted(ids), "files": files}
    (root / MANIFEST).write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"Verified {len(files)} files for {', '.join(sorted(coords))}")


def package_prefix(meta, artifact):
    return f"{meta['group'].replace('.', '/')}/{artifact}/{meta['version']}/{artifact}-{meta['version']}"


def validate_maven(files, meta):
    name, group, version = (meta[k] for k in ("name", "group", "version"))
    coords = coordinates(files, meta)
    if name not in coords:
        fail("A KMP root publication is required")
    seen_targets = set()
    for artifact in sorted(coords):
        base = package_prefix(meta, artifact)
        if base + ".pom" not in files or base + ".module" not in files:
            fail(f"Missing primary POM or Gradle module metadata for {artifact}")
        pom = ET.parse(files[base + ".pom"]).getroot()
        if tuple(pom.findtext(f"{{*}}{key}") for key in ("groupId", "artifactId", "version")) != (group, artifact, version):
            fail(f"POM coordinate mismatch: {artifact}")
        module = read_json(files[base + ".module"])
        component = module.get("component", {})
        component_coordinate = tuple(component.get(key) for key in ("group", "module", "version"))
        component_url = component.get("url")
        if component_coordinate != (group, artifact, version):
            if (artifact == name or component_coordinate != (group, name, version)
                    or not isinstance(component_url, str)
                    or posixpath.normpath(posixpath.join(posixpath.dirname(base), component_url))
                    != package_prefix(meta, name) + ".module"):
                fail(f"Gradle module coordinate mismatch: {artifact}")
        substantive = False
        for variant in module.get("variants", []):
            target = variant.get("available-at")
            if target is not None:
                module_name = target.get("module")
                target_url = target.get("url")
                if ((target.get("group"), target.get("version")) != (group, version) or module_name not in coords
                        or not isinstance(target_url, str)
                        or posixpath.normpath(posixpath.join(posixpath.dirname(base), target_url))
                        != package_prefix(meta, module_name) + ".module"):
                    fail(f"Unstaged Gradle variant from {artifact}: {target}")
                if artifact == name:
                    seen_targets.add(module_name)
            for item in variant.get("files", []):
                filename = item.get("url") or item.get("name")
                if not isinstance(filename, str) or not SAFE.fullmatch(filename):
                    fail(f"Unexpected Gradle payload path: {filename}")
                file = files.get(str(PurePosixPath(base).with_name(filename)))
                if file is None or (item.get("size") is not None and file.stat().st_size != item["size"]):
                    fail(f"Missing or incorrectly sized Gradle payload: {artifact}/{filename}")
                if item.get("sha256") and digest(file) != item["sha256"]:
                    fail(f"Gradle metadata checksum mismatch: {artifact}/{filename}")
                if file.suffix in {".jar", ".aar", ".klib", ".zip"} and not filename.endswith(("-sources.jar", "-javadoc.jar")):
                    substantive = True
        if not substantive:
            fail(f"No primary binary payload in Gradle module: {artifact}")
    if coords - {name} != seen_targets:
        fail(f"KMP root module does not advertise exactly the staged targets: missing {sorted((coords - {name}) - seen_targets)}")


def gpg_environment(folder):
    key = os.environ.get("CENTRAL_SIGNING_KEY", "")
    password = os.environ.get("CENTRAL_SIGNING_PASSWORD", "")
    key_id = os.environ.get("CENTRAL_SIGNING_KEY_ID", "").removeprefix("0x")
    if not key:
        fail("CENTRAL_SIGNING_KEY required for a signed release")
    folder.mkdir(mode=0o700)
    command = ["gpg", "--batch", "--yes", "--homedir", str(folder)]
    if not key.lstrip().startswith("-----BEGIN PGP"):
        try:
            key = base64.b64decode(key, validate=True)
        except ValueError:
            fail("Signing key is neither armored OpenPGP nor valid base64")
    else:
        key = key.encode()
    subprocess.run(command + ["--import"], input=key, check=True, capture_output=True)
    if key_id:
        if not re.fullmatch("[0-9a-fA-F]{8,40}", key_id):
            fail("CENTRAL_SIGNING_KEY_ID must be a hex key ID")
        command += ["--local-user", key_id]
    return command + ["--pinentry-mode", "loopback", "--passphrase-fd", "0"], (password + "\n").encode()


def assemble(args):
    meta = identity(args)
    expected = publication_ids(args.publications)
    if not args.input.is_dir():
        fail(f"Missing artifact input directory: {args.input}")
    all_files = {}
    seen_ids = set()
    for manifest in sorted(args.input.rglob(MANIFEST)):
        if manifest.is_symlink():
            fail(f"Receipt is a symbolic link: {manifest}")
        receipt = read_json(manifest)
        if any(receipt.get(key) != value for key, value in meta.items()):
            fail(f"Wrong release identity: {manifest}")
        ids = publication_ids(",".join(receipt["publications"]))
        if seen_ids & ids:
            fail(f"Duplicate publication ownership: {sorted(seen_ids & ids)}")
        seen_ids |= ids
        files = inventory(manifest.parent, meta)
        if files != receipt.get("files"):
            fail(f"Shard file inventory changed: {manifest}")
        check_publications(files, meta, ids)
        if all_files.keys() & files.keys():
            fail(f"Conflicting artifact files: {sorted(all_files.keys() & files.keys())}")
        all_files.update({path: manifest.parent / path for path in files})
    if seen_ids != expected:
        fail(f"Missing publication IDs {sorted(expected - seen_ids)}; unexpected {sorted(seen_ids - expected)}")
    validate_maven(all_files, meta)
    expected_filename = f"{meta['name']}-{meta['version']}-bundle.zip"
    if args.output.name != expected_filename:
        fail(f"Bundle filename must be {expected_filename}")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with (tempfile.TemporaryDirectory(prefix="central-release-", dir=args.output.parent) as temp,
          tempfile.TemporaryDirectory(prefix="km-gpg-", dir="/tmp") as key_temp):
        folder = Path(temp)
        if args.sign:
            command, password = gpg_environment(Path(key_temp) / "gnupg")
        temporary_bundle = folder / expected_filename
        with zipfile.ZipFile(temporary_bundle, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=2) as bundle:
            for index, (relative, source) in enumerate(sorted(all_files.items())):
                bundle.write(source, relative)
                for algorithm in CHECKSUMS:
                    bundle.writestr(relative + "." + algorithm, digest(source, algorithm))
                if args.sign:
                    signature = folder / (str(index) + ".asc")
                    subprocess.run(command + ["--armor", "--detach-sign", "--output", str(signature), str(source)],
                                   input=password, check=True, capture_output=True)
                    bundle.write(signature, relative + ".asc")
                    signature.unlink()
        shutil.move(temporary_bundle, args.output)
    print(f"Assembled {'signed' if args.sign else 'unsigned'} {args.output} with {len(all_files)} validated Maven artifacts")


def plan(args):
    props = {}
    for line in args.project.read_text(encoding="utf-8").splitlines():
        key, equal, value = line.partition("=")
        if equal and not key.lstrip().startswith("#"):
            props[key.strip()] = value.strip()
    def enabled(name):
        return props.get(f"project.target.{name}", "true").lower() != "false"
    groups = [
        ("apple-root", "macos-latest", [
            ("kotlinMultiplatform", None), ("macosArm64", "macosArm64Test"),
            ("iosArm64", None), ("iosSimulatorArm64", "iosSimulatorArm64Test"),
            ("tvosArm64", None), ("tvosSimulatorArm64", "tvosSimulatorArm64Test"),
            ("watchosDeviceArm64", None), ("watchosSimulatorArm64", "watchosSimulatorArm64Test")]),
        ("jvm-and-web", "ubuntu-26.04", [
            ("jvm", "jvmTest"), ("js", "jsNodeTest"), ("wasmJs", "wasmJsNodeTest"), ("wasmWasi", "wasmWasiNodeTest")]),
        ("android", "ubuntu-26.04", [
            ("android", "testAndroidHostTest verifyAndroidDeviceTestResults"),
            ("androidNativeArm64", "androidNativeArm64TestBinaries"),
            ("androidNativeX64", "androidNativeX64TestBinaries")]),
        ("linux-x64", "ubuntu-26.04", [("linuxX64", "linuxX64Test")]),
        ("linux-arm64", "ubuntu-26.04-arm", [("linuxArm64", "linuxArm64Test")]),
        ("windows", "windows-latest", [("mingwX64", "mingwX64Test")]),
    ]
    matrix, expected = [], []
    for shard, runner, entries in groups:
        selected = [(name, task) for name, task in entries if name == "kotlinMultiplatform" or enabled(name)]
        if not selected:
            continue
        publications = [name for name, _ in selected]
        tasks = ["setupAndroidSdk"] if shard == "android" else []
        tasks.extend(task for _, task in selected if task)
        if "jvm" in publications and props.get("project.ffi.jvm", "").lower() == "true":
            tasks.append("verifyJniDistribution")
        matrix.append({"shard": shard, "runner": runner, "publications": ",".join(publications), "gradle_tasks": " ".join(tasks)})
        expected.extend(publications)
    print(f"matrix={json.dumps({'include': matrix}, separators=(',', ':'))}")
    print(f"publications={','.join(expected)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    planner = sub.add_parser("plan")
    planner.add_argument("--project", required=True, type=Path)
    manifest = sub.add_parser("manifest")
    manifest.add_argument("--shard", required=True, type=Path)
    assembler = sub.add_parser("assemble")
    assembler.add_argument("--input", required=True, type=Path)
    assembler.add_argument("--output", required=True, type=Path)
    assembler.add_argument("--sign", action="store_true")
    for command in (manifest, assembler):
        for key in ("head", "group", "name", "version", "publications"):
            command.add_argument("--" + key, required=True)
    args = parser.parse_args()
    {"plan": plan, "manifest": write_manifest, "assemble": assemble}[args.command](args)


if __name__ == "__main__":
    main()
