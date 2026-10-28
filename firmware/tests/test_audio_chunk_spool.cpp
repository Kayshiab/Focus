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
}
