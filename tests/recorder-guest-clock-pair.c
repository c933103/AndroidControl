#define _GNU_SOURCE
#include <inttypes.h>
#include <stdio.h>
#include <string.h>
#include <time.h>

static int ns(clockid_t clock, int64_t *out) {
    struct timespec ts;
    if (clock_gettime(clock, &ts) || ts.tv_sec < 0 || ts.tv_nsec < 0 ||
        ts.tv_nsec >= 1000000000L || ts.tv_sec > (INT64_MAX - ts.tv_nsec) / INT64_C(1000000000))
        return -1;
    *out = (int64_t)ts.tv_sec * INT64_C(1000000000) + ts.tv_nsec;
    return 0;
}
int main(int argc, char **argv) {
    int64_t low, boot, high;
    if (argc != 2 || strlen(argv[1]) != 32 ||
        strspn(argv[1], "0123456789abcdef") != 32) return 2;
    if (ns(CLOCK_MONOTONIC, &low) || ns(CLOCK_BOOTTIME, &boot) ||
        ns(CLOCK_MONOTONIC, &high) || low > high) return 3;
    return printf("clock-pair-v1 %s %" PRId64 " %" PRId64 " %" PRId64 "\n",
                  argv[1], low, boot, high) < 0 || fflush(stdout) != 0;
}
