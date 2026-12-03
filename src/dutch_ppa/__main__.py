"""python -m dutch_ppa build | check [--offline]"""

import argparse
import sys

from . import export


def _report(s: dict) -> None:
    print(
        f"Delivery year {s['detail_year']} (K = EUR {s['k_ref']:.0f}/MWh, P50 {s['p50_2025']:.2f} MW)"
    )
    print(f"  break-even block premium      EUR {s['premium_2025']:.2f}/MWh")
    print(f"    shape {s['shape_2025']:.2f} + volume {s['volume_2025']:.2f}")
    print(
        f"  all-in (b={s['b_ref']:.0f}, g={s['g_ref']:.0f})            EUR {s['all_in_2025']:.2f}/MWh"
    )
    lo, hi = s["shape_discount_range_5y"]
    print(f"  shape discount, last 5 years  {lo:.1%} to {hi:.1%}")
    print(f"  negative-price clause uplift  EUR {s['uplift_2025']:.2f}/MWh")
    print(f"  hourly match {s['hourly_match_2025']:.1%}, annual {s['annual_match_2025']:.1%}")
    print(f"  without gap-filled days       EUR {s['sensitivity_premium_2025']:.2f}/MWh")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="dutch_ppa")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("build", help="fetch (cached), evaluate and write every output")
    chk = sub.add_parser("check", help="fail if committed outputs differ from a fresh run")
    chk.add_argument(
        "--offline",
        action="store_true",
        help="no network: check site data against the committed processed files",
    )
    args = ap.parse_args(argv)

    if args.cmd == "build":
        _report(export.build())
        return 0

    diffs = export.check(offline=args.offline)
    for d in diffs:
        print(f"stale: {d}")
    print(f"{len(diffs)} stale output(s)" if diffs else "outputs are current")
    return 1 if diffs else 0


if __name__ == "__main__":
    sys.exit(main())
