#include <cassert>
#include "../include/focus_input_policy.h"
int main() {
  using namespace focus;
  assert(choose_tap(DeviceState::Sleeping, TaskState::Working) == TapAction::StartListening);
  assert(choose_tap(DeviceState::Listening, TaskState::Working) == TapAction::StopLocalCapture);
  assert(choose_tap(DeviceState::Speaking, TaskState::Working) == TapAction::StopPlayback);
  assert(choose_tap(DeviceState::Speaking, TaskState::Working, true) == TapAction::StopForegroundAndRequestCancel);
  assert(choose_tap(DeviceState::Processing, TaskState::Working) == TapAction::StopForegroundAndRequestCancel);
}
