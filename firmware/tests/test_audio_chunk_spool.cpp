#include <cassert>
#include "../include/audio_chunk_spool.h"
int main() {
  focus::AudioChunkSpool<2,4> q;
  const uint8_t a[] = {1,2}, b[] = {3};
  assert(q.enqueue(a,2) && q.enqueue(b,1));
  assert(!q.enqueue(b,1) && q.overflowed());
  assert(!q.acknowledge(2));
  assert(q.oldest_unacknowledged()->sequence == 1);
  assert(q.acknowledge(1));
  assert(q.oldest_unacknowledged()->sequence == 2);
  assert(q.acknowledge(2));
  assert(q.pending_count() == 0);
  // Missing audio must end the capture, even when buffer space becomes free.
  assert(!q.enqueue(a,2));
  q.reset();
  assert(!q.overflowed() && q.pending_count() == 0);
  assert(q.enqueue(a,2));
  assert(q.oldest_unacknowledged()->sequence == 3);
  assert(!q.acknowledge(1));  // Late receipt from the discarded capture.
  assert(q.acknowledge(3));
  assert(!q.enqueue(nullptr,1));
  assert(!q.enqueue(a,2));
  q.reset();
  assert(q.enqueue(a,2));
  q.reset();  // Reset also discards pending chunks.
  assert(q.oldest_unacknowledged() == nullptr);
}
