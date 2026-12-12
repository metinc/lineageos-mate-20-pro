"""Read and validate the metadata shared by the LYA benchmark exports."""

import json
from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile


SIGNED_PRODUCTS = {
    'vanilla': 'lineage_lya_ack_mali',
    'gapps': 'lineage_lya_ack_mali_gapps',
}
OUTPUT_PATHS = {'monitoring_data_folder', 'write_benchmark_run_xml_path'}


@dataclass(frozen=True)
class Export:
    detail: ET.Element
    overall: ET.Element
    app: str
    run_id: str
    fingerprint: str


def read_export(path, release):
    with ZipFile(path) as archive:
        detail = ET.fromstring(archive.read('Arielle.xml'))
        summary = ET.fromstring(archive.read('Result.xml'))
        device = json.loads(archive.read('Systeminfo.json'))
    os = device['deviceOs']
    if os['osType'] != 'ANDROID' or os['osVersion'] != release:
        raise ValueError(f'{path}: expected Android {release}')
    app = detail.findtext("./application_info/info[name='application_version']/value")
    run_id = detail.findtext("./application_info/info[name='benchmark_run_id']/value")
    overall, = summary.findall("./results/result[passIndex='-1']")
    if not app or not run_id or overall.findtext('benchmarkRunId') != run_id:
        raise ValueError(f'{path}: missing app metadata or inconsistent run IDs')
    return Export(detail, overall, app, run_id, device.get('deviceIdentifier', {}).get('fingerprint', ''))


def workload_results(path, export, benchmark, version, names):
    test, = export.detail.findall('./test_info/benchmark_tests/benchmark_test')
    if (test.get('name'), test.get('version')) != (benchmark, version):
        raise ValueError(f'{path}: expected {benchmark} version {version}')
    workloads = export.detail.findall('./sets/set/workloads/workload')
    if [workload.findtext('name') for workload in workloads] != list(names):
        raise ValueError(f'{path}: expected one pass through {", ".join(names)}')
    for name, workload in zip(names, workloads):
        values = {s.findtext('name'): s.findtext('value') for s in workload.findall('settings/setting')}
        result, = workload.findall('results/result')
        if result.get('pass_index') != '0' or result.find('status').get('code') != '0':
            raise ValueError(f'{path}: {name} did not complete successfully')
        yield name, {key: value for key, value in values.items() if key not in OUTPUT_PATHS}, result


def require_comparable(baseline, candidate, signed_user=None):
    if baseline.app != candidate.app:
        raise ValueError('The benchmark app versions differ')
    if baseline.run_id == candidate.run_id:
        raise ValueError('The two exports came from the same benchmark run')
    if signed_user:
        product = SIGNED_PRODUCTS[signed_user]
        fingerprint = candidate.fingerprint
        prefix, _, suffix = fingerprint.partition(':')
        if f'/{product}/' not in prefix or not suffix.endswith(':user/release-keys'):
            raise ValueError(f'The candidate fingerprint must identify the signed LYA {signed_user} user build')
        if not baseline.fingerprint.endswith((':userdebug/test-keys', ':eng/test-keys')):
            raise ValueError('The baseline must identify an Android 17 development build')


def comparison_args(parser):
    parser.add_argument('baseline', type=Path, help='EMUI 9 export, or rooted Android 17 with --signed-user')
    parser.add_argument('candidate', type=Path, help='Android 17 result export')
    parser.add_argument('--signed-user', choices=SIGNED_PRODUCTS, help='Compare a signed user build to rooted ACK')
    return parser.parse_args()


def comparison_labels(signed_user):
    if signed_user:
        return 'Root ACK', {'vanilla': 'Vanilla', 'gapps': 'GApps'}[signed_user]
    return 'EMUI 9', 'Android 17'
