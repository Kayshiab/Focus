#pragma once
namespace focus {
enum class DeviceState { Idle, Listening, Processing, Speaking, Sleeping };
enum class TaskState { None, Received, Working, Waiting, CancelRequested,
                       Canceled, Completed, Failed, Unknown };
enum class TapAction { StartListening, StopLocalCapture, StopPlayback,
                       StopForegroundAndRequestCancel };
inline bool active(TaskState s) {
  return s == TaskState::Received || s == TaskState::Working ||
         s == TaskState::Waiting || s == TaskState::CancelRequested;
}
inline TapAction choose_tap(DeviceState state, TaskState foreground,
                            bool playing_foreground = false) {
  if (state == DeviceState::Idle || state == DeviceState::Sleeping)
    return TapAction::StartListening;
  if (state == DeviceState::Listening)
    return TapAction::StopLocalCapture;
  // TODO (live device test): Tapping during foreground speech currently requests
  // task cancellation, rather than stopping playback only. Verify the intended
  // wearer behavior in a real run before changing this policy.
  if ((state == DeviceState::Processing ||
       (state == DeviceState::Speaking && playing_foreground)) && active(foreground))
    return TapAction::StopForegroundAndRequestCancel;
  if (state == DeviceState::Processing) return TapAction::StartListening;
  return TapAction::StopPlayback;
}
}
