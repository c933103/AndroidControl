/* Ordinary, bounded synthetic guest timer observation; no privileged access. */
#define _GNU_SOURCE
#include <errno.h>
#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/resource.h>
#include <sys/timerfd.h>
#include <time.h>
#include <unistd.h>
static int64_t ns(clockid_t c) {
    struct timespec t;
    if (clock_gettime(c, &t)) { perror("clock_gettime"); exit(3); }
    return (int64_t)t.tv_sec*1000000000 + t.tv_nsec;
}
static struct timespec ts(int64_t t) {
    return (struct timespec){t/1000000000, t%1000000000};
}
static void row(const char *phase,const char *edge) {
    int64_t a=ns(CLOCK_MONOTONIC),raw=ns(CLOCK_MONOTONIC_RAW);
    int64_t boot=ns(CLOCK_BOOTTIME),cpu=ns(CLOCK_PROCESS_CPUTIME_ID);
    int64_t b=ns(CLOCK_MONOTONIC);
    struct rusage r;
    if (getrusage(RUSAGE_SELF,&r)) { perror("getrusage"); exit(3); }
    printf("clock %s %s %" PRId64 " %" PRId64 " %" PRId64 " %" PRId64 " %" PRId64 " %ld %ld\n",
           phase,edge,a,b,raw,boot,cpu,r.ru_nvcsw,r.ru_nivcsw);
    FILE *f=fopen("/proc/stat","r");char line[4096];
    if(!f){perror("/proc/stat");exit(4);}
    if(!fgets(line,sizeof line,f)||strncmp(line,"cpu ",4)||!strchr(line,'\n')) exit(4);
    printf("aggregate %s %s %s",phase,edge,line);
    fclose(f);
    f=fopen("/proc/self/schedstat","r");
    if(f){if(fgets(line,sizeof line,f)&&strchr(line,'\n'))printf("sched %s %s %s",phase,edge,line);fclose(f);}
}
static void timer(const char *phase, int64_t period, unsigned rounds, int periodic) {
    int fd=-1,rc;
    row(phase,"begin");
    int64_t start=ns(CLOCK_MONOTONIC);
    if (periodic) {
        fd=timerfd_create(CLOCK_MONOTONIC,TFD_CLOEXEC);
        if(fd<0){perror("timerfd_create");exit(5);}
        struct itimerspec spec={ts(period),ts(start+period)};
        if(timerfd_settime(fd,TFD_TIMER_ABSTIME,&spec,NULL)){perror("timerfd_settime");exit(5);}
    }
    unsigned long long covered=0;
    for (unsigned i=1;i<=rounds && covered<rounds;i++) {
        int64_t before=ns(CLOCK_MONOTONIC);
        uint64_t count=1;
        int64_t target=start+(int64_t)(covered+1)*period;
        if (periodic) {
            ssize_t got;
            do {got=read(fd,&count,sizeof count);} while(got<0 && errno==EINTR);
            if(got!=(ssize_t)sizeof count||!count||count>10000){perror("timerfd read");exit(6);}
        } else {
            struct timespec when=ts(target);
            do {rc=clock_nanosleep(CLOCK_MONOTONIC,TIMER_ABSTIME,&when,NULL);} while(rc==EINTR);
            if(rc){fprintf(stderr,"clock_nanosleep %d\n",rc);exit(6);}
        }
        int64_t after=ns(CLOCK_MONOTONIC);
        covered+=count;
        printf("wake %s %u %" PRIu64 " %llu %" PRId64 " %" PRId64 " %" PRId64 "\n",
               phase,i,count,covered,target,before,after);
    }
    if (fd>=0 && close(fd)) exit(6);
    if (covered<rounds) exit(6);
    row(phase,"end");
}
int main(int argc,char **argv) {
    (void)argv;
    if(argc!=1)return 2;
    long hz=sysconf(_SC_CLK_TCK);
    if(hz<=0)return 3;
    printf("hz %ld\n",hz);
    timer("absolute20",20000000,100,0);
    timer("periodic20",20000000,100,1);
    timer("absolute200",200000000,10,0);
    timer("periodic200",200000000,10,1);
    puts("complete");return 0;
}
