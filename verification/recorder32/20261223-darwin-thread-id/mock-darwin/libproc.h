#ifndef TEST_LIBPROC_H
#define TEST_LIBPROC_H
#include <stdint.h>
int proc_pidinfo(int pid,int flavor,uint64_t arg,void *buf,int size);
int proc_pidpath(int pid,void *buf,uint32_t size);
#endif
