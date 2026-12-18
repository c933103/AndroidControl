#define _GNU_SOURCE
#include <ctype.h>
#include <inttypes.h>
#include <stdio.h>
#include <string.h>
#include <time.h>

int main(int argc, char **argv) {
    if (argc != 2 || strlen(argv[1]) != 32) return 2;
    for (size_t i = 0; i < 32; ++i)
        if (!strchr("0123456789abcdef", argv[1][i])) return 2;
    struct timespec ts;
    if (clock_gettime(CLOCK_BOOTTIME, &ts) != 0 ||
        ts.tv_sec < 0 || ts.tv_nsec < 0 || ts.tv_nsec >= 1000000000L)
        return 3;
    return printf("boottime-v1 %s %" PRIdMAX "%09ld\n",
                  argv[1], (intmax_t)ts.tv_sec, ts.tv_nsec) < 0 || fflush(stdout) != 0;
}
