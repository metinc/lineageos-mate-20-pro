#!/usr/bin/env python3
"""Compile the patched composer's teardown method and inject property failures."""
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT / 'work/android/external/drm_hwcomposer'
FILE = 'drm/DrmAtomicStateManager.cpp'


def main():
    with tempfile.TemporaryDirectory() as temporary:
        directory = Path(temporary)
        source = directory / FILE
        source.parent.mkdir()
        source.write_bytes(subprocess.check_output(['git', '-C', str(PROJECT),
                                                   'show', 'HEAD:' + FILE]))
        subprocess.run(['patch', '--batch', '-p1', '-d', str(directory), '-i',
                        str(ROOT / 'patches/ack-graphics/017-composer-atomic-teardown.patch')],
                       check=True, capture_output=True)
        text = source.read_text()
        start = text.index('bool DrmAtomicStateManager::SetActiveIfNeeded(')
        end = text.index('\nbool DrmAtomicStateManager::SetDisplayModeIfNeeded', start)
        model = r'''
#include <cassert>
#include <memory>
#include <optional>
#include <vector>
using std::make_shared;
struct HwcDisplay { enum class PowerMode { kOff, kOn, kDoze }; };
struct PropertySet {
  std::vector<std::pair<int, int>> writes;
  int fail = -1;
  bool Set(int id, int value) {
    writes.emplace_back(id, value);
    return int(writes.size()) != fail;
  }
};
struct Property {
  int id;
  bool AtomicSet(PropertySet &p, int value) { return p.Set(id, value); }
};
struct Object {
  int id;
  Property active{1}, crtc{2}, mode{3};
  Object *Get() { return this; }
  int GetId() { return id; }
  Property &GetActiveProperty() { return active; }
  Property &GetCrtcIdProperty() { return crtc; }
  Property &GetModeProperty() { return mode; }
  int AtomicDisablePlane(PropertySet &p) {
    return p.Set(id, 0) && p.Set(id + 1, 0) ? 0 : -1;
  }
};
struct FrameState {
  bool crtc_active_state = true;
  std::vector<std::shared_ptr<Object>> used_planes;
};
struct Plan { std::vector<int> plan; };
struct AtomicCommitArgs {
  std::optional<HwcDisplay::PowerMode> power_mode;
  bool teardown = false;
  std::shared_ptr<Plan> composition;
};
struct AtomicRequest {
  std::shared_ptr<PropertySet> property_set = make_shared<PropertySet>();
  FrameState new_frame_state;
};
struct Pipe { std::shared_ptr<Object> crtc, connector; };
struct DrmAtomicStateManager {
  Pipe *pipe_;
  bool SetActiveIfNeeded(const AtomicCommitArgs &, AtomicRequest &);
};
'''
        model += text[start:end]
        model += r'''
int main() {
  Pipe pipe{make_shared<Object>(Object{35}), make_shared<Object>(Object{37})};
  DrmAtomicStateManager manager{&pipe};
  FrameState committed;
  committed.used_planes = {make_shared<Object>(Object{10}),
                           make_shared<Object>(Object{20})};
  AtomicCommitArgs args{HwcDisplay::PowerMode::kOff, true, {}};
  AtomicRequest request;
  request.new_frame_state = committed;
  assert(manager.SetActiveIfNeeded(args, request));
  assert(!request.new_frame_state.crtc_active_state);
  assert(request.new_frame_state.used_planes.empty());
  const std::vector<std::pair<int, int>> expected = {
      {1, 0}, {2, 35}, {2, 0}, {3, 0}, {10, 0}, {11, 0}, {20, 0}, {21, 0}};
  assert(request.property_set->writes == expected);
  assert(committed.crtc_active_state && committed.used_planes.size() == 2);
  // Every failed property addition rejects the whole request. The caller
  // must not publish a partial commit or lose the committed plane ownership.
  for (int fail = 1; fail <= int(expected.size()); ++fail) {
    request = {};
    request.new_frame_state = committed;
    request.property_set->fail = fail;
    assert(!manager.SetActiveIfNeeded(args, request));
    assert(request.new_frame_state.used_planes.size() == 2);
    assert(committed.used_planes.size() == 2);
  }
  args.composition = make_shared<Plan>();
  args.composition->plan.push_back(1);
  request = {};
  request.new_frame_state = committed;
  assert(!manager.SetActiveIfNeeded(args, request));
  assert(request.property_set->writes.empty());
  args.composition = {};
  // Ordinary DPMS off retains plane assignments; teardown is the operation
  // that removes the mode and therefore must detach them.
  args.teardown = false;
  request = {};
  request.new_frame_state = committed;
  assert(manager.SetActiveIfNeeded(args, request));
  assert(request.property_set->writes.size() == 2);
  assert(request.new_frame_state.used_planes.size() == 2);
  for (auto power : {HwcDisplay::PowerMode::kOn, HwcDisplay::PowerMode::kDoze}) {
    args.power_mode = power;
    request = {};
    request.new_frame_state = committed;
    assert(manager.SetActiveIfNeeded(args, request));
    assert(request.new_frame_state.crtc_active_state);
    assert(request.new_frame_state.used_planes.size() == 2);
    assert(request.property_set->writes.size() == 2);
  }
  args.power_mode.reset();
  request = {};
  assert(manager.SetActiveIfNeeded(args, request));
  assert(request.property_set->writes.empty());
}
'''
        test = directory / 'test.cpp'
        test.write_text(model)
        binary = directory / 'test'
        subprocess.run(['c++', '-std=c++17', '-Wall', '-Wextra', '-Werror',
                        '-Wno-missing-field-initializers', str(test), '-o', str(binary)],
                       check=True)
        subprocess.run([str(binary)], check=True)
    print('ACK_COMPOSER_ATOMIC_TEARDOWN_HOST_PASS')


if __name__ == '__main__':
    main()
