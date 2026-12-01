"""Describe the actual distributables in a signed offline qualification archive."""

from email import policy
from email.parser import BytesParser
import json
from pathlib import PurePosixPath
import re
import subprocess
from urllib.parse import quote
from zipfile import ZipFile


SBOM = "assets/sbom.cdx.json"
MAX_SBOM_BYTES = 1 << 20
SCHEMA = "http://cyclonedx.org/schema/bom-1.6.schema.json"
LOCK = "source/requirements.lock"
SHA256 = re.compile(r"[0-9a-f]{64}\Z")


def property_record(name, value):
    return {"name": "kavach:" + name, "value": value}


def wheel_component(path):
    with ZipFile(path) as wheel:
        names = wheel.namelist()
        members = [name for name in names if name.endswith(".dist-info/METADATA") and name.count("/") == 1]
        if len(members) != 1 or wheel.getinfo(members[0]).file_size > MAX_SBOM_BYTES:
            raise ValueError(f"Expected a single bounded wheel METADATA file in {path.name}")
        metadata = BytesParser(policy=policy.default).parsebytes(wheel.read(members[0]))
        prefix = members[0].removesuffix("METADATA")
        notices = sorted(name for name in names if name.startswith(prefix) and not name.endswith("/")
                         and (name.startswith(prefix + "licenses/")
                              or PurePosixPath(name).name.lower().startswith(("license", "copying", "notice"))))
    name, version = (str(metadata[key] or "").strip() for key in ("Name", "Version"))
    if not name or not version:
        raise ValueError(f"Missing package name or version in {path.name}")
    normalized = re.sub(r"[-_.]+", "-", name.lower())
    component = {"type": "library", "name": name, "version": version,
                 "purl": f"pkg:pypi/{quote(normalized, safe='')}@{quote(version, safe='')}"}
    expression = str(metadata["License-Expression"] or "").strip()
    legacy = str(metadata["License"] or "").strip()
    classifiers = [str(item).rsplit(" :: ", 1)[-1] for item in metadata.get_all("Classifier", [])
                   if str(item).startswith("License :: ")]
    if expression:
        component["licenses"] = [{"expression": expression}]
    elif legacy.upper() not in {"", "UNKNOWN"} and len(legacy) <= 256 and "\n" not in legacy:
        component["licenses"] = [{"license": {"name": legacy}}]
    elif classifiers:
        component["licenses"] = [{"license": {"name": item}} for item in dict.fromkeys(classifiers)]
    elif legacy.upper() not in {"", "UNKNOWN"}:
        component["properties"] = [property_record("license-metadata", members[0])]
    if notices:
        component.setdefault("properties", []).extend(property_record("wheel-license-file", name) for name in notices)
    return component


def debian_component(path, inventory):
    name, version, arch = subprocess.check_output([
        "dpkg-deb", "--show", "--showformat=${Package}\t${Version}\t${Architecture}", str(path),
    ], text=True).split("\t")
    component = {"type": "application" if name == "haproxy" else "library", "name": name, "version": version,
                 "properties": [property_record("debian-architecture", arch)]}
    notice = f"components/haproxy/notices/{name}.copyright"
    if notice in inventory:
        component["properties"].append(property_record("license-notice", notice))
    return component


def covered_artifacts(inventory):
    return {name: entry["sha256"] for name, entry in inventory.items()
            if name != SBOM and name.startswith(("wheelhouse/", "assets/", "components/"))}


def build_sbom(inputs, manifest, model_assets):
    inventory = {entry["path"]: entry for entry in manifest["artifacts"]}
    covered = covered_artifacts(inventory)
    lock = inventory.get(LOCK)
    if lock is None:
        raise ValueError("Expected the signed Python requirements lock for the SBOM")
    model_entries = {}
    for role, kind in (("model", "machine-learning-model"), ("runtime", "application")):
        record = model_assets[role]
        asset = f"assets/{record['artifact']}"
        notice = f"assets/{record['notice']}"
        if asset not in covered or notice not in covered:
            raise ValueError("Expected signed model, runtime and license notice files for the SBOM")
        model_entries[asset] = {
            "type": kind, "name": record["name"], "version": record["revision"],
            "licenses": [{"license": {"id": record["license"]}}],
            "properties": [property_record("license-notice", notice)],
        }

    components = []
    for name, checksum in sorted(covered.items()):
        if name.startswith("wheelhouse/") and name.endswith(".whl"):
            component = wheel_component(inputs[name])
        elif name.startswith("components/haproxy/binary/") and name.endswith(".deb"):
            component = debian_component(inputs[name], inventory)
        else:
            component = model_entries.get(name, {"type": "file", "name": PurePosixPath(name).name})
        provenance = model_assets["files"].get(name.removeprefix("assets/"))
        if name.startswith("assets/") and provenance:
            component["externalReferences"] = [{"type": "distribution", "url": provenance["url"]}]
        components.append({**component, "bom-ref": name, "hashes": [{"alg": "SHA-256", "content": checksum}]})

    return {"$schema": SCHEMA, "bomFormat": "CycloneDX", "specVersion": "1.6", "version": 1,
            "metadata": {"component": {"type": "application", "name": "kavach-pre-router",
                                       "version": manifest["candidate_commit"]},
                         "properties": [property_record("requirements-lock-sha256", lock["sha256"])]},
            "components": components}


def verify_sbom(payload, manifest):
    try:
        document = json.loads(payload)
        inventory = {entry["path"]: entry for entry in manifest["artifacts"]}
        expected = covered_artifacts(inventory)
        metadata = document["metadata"]
        lock = property_record("requirements-lock-sha256", inventory[LOCK]["sha256"])
        if (document["$schema"] != SCHEMA or document["bomFormat"] != "CycloneDX"
                or document["specVersion"] != "1.6" or document["version"] != 1
                or metadata["component"]["version"] != manifest["candidate_commit"]
                or metadata["properties"] != [lock]):
            raise ValueError
        seen = set()
        for component in document["components"]:
            name = component["bom-ref"]
            checksum = expected[name]
            if (name in seen or SHA256.fullmatch(checksum) is None or not component.get("name")
                    or component["type"] not in {"file", "library", "application", "machine-learning-model"}
                    or (component["type"] != "file" and not component.get("version"))
                    or component["hashes"] != [{"alg": "SHA-256", "content": checksum}]):
                raise ValueError
            seen.add(name)
        if seen != set(expected):
            raise ValueError
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        raise ValueError("SBOM does not match the signed archive inventory and requirements lock") from error
