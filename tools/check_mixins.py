"""Assert the built jar's mixin targets were remapped to intermediary names.

Loom runs `remapJar` at build time; if a mixin annotation still names the
Mojang/named method (`findGenerationPoint`, `generatePieces`, `getBand`) the
jar loads but the injection silently never applies (`defaultRequire: 1`
turns it into a crash, but only in-game on the first structure attempt).

This check reads `build/libs/issparkterrain-*.jar`, requires every mixin from
`issparkterrain.mixins.json` to be present, and requires each mixin class to
carry the intermediary ids it targets.

Usage:
    python3 tools/check_mixins.py               # newest build/libs jar
    python3 tools/check_mixins.py --jar path.jar
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys
import zipfile

PROJECT = pathlib.Path(__file__).resolve().parent.parent
LIB_DIR = PROJECT / "build" / "libs"
MIXINS_JSON = PROJECT / "src/main/resources/issparkterrain.mixins.json"
CLIENT_MIXINS_JSON = PROJECT / "src/client/resources/issparkterrain.client.mixins.json"

# mixin class -> intermediary method ids that must appear in its bytecode
EXPECTED: dict[str, set[str]] = {
    "MineshaftPlacementMixin": {"method_38678", "method_38716"},
    "MineshaftYConstantMixin": {"method_38676"},
    "StructureYAnchorMixin": {"method_38676"},
    "StrongholdPlacementMixin": {"method_38716", "method_41691"},
    "SurfaceSystemBandMixin": {"method_39103"},
    "NoiseBasedChunkGeneratorMixin": {"method_9564"},
    "CloudHeightMixin": {"method_62168"},
    "CameraPoseMixin": {"method_19321", "method_19327", "method_19325"},
    "GameRendererCaptureMixin": {"method_3192"},
    "LevelStorageAccessMixin": {"method_27010"},
}

MID_RE = re.compile(rb"method_\d+")


def newest_jar() -> pathlib.Path | None:
    jars = sorted(LIB_DIR.glob("issparkterrain-*.jar"),
                  key=lambda p: p.stat().st_mtime, reverse=True)
    jars = [j for j in jars if not j.name.endswith("-sources.jar")]
    return jars[0] if jars else None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--jar", default=None, help="jar to inspect (default: newest build/libs)")
    ap.add_argument("--mixin-json", default=str(MIXINS_JSON))
    ap.add_argument("--client-mixin-json", default=str(CLIENT_MIXINS_JSON))
    args = ap.parse_args()

    jar = pathlib.Path(args.jar) if args.jar else newest_jar()
    if jar is None or not jar.exists():
        print("check_mixins: SKIP (no build/libs/issparkterrain-*.jar; run the build first)")
        return 0

    configs = [
        pathlib.Path(args.mixin_json),
        pathlib.Path(args.client_mixin_json),
    ]
    declared: list[str] = []
    problems: list[str] = []
    with zipfile.ZipFile(jar) as zf:
        present = set(zf.namelist())
        for cfg in configs:
            config = json.loads(cfg.read_text(encoding="utf-8"))
            package = config["package"].replace(".", "/")
            names = list(config.get("mixins", [])) + list(config.get("client", []))
            declared.extend(names)
            for name in names:
                entry = f"{package}/{name}.class"
                if entry not in present:
                    problems.append(f"{name}: class missing from {jar.name}")
                    continue
                blob = zf.read(entry)
                ids = {m.decode() for m in MID_RE.findall(blob)}
                need = EXPECTED.get(name, set())
                missing = need - ids
                if missing:
                    problems.append(f"{name}: not remapped, missing {sorted(missing)}")
                else:
                    print(f"  ok    {name}  ({len(ids)} intermediary id(s))")
        for name in EXPECTED:
            if name not in declared:
                problems.append(f"{name}: expected by checker but absent from mixin configs")

    print()
    if problems:
        print(f"check_mixins: FAILED ({len(problems)} problem(s)) in {jar.name}")
        for p in problems:
            print(f"  - {p}")
        return 1
    print(f"check_mixins: PASSED ({len(declared)} mixin(s) remapped) in {jar.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
