#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""D 组：校验 render-data.json 与 render-manifest.json 的哈希绑定。

这解决的是「两个文件是否对应同一次生成产物」：
- 重新计算 SHA-256(render-data.json)，必须等于 manifest.output.dataSha256；
- manifest.inputs 必须与 render-data 的 provenance / evidence.inputs 一致。

它不重新执行标定，也不把 manifest 当数字签名；真实性仍由 prepare 门禁负责。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path


class VerifyError(Exception):
    def __init__(self, code: str, detail: str) -> None:
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="校验 render-data / manifest 哈希绑定")
    parser.add_argument("--data", required=True)
    parser.add_argument("--manifest", required=True)
    args = parser.parse_args(argv)
    data_path, manifest_path = Path(args.data), Path(args.manifest)

    try:
        data = json.loads(data_path.read_text(encoding="utf-8"))
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest.get("gate") != "passed":
            raise VerifyError("GATE_NOT_PASSED", f"gate={manifest.get('gate')!r}")
        if manifest.get("schemaVersion") != "p2-v1.3" or data.get("schemaVersion") != "p2-v1.3":
            raise VerifyError("LEGACY_SCHEMA", "schemaVersion mismatch")

        actual = sha256_file(data_path)
        recorded = (manifest.get("output") or {}).get("dataSha256")
        if recorded != actual:
            raise VerifyError(
                "OUTPUT_HASH_MISMATCH", f"data sha256 {actual} != manifest {recorded}"
            )

        inputs = manifest.get("inputs") or {}
        provenance = data.get("provenance") or {}
        evidence = ((data.get("mapC") or {}).get("evidence") or {}).get("inputs") or {}
        if not (inputs.get("eventsSha256") == provenance.get("eventsSha256")
                == evidence.get("eventsSha256")):
            raise VerifyError("INPUT_IDENTITY_MISMATCH", "eventsSha256 mismatch")
        if not (inputs.get("audioSha256") == evidence.get("audioSha256")
                == (data.get("audio") or {}).get("sha256")):
            raise VerifyError("INPUT_IDENTITY_MISMATCH", "audioSha256 mismatch")
        count = len(data.get("events") or [])
        if not (inputs.get("eventCount") == provenance.get("eventCount")
                == evidence.get("eventCount") == count):
            raise VerifyError("INPUT_IDENTITY_MISMATCH", "eventCount mismatch")

        manifest_thresholds = manifest.get("thresholds") or {}
        data_thresholds = ((data.get("mapC") or {}).get("evidence") or {}).get("thresholds") or {}
        if manifest_thresholds != data_thresholds:
            raise VerifyError("EVIDENCE_INVALID", "manifest thresholds != evidence thresholds")
        mapc_meta = manifest.get("mapC") or {}
        if mapc_meta.get("comparability") != "verified":
            raise VerifyError("UNVERIFIED_CALIBRATION", "manifest mapC is not verified")
        mapc_sha = mapc_meta.get("mapcSha256")
        if not (isinstance(mapc_sha, str) and len(mapc_sha) == 64
                and all(char in "0123456789abcdefABCDEF" for char in mapc_sha)):
            raise VerifyError("EVIDENCE_INVALID", "manifest mapcSha256 invalid")
        correspondence = manifest.get("correspondence")
        if correspondence is not None:
            pair_path = Path(correspondence.get("path", ""))
            expected_pair_sha = correspondence.get("sha256")
            if not pair_path.is_file() or expected_pair_sha != sha256_file(pair_path):
                raise VerifyError("CORRESPONDENCE_HASH_MISMATCH", "correspondence asset is missing or changed")
    except FileNotFoundError as exc:
        print(json.dumps({"ok": False, "code": "INPUT_MISSING", "detail": str(exc)}))
        return 2
    except (json.JSONDecodeError, TypeError, ValueError, KeyError, AttributeError) as exc:
        print(json.dumps({"ok": False, "code": "INPUT_INVALID",
                          "detail": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False))
        return 2
    except VerifyError as exc:
        print(json.dumps({"ok": False, "code": exc.code, "detail": exc.detail}, ensure_ascii=False))
        return 2

    print(json.dumps({"ok": True, "dataSha256": actual, "eventCount": count}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
