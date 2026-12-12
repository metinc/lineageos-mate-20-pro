#!/usr/bin/env python3
"""Check scoped firewall ownership/idempotence/rollback without root or network changes."""
import json
import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
MOCK = r'''#!/usr/bin/env python3
import json,os,sys,shlex
from pathlib import Path
name=Path(sys.argv[0]).name
if name=='ip':
 if 'addr' in sys.argv:
  if not os.environ.get('NO_AP'): print('3: wlan0 inet 10.42.17.1/24 scope global wlan0')
 else: print('1.1.1.1 via 198.51.100.1 dev enp4s0 src 198.51.100.2')
 sys.exit(0)
if name=='iw': print('Interface wlan0\n\ttype AP\n\tssid LYA-ACK-Test-24');sys.exit(0)
if name=='nft':sys.exit(1)
f=Path(os.environ['MOCK_FIREWALL']);state=json.loads(f.read_text())
a=sys.argv[1:]
if a[:2]==['-w','5']:a=a[2:]
table='filter'
if a[:1]==['-t']:table=a[1];a=a[2:]
op,chain=a[:2];rule=a[2:];key=table+':'+chain
rules=state.setdefault(key,[])
if op=='-C':sys.exit(0 if rule in rules else 1)
if op=='-S':
 print('-P '+chain+' DROP')
 for r in rules:print('-A '+chain+' '+shlex.join(r))
 sys.exit(0)
if op=='-I':
 if os.environ.get('FAIL_NAT') and table=='nat':sys.exit(2)
 assert rule.pop(0)=='1';rules.insert(0,rule)
elif op=='-D':rules.remove(rule)
else:raise RuntimeError(op)
f.write_text(json.dumps(state))
'''
with tempfile.TemporaryDirectory(prefix='lya-hotspot-rules-') as directory:
    tmp = Path(directory)
    script = (ROOT / 'scripts/ack_host_hotspot_forward.sh').read_text()
    script = script.replace('[[ $EUID == 0 ]]', '[[ 0 == 0 ]]')
    script = script.replace('/run/lya-ack-hotspot-forward.lock', str(tmp / 'lock'))
    script = script.replace('/proc/sys/net/ipv4/ip_forward', str(tmp / 'ip_forward'))
    (tmp / 'ip_forward').write_text('1\n')
    for command in ('ip', 'iw', 'iptables', 'nft'):
        path = tmp / command
        path.write_text(MOCK)
        path.chmod(0o700)
        script = script.replace('/usr/bin/' + command + ' ', str(path) + ' ')
    helper = tmp / 'helper.sh'
    helper.write_text(script)
    state = tmp / 'firewall.json'
    unrelated = ['-s', '192.0.2.0/24', '-j', 'DROP']
    original = {'filter:FORWARD': [unrelated], 'nat:POSTROUTING': []}
    env = dict(os.environ, MOCK_FIREWALL=str(state))
    def call(action, **extra):
        return subprocess.run(['bash', str(helper), action], env=dict(env, **extra),
                              capture_output=True, text=True, timeout=10)
    def read():
        return json.loads(state.read_text())
    state.write_text(json.dumps(original))
    assert call('start').returncode == 0
    started = read()
    assert len(started['filter:FORWARD']) == 3 and len(started['nat:POSTROUTING']) == 1
    assert unrelated in started['filter:FORWARD']
    assert call('start').returncode == 0 and read() == started, 'start must be idempotent'
    assert call('stop', NO_AP='1').returncode == 0 and read() == original
    assert call('stop').returncode == 0 and read() == original, 'stop must be idempotent'
    failure=call('start', FAIL_NAT='1')
    assert failure.returncode != 0 and read() == original, ('rollback lost ownership',failure.returncode,failure.stdout,failure.stderr,read())
    assert call('start', NO_AP='1').returncode != 0 and read() == original, 'inactive AP guard'
print('HOTSPOT_RULES_HOST_CHECK_OK: ownership, idempotence, rollback and inactive-AP guard')
