#!/usr/bin/env python3
"""Standalone JSON CLI. Run from any directory; all defaults are module-relative."""
import argparse
from dataclasses import replace
import json
import math
from pathlib import Path
import sys

from prefix_classifier import (
    InputError,
    Limits,
    OverlapLimits,
    load_dag,
    load_library,
    remove_swaps,
)
from prefix_classifier.pipeline import DEFAULT_LIBRARY, PAIR_LIBRARY, analyze_dag, compare_dags
from prefix_classifier.qcanopy import parse_qcanopy_ir
from prefix_classifier.reuse import ReuseCost, ReuseLimits, plan_reuse, EXACT_LIBRARY


def positive_seconds(value):
    number = float(value)
    if not math.isfinite(number) or number <= 0:
        raise argparse.ArgumentTypeError("expected positive finite seconds")
    return number


def positive_int(value):
    number = int(value)
    if number <= 0:
        raise argparse.ArgumentTypeError("expected positive integer")
    return number


def nonnegative_tolerance(value):
    number = float(value)
    if not math.isfinite(number) or number < 0:
        raise argparse.ArgumentTypeError("expected a nonnegative finite parameter tolerance")
    return number


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="SWAP removal, boundary classification, and pair proof."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("remove-swaps", "classify", "pair", "plan-reuse"):
        cmd = commands.add_parser(name)
        if name == "pair":
            cmd.add_argument("--left", type=Path, required=True)
            cmd.add_argument("--right", type=Path, required=True)
        else:
            cmd.add_argument("--dag", type=Path, required=True)
        cmd.add_argument("--input-format", choices=("dag", "qcanopy-ir"), default="dag")
        cmd.add_argument("--output", "-o", type=Path, help="JSON output (default: stdout)")
        if name in ("classify", "pair"):
            cmd.add_argument(
                "--classes", type=Path, default=None if name == "pair" else DEFAULT_LIBRARY
            )
            cmd.add_argument(
                "--parameter-tolerance",
                type=nonnegative_tolerance,
                help="audited angular normalization; omitted = exact matching, 0 = exact canonical input copies",
            )
            cmd.add_argument(
                "--orient-patterns",
                action="store_true",
                help="match join-heavy patterns backwards to reduce free gate choices",
            )
            cmd.add_argument(
                "--boundary-layers",
                type=positive_int,
                default=0,
                help="only seed matches in this many DAG layers from either end (default: all)",
            )
            cmd.add_argument("--enable-overlap", action="store_true", help="OFF by default")
            cmd.add_argument(
                "--time-limit-seconds",
                type=positive_seconds,
                default=5.0,
                help="base classification pass limit",
            )
            cmd.add_argument("--overlap-time-limit-seconds", type=positive_seconds)
        if name == "pair":
            cmd.add_argument(
                "--base-seconds",
                type=positive_seconds,
                help="pair search seconds: guided/regional 0.25, legacy 6",
            )
            cmd.add_argument(
                "--overlap-seconds",
                type=positive_seconds,
                help="additional ON seconds: guided/regional 0, legacy 8",
            )
            cmd.add_argument("--max-residual-gates", type=positive_int, default=128)
            cmd.add_argument(
                "--boundary-guided",
                action="store_true",
                help="target-guided fixed-member links; ON also permits partial boundary consumption",
            )
            cmd.add_argument(
                "--native-output",
                action="store_true",
                help="also export numerical residual DAGs in the C++ simulator gate basis",
            )
            cmd.add_argument(
                "--region-rewrite",
                action="store_true",
                help="rewrite DAG regions with the native backend",
            )
            cmd.add_argument("--region-threads", type=positive_int, default=1)
            cmd.add_argument("--region-binary", type=Path)
        if name == "plan-reuse":
            cmd.add_argument(
                "--reuse-strategy",
                choices=("balanced", "local"),
                default="balanced",
                help="balanced caches shared prefixes inside local blocks; local is the no-seed ablation",
            )
            cmd.add_argument(
                "--classes", type=Path, help="optional exact-unitary catalog, loaded lazily"
            )
            cmd.add_argument("--enable-overlap", action="store_true")
            cmd.add_argument(
                "--semantic-policy", choices=("auto", "always", "never"), default="auto"
            )
            cmd.add_argument("--execution-policy", choices=("auto", "always"), default="auto")
            cmd.add_argument("--minimum-gain-seconds", type=positive_seconds, default=0.05)
            cmd.add_argument("--semantic-time-seconds", type=positive_seconds, default=0.05)
    args = parser.parse_args(argv)
    try:
        inputs = [args.left, args.right] if args.command == "pair" else [args.dag]
        protected = inputs + [DEFAULT_LIBRARY, PAIR_LIBRARY, EXACT_LIBRARY]
        if getattr(args, "classes", None):
            protected.append(args.classes)
        if args.output and args.output.resolve() in {p.resolve() for p in protected}:
            raise InputError("output must not overwrite an input or class library")
        dags = [
            (
                load_dag(p)
                if args.input_format == "dag"
                else parse_qcanopy_ir(
                    json.loads(p.read_text(encoding="utf-8")), allow_opaque_matrices=True
                )
            )
            for p in inputs
        ]
        exit_code = 0
        if args.command == "remove-swaps":
            result = remove_swaps(dags[0]).to_dict()
        elif args.command == "plan-reuse":
            result = plan_reuse(
                dags[0],
                load_library(args.classes) if args.classes else None,
                enable_overlap=args.enable_overlap,
                semantic_policy=args.semantic_policy,
                execution_policy=args.execution_policy,
                reuse_strategy=args.reuse_strategy,
                limits=ReuseLimits(semantic_seconds=args.semantic_time_seconds),
                cost=ReuseCost(minimum_gain_seconds=args.minimum_gain_seconds),
            )
            exit_code = (
                0
                if result["statistics"].get("discovery", {}).get("complete_for_bounds", True)
                else 2
            )
        else:
            if args.overlap_time_limit_seconds is not None and not args.enable_overlap:
                raise InputError("--overlap-time-limit-seconds requires --enable-overlap")
            if args.command == "pair" and args.region_rewrite and args.boundary_guided:
                raise InputError("select --boundary-guided or --region-rewrite")
            if (
                args.command == "pair"
                and not args.region_rewrite
                and (args.region_threads != 1 or args.region_binary is not None)
            ):
                raise InputError("region options require --region-rewrite")
            library = (
                load_library(
                    args.classes
                    or (
                        PAIR_LIBRARY
                        if args.boundary_guided or args.region_rewrite
                        else DEFAULT_LIBRARY
                    )
                )
                if args.command == "pair"
                else load_library(args.classes)
            )
            limits = replace(
                Limits(),
                time_limit_seconds=args.time_limit_seconds,
                boundary_layers=args.boundary_layers,
                orient_patterns=args.orient_patterns,
            )
            overlap_limits = (
                replace(OverlapLimits(), time_limit_seconds=args.overlap_time_limit_seconds)
                if args.overlap_time_limit_seconds is not None
                else None
            )
            if args.command == "classify":
                result = analyze_dag(
                    dags[0],
                    library,
                    limits,
                    enable_overlap=args.enable_overlap,
                    overlap_limits=overlap_limits,
                    parameter_tolerance=args.parameter_tolerance,
                )
                c = result["classification"]
                exit_code = (
                    0
                    if (
                        c["complete_for_bounds"]
                        and c.get("overlap", {}).get("complete_for_bounds", True)
                    )
                    else 2
                )
            else:
                result = compare_dags(
                    dags[0],
                    dags[1],
                    library,
                    limits,
                    overlap_limits,
                    enable_overlap=args.enable_overlap,
                    base_seconds=args.base_seconds,
                    overlap_seconds=args.overlap_seconds,
                    max_residual_gates=args.max_residual_gates,
                    parameter_tolerance=args.parameter_tolerance,
                    boundary_guided=args.boundary_guided,
                    region_rewrite=args.region_rewrite,
                    region_threads=args.region_threads,
                    region_binary=args.region_binary,
                )
                exit_code = (
                    0
                    if result["proof"]["verdict"]
                    in ("equivalent_up_to_global_phase", "equivalent_with_parameter_error")
                    else 2
                )
                if args.native_output:
                    from prefix_classifier.native import native_pair_output
                    from prefix_classifier import CircuitDAG

                    proof = result["proof"]
                    result["native_residuals"] = native_pair_output(
                        CircuitDAG.from_dict(proof["residual_left"]),
                        CircuitDAG.from_dict(proof["residual_right"]),
                        library,
                    )
        encoded = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(encoded, encoding="utf-8")
        else:
            print(encoded, end="")
        return exit_code
    except (InputError, OSError, ValueError) as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
