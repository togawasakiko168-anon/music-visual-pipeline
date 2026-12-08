#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Fail-closed validation of the independent score↔MIDI correspondence asset."""
import argparse
import hashlib
import json
import sys
from pathlib import Path


class Invalid(Exception):
    def __init__(self, code, detail):
        self.code, self.detail = code, detail


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--events", required=True, help="migrated P2 event JSON")
    p.add_argument("--correspondence", required=True)
    a = p.parse_args(argv)
    try:
        events_doc = json.loads(Path(a.events).read_text(encoding="utf-8"))
        asset = json.loads(Path(a.correspondence).read_text(encoding="utf-8"))
        if asset.get("schema") != "score-midi-correspondence-v1":
            raise Invalid("CORRESPONDENCE_INVALID", "unsupported schema")
        digest = hashlib.sha256(Path(a.events).read_bytes()).hexdigest()
        if asset.get("eventsSha256") != digest:
            raise Invalid("CORRESPONDENCE_HASH_MISMATCH", "event table hash does not match sidecar")
        if asset.get("status") != "complete" or asset.get("unmatchedScore"):
            raise Invalid("CORRESPONDENCE_INCOMPLETE", "asset has unmatched score heads")
        rows = events_doc.get("events")
        matches = asset.get("matches")
        if not isinstance(rows, list) or not isinstance(matches, list):
            raise Invalid("CORRESPONDENCE_INVALID", "events/matches missing")
        if len({m.get("scoreId") for m in matches}) != len(matches):
            raise Invalid("CORRESPONDENCE_INVALID", "duplicate scoreId in correspondence")
        by_score = {m["scoreId"]: m for m in matches}
        if set(by_score) != {e.get("scoreId") for e in rows}:
            raise Invalid("CORRESPONDENCE_INCOMPLETE", "scoreId coverage differs from event table")
        for e in rows:
            m = by_score[e["scoreId"]]
            if (e.get("midiEventId") != m.get("midiEventId")
                    or e.get("matchMethod") != m.get("method")
                    or e.get("pitch") != m.get("pitch")):
                raise Invalid("CORRESPONDENCE_MISMATCH", f"event mismatch at {e.get('scoreId')}")
            actual_time = e.get("performanceSec")
            if actual_time is None or abs(float(actual_time) - float(m.get("performanceSec"))) > 0.00011:
                raise Invalid("CORRESPONDENCE_MISMATCH", f"performance-time mismatch at {e.get('scoreId')}")
        groups = {}
        for e in rows:
            groups.setdefault(e["midiEventId"], []).append(e)
        for midi_id, group in groups.items():
            if len(group) > 1:
                if any(e.get("matchMethod") != "shared-unison" for e in group):
                    raise Invalid("CORRESPONDENCE_INVALID", f"unapproved shared MIDI event {midi_id}")
                signature = {(e.get("pitch"), round(float(e["performanceSec"]), 4)) for e in group}
                if len(signature) != 1:
                    raise Invalid("CORRESPONDENCE_INVALID", f"shared event differs: {midi_id}")
        counts = asset.get("counts") or {}
        if counts.get("scoreMapped") != len(rows):
            raise Invalid("CORRESPONDENCE_INVALID", "scoreMapped count mismatch")
        residuals = asset.get("residuals") or {}
        quality = asset.get("qualityGate") or {}
        if (not isinstance(residuals.get("p95Sec"), (int, float))
                or residuals["p95Sec"] > quality.get("residualP95MaxSec", 0)
                or not isinstance(residuals.get("maxSec"), (int, float))
                or residuals["maxSec"] > quality.get("residualMaxSec", 0)):
            raise Invalid("CORRESPONDENCE_RESIDUAL_FAILED", "pairing residual exceeds declared gate")
        midi_groups = groups
        by_voice = {}
        for m in matches:
            if m.get("method") == "grace-pitch-order":
                continue
            by_voice.setdefault((m.get("staff"), str(m.get("voice"))), {}).setdefault(
                (m.get("measure"), m.get("beat")), []).append(float(m["performanceSec"]))
        for voice, beats in by_voice.items():
            beat_groups = sorted((beat, sum(times) / len(times)) for beat, times in beats.items())
            if any(beat_groups[i][1] > beat_groups[i + 1][1] + 1e-4 for i in range(len(beat_groups) - 1)):
                raise Invalid("CORRESPONDENCE_ORDER_FAILED", f"voice {voice} reverses across beats")
    except FileNotFoundError as exc:
        print(json.dumps({"ok": False, "code": "CORRESPONDENCE_MISSING", "detail": str(exc)}))
        return 2
    except Invalid as exc:
        print(json.dumps({"ok": False, "code": exc.code, "detail": exc.detail}, ensure_ascii=False))
        return 2
    except (ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
        print(json.dumps({"ok": False, "code": "CORRESPONDENCE_INVALID", "detail": str(exc)}, ensure_ascii=False))
        return 2
    print(json.dumps({"ok": True, "scoreHeads": len(rows), "uniqueMidiEvents": len(midi_groups)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
