// Linux process-usage adapter. Application stdout/stderr pass through unchanged.
#include <cerrno>
#include <csignal>
#include <cstring>
#include <fcntl.h>
#include <iomanip>
#include <iostream>
#include <sstream>
#include <string>
#include <sys/prctl.h>
#include <sys/resource.h>
#include <sys/types.h>
#include <sys/wait.h>
#include <unistd.h>

namespace {
bool write_all(int fd, const void* data, std::size_t length) {
    const auto* p = static_cast<const char*>(data);
    while (length) {
        auto n = ::write(fd, p, length);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) return false;
        p += n;
        length -= static_cast<std::size_t>(n);
    }
    return true;
}

int fail(const char* what) {
    std::cerr << "prento-usage: " << what << ": " << std::strerror(errno) << '\n';
    return 1;
}
}

int main(int argc, char** argv) {
    if (argc < 4 || std::string(argv[2]) != "--" || argv[3][0] != '/') {
        std::cerr << "usage: prento-usage <new-resource-json-path> -- <absolute-executable> [args...]\n";
        return 2;
    }
    int output = ::open(argv[1], O_WRONLY | O_CREAT | O_EXCL | O_CLOEXEC, 0644);
    if (output < 0) return fail("open resource output");

    // Synchronous signal waiting prevents a signal/reap PID-reuse race.
    sigset_t signals, original;
    ::sigemptyset(&signals);
    ::sigaddset(&signals, SIGTERM);
    ::sigaddset(&signals, SIGINT);
    ::sigaddset(&signals, SIGCHLD);
    struct sigaction action{};
    action.sa_handler = SIG_DFL;
    ::sigemptyset(&action.sa_mask);
    if (::sigaction(SIGTERM, &action, nullptr) || ::sigaction(SIGINT, &action, nullptr) ||
        ::sigaction(SIGCHLD, &action, nullptr) || ::sigprocmask(SIG_BLOCK, &signals, &original)) {
        int saved = errno; ::close(output); errno = saved; return fail("configure signals");
    }

    int exec_error[2];
    if (::pipe2(exec_error, O_CLOEXEC)) {
        int saved = errno; ::close(output); errno = saved; return fail("create exec status pipe");
    }
    const pid_t parent = ::getpid();
    const pid_t child = ::fork();
    if (child < 0) {
        int saved = errno; ::close(exec_error[0]); ::close(exec_error[1]); ::close(output); errno = saved; return fail("fork");
    }
    if (child == 0) {
        ::close(exec_error[0]);
        ::close(output);
        if (::prctl(PR_SET_PDEATHSIG, SIGKILL) != 0) {
            int error = errno; write_all(exec_error[1], &error, sizeof(error)); _exit(126);
        }
        if (::getppid() != parent) _exit(126);
        // The child must be able to receive forwarded shutdown signals.
        ::sigdelset(&original, SIGTERM);
        ::sigdelset(&original, SIGINT);
        ::sigdelset(&original, SIGCHLD);
        if (::sigprocmask(SIG_SETMASK, &original, nullptr)) {
            int error = errno; write_all(exec_error[1], &error, sizeof(error)); _exit(126);
        }
        ::execv(argv[3], argv + 3);
        int error = errno;
        write_all(exec_error[1], &error, sizeof(error));
        const char message[] = "prento-usage: exec failed\n";
        write_all(STDERR_FILENO, message, sizeof(message) - 1);
        _exit(error == ENOENT ? 127 : 126);
    }

    ::close(exec_error[1]);
    int status = 0;
    struct rusage usage{};
    while (true) {
        const pid_t result = ::wait4(child, &status, WNOHANG, &usage);
        if (result == child) break;
        if (result < 0 && errno != EINTR) {
            int saved = errno; ::kill(child, SIGKILL); ::close(exec_error[0]); ::close(output); errno = saved; return fail("wait4");
        }
        if (result < 0) continue;
        const int signal_number = ::sigwaitinfo(&signals, nullptr);
        if (signal_number == SIGTERM || signal_number == SIGINT) ::kill(child, signal_number);
        else if (signal_number < 0 && errno != EINTR) {
            int saved = errno; ::kill(child, SIGKILL); ::close(exec_error[0]); ::close(output); errno = saved; return fail("wait for signal");
        }
    }
    int child_exec_errno = 0;
    ssize_t n;
    do { n = ::read(exec_error[0], &child_exec_errno, sizeof(child_exec_errno)); } while (n < 0 && errno == EINTR);
    ::close(exec_error[0]);
    if (n < 0 || (n != 0 && n != static_cast<ssize_t>(sizeof(child_exec_errno)))) {
        ::close(output);
        std::cerr << "prento-usage: incomplete exec status\n";
        return 1;
    }
    const int term_signal = WIFSIGNALED(status) ? WTERMSIG(status) : 0;
    const int code = WIFEXITED(status) ? WEXITSTATUS(status) : (term_signal ? 128 + term_signal : 1);
    const double cpu = static_cast<double>(usage.ru_utime.tv_sec + usage.ru_stime.tv_sec) +
                       static_cast<double>(usage.ru_utime.tv_usec + usage.ru_stime.tv_usec) / 1000000.0;
    std::ostringstream json;
    json << "{\"schema_version\":1,\"child_pid\":" << child
         << ",\"cpu_seconds\":" << std::fixed << std::setprecision(6) << cpu
         << ",\"peak_rss_kib\":" << usage.ru_maxrss
         << ",\"exit_code\":" << code << ",\"term_signal\":" << term_signal
         << ",\"exec_errno\":" << child_exec_errno << ",\"wait_status\":" << status << "}\n";
    const auto text = json.str();
    if (!write_all(output, text.data(), text.size())) {
        int saved = errno; ::close(output); errno = saved; return fail("write resource output");
    }
    if (::close(output)) return fail("close resource output");
    return code;
}
