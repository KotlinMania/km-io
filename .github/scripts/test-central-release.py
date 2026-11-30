"""Contract tests for the split Maven Central release assembler (no network or credentials)."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

TOOL = Path(__file__).with_name("central-release.py")
HEAD = "a" * 40
ROOT = "sample"
TARGET = "sample-jvm"
VERSION = "1.2.3"
GROUP = "io.example"
NAMESPACE = "io/example"


class ReleaseShards(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.folder = Path(scratch.name)
        self.shards = self.folder / "shards"
        self.bundle = self.folder / f"{ROOT}-{VERSION}-bundle.zip"
        self.add_package(self.shards / "root", ROOT)
        self.add_package(self.shards / "jvm", TARGET)

    def add_package(self, shard, artifact):
        path = shard / NAMESPACE / artifact / VERSION
        path.mkdir(parents=True)
        stem = f"{artifact}-{VERSION}"
        (path / (stem + ".pom")).write_text(
            f'<project xmlns="http://maven.apache.org/POM/4.0.0"><groupId>{GROUP}</groupId>'
            f'<artifactId>{artifact}</artifactId><version>{VERSION}</version></project>'
        )
        jar = b"fixture bytes"
        filename = stem + ".jar"
        (path / filename).write_bytes(jar)
        component = {"group": GROUP, "module": ROOT, "version": VERSION}
        values = [{"files": [{"url": filename, "size": len(jar), "sha256": hashlib.sha256(jar).hexdigest()}]}]
        if artifact == ROOT:
            (path / (stem + "-kotlin-tooling-metadata.json")).write_text("{}")
            values.append({"available-at": {"group": GROUP, "module": TARGET, "version": VERSION,
                                            "url": f"../../{TARGET}/{VERSION}/{TARGET}-{VERSION}.module"}})
        else:
            component["url"] = f"../../{ROOT}/{VERSION}/{ROOT}-{VERSION}.module"
        (path / (stem + ".module")).write_text(json.dumps({"component": component, "variants": values}))

    def invoke(self, verb, *args, success=True, head=HEAD):
        command = [sys.executable, str(TOOL), verb, *map(str, args), "--head", head, "--group", GROUP,
                   "--name", ROOT, "--version", VERSION]
        result = subprocess.run(command, text=True, capture_output=True)
        self.assertEqual(result.returncode == 0, success, result.stdout + result.stderr)
        return result

    def receipts(self):
        self.invoke("manifest", "--shard", self.shards / "root", "--publications", "kotlinMultiplatform")
        self.invoke("manifest", "--shard", self.shards / "jvm", "--publications", "jvm")

    def assemble(self, **kwargs):
        return self.invoke("assemble", "--input", self.shards, "--output", self.bundle,
                           "--publications", "kotlinMultiplatform,jvm", **kwargs)

    def test_correct_root_link_and_checksums(self):
        self.receipts()
        self.assemble()
        with zipfile.ZipFile(self.bundle) as archive:
            payload = f"{NAMESPACE}/{TARGET}/{VERSION}/{TARGET}-{VERSION}.jar"
            self.assertEqual(archive.read(payload), b"fixture bytes")
            self.assertEqual(archive.read(payload + ".sha256").decode(), hashlib.sha256(b"fixture bytes").hexdigest())
            self.assertNotIn(payload + ".asc", archive.namelist())
            self.assertIsNone(archive.testzip())

    def test_rejects_missing_cohort_and_wrong_source(self):
        self.invoke("manifest", "--shard", self.shards / "root", "--publications", "kotlinMultiplatform")
        self.assertIn("Missing publication IDs", self.assemble(success=False).stderr)
        self.invoke("manifest", "--shard", self.shards / "jvm", "--publications", "jvm", head="b" * 40)
        self.assertIn("Wrong release identity", self.assemble(success=False).stderr)
        self.assertFalse(self.bundle.exists())

    def test_rejects_mutated_payload_after_receipt(self):
        self.receipts()
        file = self.shards / "jvm" / NAMESPACE / TARGET / VERSION / f"{TARGET}-{VERSION}.jar"
        file.write_bytes(b"different")
        self.assertIn("inventory", self.assemble(success=False).stderr)
        self.assertFalse(self.bundle.exists())

    def test_rejects_gradle_link_outside_cohort(self):
        module = self.shards / "root" / NAMESPACE / ROOT / VERSION / f"{ROOT}-{VERSION}.module"
        broken = json.loads(module.read_text())
        broken["variants"][1]["available-at"]["url"] = "https://example.invalid/not-this-release"
        module.write_text(json.dumps(broken))
        self.receipts()
        self.assertIn("Unstaged Gradle variant", self.assemble(success=False).stderr)


if __name__ == "__main__":
    unittest.main()
