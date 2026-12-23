#ifndef TEST_PROC_INFO_H
#define TEST_PROC_INFO_H
#include <stdint.h>
#define PROC_PIDTBSDINFO 3
#define PROC_PIDLISTTHREADS 6
#define PROC_PIDTASKINFO 4
#define PROC_PIDTHREADID64INFO 15
#define PROC_PIDPATHINFO_MAXSIZE 4096
struct proc_bsdinfo { unsigned int pbi_uid; uint64_t pbi_start_tvsec,pbi_start_tvusec; };
struct proc_taskinfo { uint64_t pti_total_user,pti_total_system; int pti_threadnum,pti_numrunning; };
struct proc_threadinfo { uint64_t pth_user_time,pth_system_time; int pth_run_state; char pth_name[64]; };
#endif
