/* SPDX-FileCopyrightText: 2026 AndroidControl contributors
 * SPDX-License-Identifier: Apache-2.0 */
/* Diagnostic-only one-shot. Read-only; no task_for_pid, privilege, or config changes. */
#include <stdio.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#include <limits.h>
#ifdef __APPLE__
#include <unistd.h>
#include <libproc.h>
#include <sys/proc_info.h>
/* XNU proc_info_private.h defines flavor 28 (unique thread IDs).
 * SDKs may omit it. If unavailable at runtime, fail closed; do not
 * feed cthread_self handles into PROC_PIDTHREADID64INFO. */
#ifndef PROC_PIDLISTTHREADIDS
#define PROC_PIDLISTTHREADIDS 28
#endif
#endif
static int is_hvf(const char *name, uint32_t *cpu) {
    unsigned long n; char *end;
    if (strncmp(name,"CPU ",4) || name[4]<'0' || name[4]>'9') return 0;
    errno=0; n=strtoul(name+4,&end,10);
    if (errno || n>63 || strcmp(end,"/HVF")) return 0;
    *cpu=(uint32_t)n; return 1;
}
static int pid_arg(const char *p, int *pid) {
    char *end; long n; if (*p<'0'||*p>'9')return 0;
    errno=0;n=strtol(p,&end,10);if(errno||*end||n<2||n>INT_MAX)return 0;
    *pid=(int)n;return 1;
}
/* Exact product names from the Android emulator launcher. Never prefix-match. */
static const char *engine_kind(const char *path) {
    const char *base = strrchr(path, '/');
    if (!base) return NULL;
    if (!strcmp(base+1,"qemu-system-x86_64")) return "windowed";
    if (!strcmp(base+1,"qemu-system-x86_64-headless")) return "headless";
    return NULL;
}
#ifdef __APPLE__
static const char *identity(int pid, struct proc_bsdinfo *b, const char **engine){
    char path[PROC_PIDPATHINFO_MAXSIZE];
    *engine=NULL;
    if(proc_pidinfo(pid,PROC_PIDTBSDINFO,0,b,sizeof(*b))!=(int)sizeof(*b))return "bsd-info-unavailable";
    if(b->pbi_uid!=getuid())return "uid-mismatch";
    int n=proc_pidpath(pid,path,sizeof(path));
    if(n<=0||n>=(int)sizeof(path))return "executable-path-unavailable";
    path[n]=0;
    *engine=engine_kind(path);
    return *engine ? NULL : "unexpected-executable";
}
#endif
int main(int argc,char **argv){
    if(argc==2 && strcmp(argv[1],"--self-test")==0){uint32_t c=99;int p=0;
        if(!engine_kind("/sdk/emulator/qemu/darwin-x86_64/qemu-system-x86_64")||
           !engine_kind("/sdk/emulator/qemu/darwin-x86_64/qemu-system-x86_64-headless")||
           engine_kind("/sdk/qemu-system-x86_64-helper")||engine_kind("/sdk/qemu-system-aarch64-headless")||
           engine_kind("qemu-system-x86_64")||engine_kind("/sdk/qemu-system-x86_64-headless-other")||
           !is_hvf("CPU 0/HVF",&c)||c!=0||!is_hvf("CPU 63/HVF",&c)||is_hvf("CPU 64/HVF",&c)||is_hvf("CPU 0/HVF confidential",&c)||is_hvf("CPU 0/KVM",&c)||is_hvf("CPU -1/HVF",&c)||!pid_arg("123",&p)||p!=123||pid_arg("1",&p)||pid_arg("12x",&p)||pid_arg(" 578",&p))return 2;
        puts("{\"status\":\"self-test-pass\"}");return 0;
    }
    int pid;if(argc!=2||!pid_arg(argv[1],&pid)){puts("{\"status\":\"invalid-pid\"}");return 2;}
#ifndef __APPLE__
    puts("{\"status\":\"unsupported-host\"}");return 0;
#else
    struct proc_bsdinfo before,after;uint64_t tids[256];
    const char *engine=NULL,*later_engine=NULL;
    const char *failure=identity(pid,&before,&engine);
    if(failure){printf("{\"status\":\"%s\"}\n",failure);return 0;}
    int bytes=proc_pidinfo(pid,PROC_PIDLISTTHREADIDS,0,tids,sizeof(tids));
    if(bytes<=0||bytes>=(int)sizeof(tids)||bytes%(int)sizeof(uint64_t)){puts("{\"status\":\"thread-list-unavailable\"}");return 0;}
    struct rec{uint32_t cpu;uint64_t tid,user,system;int state;} matches[64],anonymous[255];unsigned count=0,anon_count=0;int failures=0,unnamed=0,other_named=0;
    struct proc_taskinfo task;
    int task_ok=proc_pidinfo(pid,PROC_PIDTASKINFO,0,&task,sizeof(task))==(int)sizeof(task);
    for(int i=0;i<bytes/(int)sizeof(uint64_t);++i){struct proc_threadinfo t;uint32_t cpu;
        if(proc_pidinfo(pid,PROC_PIDTHREADID64INFO,tids[i],&t,sizeof(t))!=(int)sizeof(t)){++failures;continue;}
        t.pth_name[sizeof(t.pth_name)-1]=0;
        if(!is_hvf(t.pth_name,&cpu)){if(t.pth_name[0])++other_named;else {++unnamed;if(anon_count>=255){puts("{\"status\":\"ambiguous\"}");return 0;}anonymous[anon_count++]=(struct rec){0,tids[i],t.pth_user_time,t.pth_system_time,t.pth_run_state};}continue;}
        if(count>=64){puts("{\"status\":\"ambiguous\"}");return 0;}
        for(unsigned j=0;j<count;j++)if(matches[j].cpu==cpu){puts("{\"status\":\"ambiguous\"}");return 0;}
        matches[count++]=(struct rec){cpu,tids[i],t.pth_user_time,t.pth_system_time,t.pth_run_state};
    }
    if(identity(pid,&after,&later_engine)||strcmp(engine,later_engine)||before.pbi_start_tvsec!=after.pbi_start_tvsec||before.pbi_start_tvusec!=after.pbi_start_tvusec){puts("{\"status\":\"identity-changed\"}");return 0;}
    printf("{\"status\":\"%s\",\"pid\":%d,\"engine\":\"%s\",\"startSeconds\":%llu,\"startMicros\":%llu,\"unreadableThreads\":%d,\"listedThreads\":%zu,\"unnamedThreads\":%d,\"otherNamedThreads\":%d",count?"observed":"named-hvf-thread-unavailable",pid,engine,(unsigned long long)before.pbi_start_tvsec,(unsigned long long)before.pbi_start_tvusec,failures,(size_t)bytes/sizeof(uint64_t),unnamed,other_named);
    /* Process totals are Mach ticks, not vCPU time or nanoseconds. */
    if(task_ok && task.pti_threadnum>=0 && task.pti_numrunning>=0 && task.pti_numrunning<=task.pti_threadnum)
        printf(",\"processStats\":{\"userMachTicks\":%llu,\"systemMachTicks\":%llu,\"threadCount\":%d,\"runningCount\":%d}",(unsigned long long)task.pti_total_user,(unsigned long long)task.pti_total_system,task.pti_threadnum,task.pti_numrunning);
    printf(",\"threads\":[");
    for(unsigned i=0;i<count;i++){struct rec x=matches[i];printf("%s{\"cpu\":%u,\"threadId\":%llu,\"userTimeNs\":%llu,\"systemTimeNs\":%llu,\"runState\":%d}",i?",":"",x.cpu,(unsigned long long)x.tid,(unsigned long long)x.user,(unsigned long long)x.system,x.state);}
    printf("],\"anonymousThreads\":[");
    for(unsigned i=0;i<anon_count;i++){struct rec x=anonymous[i];printf("%s{\"threadId\":%llu,\"userTimeNs\":%llu,\"systemTimeNs\":%llu,\"runState\":%d}",i?",":"",(unsigned long long)x.tid,(unsigned long long)x.user,(unsigned long long)x.system,x.state);}
    puts("]}");return 0;
#endif
}
