#!/usr/bin/env python3
"""Package the probe, or additionally compile the disposable emulator overlays."""
import argparse
import hashlib
import os
from pathlib import Path
import re
import subprocess
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
MOD = ROOT / "module"
DIST = ROOT / "dist"
VERSION = re.search("^version=(.*)$", (MOD / "module.prop").read_text(), re.M)[1]
COMPONENT = r"[a-zA-Z][a-zA-Z0-9_.]+/[a-zA-Z][a-zA-Z0-9_.$]+"


def run(*args):
    subprocess.run(args, check=True)


def profiles():
    result = {}
    for path in sorted((MOD / "adapters").glob("*/profile")):
        adapter = path.parent.name
        fields = path.read_text().splitlines()
        data = dict(row.split("=", 1) for row in fields)
        if (not re.fullmatch("[a-z][a-z0-9_-]+", adapter) or adapter in {"none", "auto", "ambiguous"}
                or len(fields) != len(data) or set(data) != {"platform", "sdk", "model", "mode", "component", "service"}
                or data["sdk"] != "36" or (data["platform"], data["mode"]) not in
                {("coloros", "observe"), ("aosp", "snapshot")}
                or not all(re.fullmatch(COMPONENT, data[k]) for k in ("component", "service"))
                or data["component"].split("/")[0] != data["service"].split("/")[0]):
            raise ValueError(path)
        result[path.parent.relative_to(MOD).as_posix()] = data
    if not result:
        raise ValueError("no adapters")
    return result


def overlay(target, tmp, tools, jar, key):
    res = tmp / "res"
    (res / "values").mkdir(parents=True)
    (res / "xml").mkdir()
    (res / "values" / "strings.xml").write_text(
        f'<resources><string name="selected_recents" translatable="false">{target}</string></resources>')
    (res / "xml" / "map.xml").write_text(
        '<overlay><item target="string/config_recentsComponentName" value="@string/selected_recents"/></overlay>')
    manifest = tmp / "AndroidManifest.xml"
    manifest.write_text("""<manifest xmlns:android="http://schemas.android.com/apk/res/android"
        package="dev.lightjunction.recentslab.overlay" android:versionCode="1">
        <overlay android:targetPackage="android" android:resourcesMap="@xml/map"
                 android:isStatic="true" android:priority="999"/>
        <application android:hasCode="false"/>
    </manifest>""")
    apk = tmp / "recents.apk"
    run(tools / "aapt2", "compile", "--dir", res, "-o", tmp / "res.zip")
    run(tools / "aapt2", "link", "-I", jar, "--min-sdk-version", "36", "--target-sdk-version", "36",
        "--no-resource-deduping", "--no-resource-removal", "--manifest", manifest, "-o", apk, tmp / "res.zip")
    run(tools / "apksigner", "sign", "--ks", key, "--ks-pass", "pass:ephemeral", apk)
    run(tools / "apksigner", "verify", "--verbose", apk)
    with zipfile.ZipFile(apk) as z:
        if any(p.endswith(".dex") for p in z.namelist()):
            raise ValueError("executable overlay")
    return apk.read_bytes()


def package(flavor, entries):
    dest = DIST / f"RecentsLab-{VERSION}-{flavor}.zip"
    with zipfile.ZipFile(dest, "w") as z:
        for name, content in sorted(entries.items()):
            info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            info.external_attr = (0o100755 if name.endswith(".sh") else 0o100644) << 16
            z.writestr(info, content, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    digest = hashlib.sha256(dest.read_bytes()).hexdigest()
    print(digest, dest.name, flush=True)
    (DIST / (dest.name + ".sha256")).write_text(f"{digest}  {dest.name}\n")


def build(lab=False):
    DIST.mkdir(exist_ok=True)
    configs = profiles()
    # Explicit allowlist. The probe never includes installer hooks, mounts or APKs.
    base = {p: (MOD / p).read_bytes() for p in ("module.prop", "ctl.sh", "action.sh", "core/probe.sh")}
    base["LICENSE"] = (ROOT / "LICENSE").read_bytes()
    for folder in configs:
        base[folder + "/profile"] = (MOD / folder / "profile").read_bytes()
    package("probe", {**base, "skip_mount": b""})
    if not lab:
        return
    sdk = Path(os.environ.get("ANDROID_HOME", os.environ.get("ANDROID_SDK_ROOT", ".")))
    tools = Path(os.environ.get("BUILD_TOOLS", sdk / "build-tools/36.0.0"))
    jar = Path(os.environ.get("ANDROID_JAR", sdk / "platforms/android-36/android.jar"))
    base["module.prop"] = base["module.prop"].split(b"description=")[0] + (
        b"description=Experimental AOSP API 36 emulator only. Snapshot required. Never install on phones.\n")
    for p in ("lab.sh", "customize.sh"):
        base[p] = (MOD / p).read_bytes()
    with tempfile.TemporaryDirectory() as d:
        key = Path(d) / "scratch.p12"
        run("keytool", "-genkeypair", "-alias", "avd", "-keystore", key, "-storepass", "ephemeral",
            "-keyalg", "RSA", "-keysize", "2048", "-dname", "CN=RecentsLab disposable emulator", "-validity", "365")
        for folder, data in configs.items():
            if data["mode"] == "snapshot":
                print("Building overlay for", data["component"], flush=True)
                apk = overlay(data["component"], Path(d) / folder, tools, jar, key)
                base[folder + "/recents.apk"] = apk
                base[folder + "/recents.sha256"] = hashlib.sha256(apk).hexdigest().encode() + b"\n"
    package("avd-only", base)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lab", action="store_true", help="also build SDK 36 AVD-only package")
    build(parser.parse_args().lab)
