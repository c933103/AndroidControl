#include <errno.h>
#include <stdlib.h>
#include <signal.h>
#include <sys/prctl.h>
#include <sys/wait.h>
#include <unistd.h>

#ifndef BUILT_IN_SHELL_PROGRAM
#define BUILT_IN_SHELL_PROGRAM "/system/bin/sh"
#endif

namespace {
// Only called after setsid() succeeds. Group zero is our kernel-owned group;
// no externally supplied PID or reusable historical group ID is signalled.
void stop_group(int) {
    kill(0, SIGKILL);
    _exit(125);
}

bool handle(int signal, void (*handler)(int)) {
    struct sigaction action{};
    action.sa_handler = handler;
    sigemptyset(&action.sa_mask);
    return sigaction(signal, &action, nullptr) == 0;
}
}

int main(int argc, char **argv) {
    if (argc != 2) return 125;
    char *tail = nullptr;
    const long parent = strtol(argv[1], &tail, 10);
    if (*tail != 0 || parent <= 1 || getppid() != parent || setsid() < 0) return 125;
    if (!handle(SIGTERM, stop_group) || !handle(SIGHUP, stop_group)) return 125;
    sigset_t signals;
    sigemptyset(&signals);
    sigaddset(&signals, SIGTERM);
    sigaddset(&signals, SIGHUP);
    if (sigprocmask(SIG_UNBLOCK, &signals, nullptr) < 0) return 125;
    // Do not leave the shell running if its owning Android service disappears.
    // A second parent check covers death before prctl installed the signal.
    if (prctl(PR_SET_PDEATHSIG, SIGTERM) < 0 || getppid() != parent) return 125;
    const pid_t shell = fork();
    if (shell < 0) return 125;
    if (shell == 0) {
        // A command shell should take normal signals, not act as a supervisor.
        if (!handle(SIGTERM, SIG_DFL) || !handle(SIGHUP, SIG_DFL)) _exit(125);
        execl(BUILT_IN_SHELL_PROGRAM, "sh", "-s", nullptr);
        _exit(126);
    }

    // Only the actual shell and its children own these data pipes.
    close(STDIN_FILENO);
    close(STDOUT_FILENO);
    close(STDERR_FILENO);
    int status;
    while (waitpid(shell, &status, 0) < 0 && errno == EINTR) {}
    // A normal 'exit' also ends ordinary children left in the session group.
    stop_group(0);
}
