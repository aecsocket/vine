// Native C reference for the per-pixel kernels in micro_ops.vi.
// NOT a host renderer: this exists only to measure the host-CPU lower bound
// for the same arithmetic/memory work and quantify IVM/Vine runtime overhead.
// Build: cc -O3 -o native_ceiling native_ceiling.c
// Run:   ./native_ceiling [passes]
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

static double now_ms(void) {
  struct timespec ts;
  clock_gettime(CLOCK_MONOTONIC, &ts);
  return ts.tv_sec * 1000.0 + ts.tv_nsec / 1e6;
}

int main(int argc, char **argv) {
  int passes = argc > 1 ? atoi(argv[1]) : 6;
  const uint32_t W = 320, PIXELS = 57600;
  static uint32_t color[57600], depth[57600];
  double t0 = now_ms();
  uint32_t s5 = 0;
  for (int p = 0; p < passes; p++) {
    for (uint32_t idx = 0; idx < PIXELS; idx++) {
      float fx = (float)(idx % W);
      float fy = (float)(idx / W);
      float z = fx * 0.0001f + fy * 0.0003f + 0.1f;
      float u = (fx * 0.01f + z * 0.5f) * 255.0f;
      float v = (fy * 0.01f + z * 0.25f) * 255.0f;
      uint32_t tu = ((uint32_t)u) & 255;
      uint32_t tv = ((uint32_t)v) & 255;
      uint32_t r = (tu * 3 + tv) & 255;
      uint32_t g = (tu + tv * 5) & 255;
      uint32_t b = (tu ^ tv) & 255;
      s5 += (r ^ (g << 8) ^ (b << 16) ^ (uint32_t)z);
    }
  }
  double t1 = now_ms();
  uint32_t written = 0;
  for (uint32_t i = 0; i < PIXELS; i++) { color[i] = 0x112233; depth[i] = 0xFFFFFFFFu; }
  for (int p = 0; p < passes; p++) {
    for (uint32_t idx = 0; idx < PIXELS; idx++) {
      float fx = (float)(idx % W);
      float fy = (float)(idx / W);
      float z = fx * 0.0001f + fy * 0.0003f + 0.1f + (float)p * 0.01f;
      uint32_t zq = (uint32_t)(z * 100000.0f);
      uint32_t old = depth[idx];
      if (zq < old) {
        float u = (fx * 0.01f + z * 0.5f) * 255.0f;
        float v = (fy * 0.01f + z * 0.25f) * 255.0f;
        uint32_t tu = ((uint32_t)u) & 255;
        uint32_t tv = ((uint32_t)v) & 255;
        uint32_t r = (tu * 3 + tv) & 255;
        uint32_t g = (tu + tv * 5) & 255;
        uint32_t b = (tu ^ tv) & 255;
        color[idx] = (r << 16) | (g << 8) | b;
        depth[idx] = zq;
        written++;
      }
    }
  }
  double t2 = now_ms();
  printf("{\"passes\":%d,\"pixel_math_ms\":%.6f,\"pixel_buffer_ms\":%.6f,"
         "\"s5\":%u,\"written\":%u,\"color0\":%u}\n",
         passes, t1 - t0, t2 - t1, s5, written, color[0]);
  return 0;
}
