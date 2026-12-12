#!/usr/bin/env python3
"""Compare complete PCMark Work 3.1 Performance exports from the LYA."""

import argparse
import sys
from xml.etree import ElementTree as ET
from zipfile import BadZipFile

from ack_benchmark_results import (comparison_args, comparison_labels, read_export,
                                   require_comparable, workload_results)


WORKLOADS = ('PcmaWebBrowsingV3.1', 'PcmaVideoEditingV3.1', 'PcmaWritingV3.1',
             'PcmaPhotoEditingV3.1', 'PcmaDataManipulationV3.1')
SCORES = {
    'Overall': 'PcmaWorkv3_1Score',
    'Web Browsing': 'PcmaWebV3_1Score',
    'Video Editing': 'PcmaVideoEditingV3_1Score',
    'Writing': 'PcmaWritingV3_1Score',
    'Photo Editing': 'PcmaPhotoEditingV3_1Score',
    'Data Manipulation': 'PcmaDataManipulationV3_1Score',
}


def read_score(path, release):
    export = read_export(path, release)
    settings = {}
    for name, values, _ in workload_results(path, export, 'PcmaWorkv3.1', '3.1', WORKLOADS):
        settings[name] = values
    scores = {}
    for label, key in SCORES.items():
        entry, = export.detail.findall(f"./results/result[@pass_index='-1'][name='{key}']")
        score = int(export.overall.findtext(f'result_{key}'))
        if score <= 0 or entry.find('status').get('code') != '0' or float(entry.findtext('value')) != score:
            raise ValueError(f'{path}: inconsistent {label} score')
        scores[label] = score
    return export, settings, scores


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    args = comparison_args(parser)
    try:
        baseline, baseline_settings, before = read_score(args.baseline, '17' if args.signed_user else '9')
        candidate, candidate_settings, after = read_score(args.candidate, '17')
        require_comparable(baseline, candidate, args.signed_user)
        if baseline_settings != candidate_settings:
            raise ValueError('The workload settings differ')
    except (OSError, BadZipFile, ET.ParseError, KeyError, TypeError, ValueError, AttributeError) as error:
        parser.exit(2, f'Invalid comparison: {error}\n')
    baseline_label, candidate_label = comparison_labels(args.signed_user)
    print(f'PCMark {candidate.app}, Work 3.1 Performance, standard mode')
    print(f'{"Metric":<18} {baseline_label:>9} {candidate_label:>11} {"Difference":>12}')
    for label in SCORES:
        previous, current = before[label], after[label]
        difference = 100 * (current - previous) / previous
        print(f'{label:<18} {previous:>9} {current:>11} {difference:>+11.2f}%')
    return 0 if after['Overall'] >= before['Overall'] else 1


if __name__ == '__main__':
    sys.exit(main())
