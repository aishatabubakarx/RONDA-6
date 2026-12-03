"""Batch launcher. Run inside Blender:

    blender -b -P render_batch.py -- --start 1 --end 10 --width 1920 --height 1080 --samples 128

Shots whose .json sidecar already exists in --out are skipped, so a rerun resumes.
"""
import os, sys, time, argparse, traceback

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)                      # ph.py keeps its asset cache in ./assets_cache
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import manifest  # noqa: E402


def parse():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--start", type=int, default=1, help="first shot index (1-based, inclusive)")
    p.add_argument("--end", type=int, default=100, help="last shot index (inclusive)")
    p.add_argument("--total", type=int, default=100)
    p.add_argument("--seed", type=int, default=2026)
    p.add_argument("--width", type=int, default=1920)
    p.add_argument("--height", type=int, default=1080)
    p.add_argument("--samples", type=int, default=128)
    p.add_argument("--res", default="2k", help="Poly Haven texture/HDRI resolution: 1k, 2k, 4k")
    p.add_argument("--out", default="renders")
    p.add_argument("--force", action="store_true", help="re-render even if output exists")
    p.add_argument("--list", action="store_true", help="print the plan and exit")
    return p.parse_args(argv)


def out_name(s):
    return f"biz_{s['idx']:03d}_{s['scene']}_{s['light']}" + ("" if s["copy"] == "none" else f"_copyspace-{s['copy']}")


def main():
    args = parse()
    shots = [s for s in manifest.build(args.total, args.seed) if args.start <= s["idx"] <= args.end]
    if args.list:
        for s in shots:
            print(s["idx"], out_name(s))
        return
    import studio  # imports bpy; only inside Blender

    os.makedirs(args.out, exist_ok=True)
    done, skipped, failed = 0, 0, []
    t0 = time.time()
    for s in shots:
        if not args.force and os.path.exists(os.path.join(args.out, out_name(s) + ".json")):
            print(f"-- skip {s['idx']:03d} (already rendered)")
            skipped += 1
            continue
        for attempt in (1, 2):
            try:
                t1 = time.time()
                studio.make_shot(s, args)
                print(f"   shot {s['idx']:03d} took {time.time() - t1:.0f}s")
                done += 1
                break
            except Exception:
                traceback.print_exc()
                if attempt == 2:
                    failed.append(s["idx"])
    print(f"\nFinished in {(time.time() - t0) / 60:.1f} min: rendered={done} skipped={skipped} failed={failed}")
    if failed:
        sys.exit(1)


main()
