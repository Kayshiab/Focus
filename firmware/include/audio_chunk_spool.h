#pragma once
#include <stddef.h>
#include <stdint.h>
#include <string.h>
namespace focus {
template <size_t Slots, size_t ChunkBytes>
class AudioChunkSpool {
 public:
  struct Chunk { uint32_t sequence; size_t length; uint8_t data[ChunkBytes]; };
  AudioChunkSpool() : head_(0), count_(0), next_sequence_(1), overflow_(false) {
    static_assert(Slots > 0 && ChunkBytes > 0, "Buffer dimensions must be nonzero");
  }
  bool enqueue(const uint8_t* data, size_t len) {
    if (overflow_ || count_ == Slots || len > ChunkBytes || (len && !data)) {
      overflow_ = true; return false;
    }
    Chunk& slot = chunks_[(head_ + count_) % Slots];
    slot.sequence = next_sequence_++; slot.length = len;
    if (len) memcpy(slot.data, data, len);
    ++count_; return true;
  }
  const Chunk* oldest_unacknowledged() const {
    return count_ ? &chunks_[head_] : nullptr;
  }
  bool acknowledge(uint32_t sequence) {
    if (!count_ || chunks_[head_].sequence != sequence) return false;
    head_ = (head_ + 1) % Slots; --count_; return true;
  }
  // Discard this capture before starting a new one. Preserve sequence numbering
  // so delayed ACKs from the discarded capture cannot consume new chunks.
  void reset() { head_ = 0; count_ = 0; overflow_ = false; }
  bool overflowed() const { return overflow_; }
  size_t pending_count() const { return count_; }
 private:
  Chunk chunks_[Slots];
  size_t head_, count_;
  uint32_t next_sequence_;
  bool overflow_;
};
}
