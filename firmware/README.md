# Portable Focus firmware policy experiments

These C++ headers are **not flashed to the XIAO**. They contain the agreed
tap-policy candidate and a fixed-capacity in-RAM audio retransmission buffer.
Firmware must implement microphone/tap detection, immediate local stop,
network chunk acknowledgments, spoken warnings, and actual reconnect handling.

RAM chunks are lost on power failure. The queue does not establish a
durable dictation-preservation guarantee.

Run from repository root:

```sh
g++ -std=c++11 -Wall -Wextra -Werror firmware/tests/test_input_policy.cpp -o /tmp/focus-input && /tmp/focus-input
g++ -std=c++11 -Wall -Wextra -Werror firmware/tests/test_audio_chunk_spool.cpp -o /tmp/focus-spool && /tmp/focus-spool
```
