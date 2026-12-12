"""Bounded, explicit UI-test simplifications for volatile ACK Android userdata.

The caller must additionally verify root, boot UUID, SDK and kernel build ID.
Keep Google services available: stopping GMS can break Google's setup wizard.
This profile is a diagnostic experiment, not evidence that UI latency is fixed.
"""

RAMDATA_GUARD = '''[ "$(awk '$2 == "/data" {print $1 " " $3}' /proc/mounts)" = "/dev/block/ram0 ext4" ]
[ "$(cat /sys/class/block/ram0/dev)" = 1:0 ]
'''


def actions(legacy_app_attach=False):
    """Return independent actions so partial failure remains visible in evidence."""
    prefix = []
    if legacy_app_attach:
        prefix.append(('legacy_app_attach', '''if dumpsys activity settings | grep -F 'ENABLE_WAIT_FOR_FINISH_ATTACH_APPLICATION=false'; then
 exit 0
fi
# An early write can precede ActivityManager's DeviceConfig listener. Re-create
# the property to deliver a change even if the stored value is already false.
cmd device_config delete activity_manager enable_wait_for_finish_attach_application
cmd device_config put activity_manager enable_wait_for_finish_attach_application false
[ "$(cmd device_config get activity_manager enable_wait_for_finish_attach_application)" = false ]
for attempt in 1 2 3 4 5 6 7 8 9 10; do
 if dumpsys activity settings | grep -F 'ENABLE_WAIT_FOR_FINISH_ATTACH_APPLICATION=false'; then
  exit 0
 fi
 sleep 2
done
exit 1
'''))
    return prefix + [
        ('screen_timeout', '''settings --user 0 put system screen_off_timeout 1800000
[ "$(settings --user 0 get system screen_off_timeout)" = 1800000 ]
'''),
        # Early adbd has no BOOTCLASSPATH: svc starts app_process and aborts.
        # PowerManager observes this same setting; use the native cmd client.
        ('stay_awake_on_power', '''settings put global stay_on_while_plugged_in 7
[ "$(settings get global stay_on_while_plugged_in)" = 7 ]
'''),
        # Keep the package enabled. SystemServer checks that the Bluetooth
        # adapter service exists even when the hardware is not yet ported;
        # disabling it makes a later framework restart crash-loop.
        ('stop_play_store', 'am force-stop --user 0 com.android.vending\n'),
        ('disable_animations', '''for key in window_animation_scale transition_animation_scale animator_duration_scale; do
 settings put global "$key" 0
 case "$(settings get global "$key")" in 0|0.0) ;; *) exit 1;; esac
done
'''),
        ('wake_display', 'cmd input keyevent 224\n'),
    ]


def script(body):
    # Bound the remote command as well as the host ADB wait. A timed-out host
    # subprocess must not leave an unbounded settings/AM command behind.
    import shlex
    return RAMDATA_GUARD + 'timeout 45 /system/bin/sh -c ' + shlex.quote('set -eu\n' + body) + '\n'


def apply(shell, out, legacy_app_attach=False):
    """Wait for the real settings provider, then record each bounded action."""
    import datetime
    import hashlib
    import json
    from pathlib import Path
    import re
    import subprocess
    import time

    evidence = out / 'touch-ui-test-profile.json'
    state = {'readiness_attempts': [], 'actions': []}
    requested_actions = actions(legacy_app_attach)

    def persist():
        temporary = evidence.with_suffix('.tmp')
        temporary.write_text(json.dumps(state, indent=2) + '\n')
        temporary.replace(evidence)

    def run(body):
        try:
            p = shell(script(body), namespace=True, timeout=60)
            return {'returncode': p.returncode, 'stdout': p.stdout, 'stderr': p.stderr}
        except subprocess.TimeoutExpired as error:
            return {'host_timeout': True, 'stdout': str(error.stdout), 'stderr': str(error.stderr)}

    # ActivityManager appears before the SettingsProvider binder endpoint.
    # A successful read, including a legitimate null value, proves that the
    # provider is callable. Do not mistake a missing service for readiness.
    deadline = time.monotonic() + 300
    ready = False
    while True:
        result = run('settings --user 0 get system screen_off_timeout\n')
        state['readiness_attempts'].append(result)
        persist()
        ready = result.get('returncode') == 0 and re.fullmatch(
            r'(?:null|[0-9]+)', result['stdout'].strip()) is not None
        if ready or time.monotonic() >= deadline:
            break
        time.sleep(5)
    if ready:
        for name, body in requested_actions:
            result = {'action': name, **run(body)}
            state['actions'].append(result)
            persist()
            if result.get('returncode') != 0:
                break
    helper = Path(__file__).resolve()
    root = helper.parents[1]
    return {'requested': True, 'settings_provider_ready': ready,
            'all_actions_succeeded': len(state['actions']) == len(requested_actions) and
                all(r.get('returncode') == 0 for r in state['actions']),
            'legacy_app_attach_requested': legacy_app_attach,
            'actions': state['actions'],
            'applied_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
            'evidence': {'path': str(evidence.relative_to(root)), 'sha256': hashlib.sha256(evidence.read_bytes()).hexdigest()},
            'helper': {'path': str(helper.relative_to(root)), 'sha256': hashlib.sha256(helper.read_bytes()).hexdigest()},
            'google_play_services_left_available': True,
            'does_not_prove_responsive_ui': True}
