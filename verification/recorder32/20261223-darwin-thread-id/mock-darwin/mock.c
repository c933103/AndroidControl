#include <unistd.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include "sys/proc_info.h"
#include "libproc.h"
/* Deliberately different namespaces, matching XNU. Public SDK mock omits 28. */
#define MOCK_PIDLISTTHREADIDS 28
static int ids;
static int scenario(const char *s){const char *v=getenv("TEST_CASE");return v&&!strcmp(s,v);}
int proc_pidinfo(int pid,int flavor,uint64_t arg,void *buf,int size){
    if(pid!=345)return 0;
    if(flavor==PROC_PIDTBSDINFO && size==(int)sizeof(struct proc_bsdinfo)){
        if(scenario("bsd"))return 0;
        struct proc_bsdinfo *b=buf; b->pbi_uid=getuid()+(scenario("uid")?1:0);
        b->pbi_start_tvsec=123+(scenario("reuse")&&ids?1:0);b->pbi_start_tvusec=456; ++ids; return size;
    }
    if(flavor==PROC_PIDTASKINFO && size==(int)sizeof(struct proc_taskinfo)){
        if(scenario("task-unavailable"))return 0;
        struct proc_taskinfo *t=buf;
        t->pti_total_user=300;t->pti_total_system=400;t->pti_threadnum=1;t->pti_numrunning=1;
        return size;
    }
    if(flavor==PROC_PIDLISTTHREADS){uint64_t *v=buf;*v=0x12345678;return sizeof(*v);}
    if(flavor==MOCK_PIDLISTTHREADIDS){
        if(scenario("unique-list-unavailable"))return 0;
        uint64_t *v=buf;*v=20;return sizeof(*v);
    }
    if(flavor==PROC_PIDTHREADID64INFO && arg==20 && size==(int)sizeof(struct proc_threadinfo)){
        if(scenario("unreadable-thread"))return 0;
        struct proc_threadinfo *t=buf;t->pth_user_time=20;t->pth_system_time=40;t->pth_run_state=1;
        strcpy(t->pth_name,scenario("unnamed-thread")?"":scenario("wrong-thread")?"CPU 0/KVM":"CPU 0/HVF");return size;
    }
    return 0;
}
int proc_pidpath(int pid,void *buf,uint32_t size){
    if(pid!=345||scenario("path"))return 0;
    const char *s="/sdk/emulator/qemu/darwin-x86_64/qemu-system-x86_64-headless";
    if(scenario("windowed")||(scenario("engine-change")&&ids>1))s="/sdk/emulator/qemu/darwin-x86_64/qemu-system-x86_64";
    if(scenario("other"))s="/sdk/emulator/qemu/darwin-x86_64/qemu-system-x86_64-headless-helper";
    if(strlen(s)+1>size)return 0;
    strcpy(buf,s);return strlen(s);
}
