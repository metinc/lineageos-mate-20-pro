#!/usr/bin/env python3
"""Compare the standard Sling Shot Extreme GLES 3.1 exports from the LYA."""

import argparse
import math
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from zipfile import BadZipFile

from ack_benchmark_results import (Export, comparison_args, comparison_labels, read_export,
                                   require_comparable, workload_results)


WORKLOADS = {"SlingShotGt1N": "2560", "SlingShotGt2N": "2560", "SlingShotPhysicsN": "1280"}


@dataclass
class Run:
    export: Export
    settings: dict
    scores: list[int]
    rates: list[float]


def read_score(path, release):
    export = read_export(path, release)
    settings = {}
    rates = []
    for name, values, result in workload_results(path, export, 'SlingShotN', '2.4', WORKLOADS):
        if (values["gles_version"], values["rendering_resolution_width"], values["offscreen_mode"]) != (
            "3.1", WORKLOADS[name], "false"
        ):
            raise ValueError(f"{path}: unexpected graphics API, render width or offscreen mode in {name}")
        settings[name] = values
        if name == "SlingShotPhysicsN":
            nodes = [result.find(f"./secondary_results/secondary_result[@result_type='SlingShotPhysicsSection{i}N']")
                     for i in range(3)]
        else:
            nodes = [result.find(f"./primary_result[@result_type='{name}']")]
        for node in nodes:
            if node is None or node.get("unit") != "fps":
                raise ValueError(f"{path}: missing frame rate in {name}")
            rate = float(node.text)
            if not math.isfinite(rate) or rate <= 0:
                raise ValueError(f"{path}: invalid frame rate in {name}")
            rates.append(rate)
    scores = []
    for short, key in (("3DMark", "Overall"), ("Graphics", "Graphics"), ("Physics", "Physics")):
        score = int(export.overall.findtext(f"SlingShotOpenGLES31{short}Score"))
        entry, = export.detail.findall(f"./results/result[@pass_index='-1'][name='SlingShot{key}ScoreN']")
        if score <= 0 or entry.find("status").get("code") != "0" or float(entry.findtext("value")) != score:
            raise ValueError(f"{path}: inconsistent {key} score")
        scores.append(score)
    return Run(export, settings, scores, rates)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    args = comparison_args(parser)
    try:
        old = read_score(args.baseline, '17' if args.signed_user else '9')
        new = read_score(args.candidate, '17')
        require_comparable(old.export, new.export, args.signed_user)
        if old.settings != new.settings:
            raise ValueError('The workload settings differ')
    except (OSError, BadZipFile, ET.ParseError, KeyError, TypeError, ValueError, AttributeError) as error:
        parser.exit(2, f"Invalid comparison: {error}\n")
    print(f"3DMark {new.export.app}, Sling Shot Extreme 2.4 GLES 3.1, standard mode")
    print("Render widths: GT1 2560, GT2 2560, Physics 1280")
    baseline, candidate = comparison_labels(args.signed_user)
    print(f"{'Metric':<18} {baseline:>9} {candidate:>11}")
    for label, a, b in zip(("Overall", "Graphics", "Physics"), old.scores, new.scores):
        print(f"{label:<18} {a:>9} {b:>11}")
    labels = ("GT1 fps", "GT2 fps", "Physics 1 fps", "Physics 2 fps", "Physics 3 fps")
    for label, a, b in zip(labels, old.rates, new.rates):
        print(f"{label:<18} {a:>9.2f} {b:>11.2f}")
    delta = new.scores[0] - old.scores[0]
    print(f"Overall difference: {delta:+d} points ({100 * delta / old.scores[0]:+.2f}%)")
    return 0 if delta > 0 or (args.signed_user and delta == 0) else 1


if __name__ == "__main__":
    sys.exit(main())
