from zipfile import ZipFile

import pytest

from evaluation.qualification import pack


@pytest.fixture
def offline_bundle_assets(tmp_path, monkeypatch):
    assets, wheels = tmp_path / "assets", tmp_path / "wheels"
    assets.mkdir()
    wheels.mkdir()
    filename = wheels / "fixture-1.0-py3-none-any.whl"
    with ZipFile(filename, "w") as archive:
        archive.writestr("fixture-1.0.dist-info/METADATA", "Metadata-Version: 2.4\nName: fixture\nVersion: 1.0\n"
                         "License-Expression: MIT\nLicense-File: LICENSE\n\n")
        archive.writestr("fixture-1.0.dist-info/licenses/LICENSE", "Fictional test notice\n")
    files = {}
    records = {"files": files}
    for role, artifact, notice, license_id in (
        ("model", "fixture.gguf", "model-LICENSE", "Apache-2.0"),
        ("runtime", "fixture-runtime.tar", "runtime-LICENSE", "MIT"),
    ):
        records[role] = {"name": f"Fixture {role}", "artifact": artifact, "notice": notice,
                         "license": license_id, "revision": "1.0"}
        for name in (artifact, notice):
            (assets / name).write_bytes(f"synthetic {name}\n".encode())
            files[name] = {"sha256": pack.digest(assets / name), "url": f"https://example.invalid/{name}"}
    monkeypatch.setattr(pack, "verify_assets", lambda *_: records)
    return assets, wheels
