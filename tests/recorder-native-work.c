/* Fixed sequential arithmetic with ordinary host and guest timing. */
#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
static uint32_t work(uint32_t n) {
    uint32_t x=123;
    for(uint32_t i=0;i<n;++i) x=(x*31u+17u)%1000003u;
    return x;
}
static double elapsed(struct timespec start,struct timespec end) {
    return (double)(end.tv_sec-start.tv_sec)+(double)(end.tv_nsec-start.tv_nsec)/1e9;
}
static int read_first(const char *label,const char *kind,const char *path) {
    char buf[8192];
    FILE *f=fopen(path,"r"); if(!f) return 1;
    int valid=fgets(buf,sizeof buf,f)!=NULL && strchr(buf,'\n')!=NULL;
    fclose(f); if(!valid) return 1;
    return printf("%s %s %s",label,kind,buf)<0;
}
static int snap(const char *label) {
    return read_first(label,"uptime","/proc/uptime") ||
           read_first(label,"sched","/proc/self/schedstat") ||
           read_first(label,"stat","/proc/self/stat") ||
           read_first(label,"aggregate","/proc/stat");
}
int main(int argc,char **argv) {
    if(argc!=3 || (strcmp(argv[1],"host") && strcmp(argv[1],"guest"))) return 2;
    char *end=NULL; errno=0;
    unsigned long n=strtoul(argv[2],&end,10);
    if(errno || !end || *end || (n!=150000000 && n!=300000000 && n!=50000)) return 2;
    int guest=!strcmp(argv[1],"guest");
    struct timespec w0,w1,c0,c1;
    if(guest && (printf("hz %ld\n",sysconf(_SC_CLK_TCK))<0 || snap("begin"))) return 3;
    if(clock_gettime(CLOCK_MONOTONIC,&w0) || clock_gettime(CLOCK_PROCESS_CPUTIME_ID,&c0)) return 4;
    uint32_t x=work((uint32_t)n);
    if(clock_gettime(CLOCK_PROCESS_CPUTIME_ID,&c1) || clock_gettime(CLOCK_MONOTONIC,&w1)) return 4;
    if(guest && snap("end")) return 3;
    printf("work %lu %" PRIu32 "\n",n,x);
    if(!guest) printf("host-time %.9f %.9f\n",elapsed(w0,w1),elapsed(c0,c1));
    return 0;
}
