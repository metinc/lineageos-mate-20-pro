/* Read OTA offer fields from the signed x86 HiSuite 14.0.0.380 process. */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <bcrypt.h>
#include <stdio.h>
#include <string.h>

#ifndef HISUITE_SHA256
#define HISUITE_SHA256 "4549da99080922facf3349b78179dee975c1d5d259fe4ea41a533da46697d304"
#endif
#ifndef HISUITE_HOOK_RVA
#define HISUITE_HOOK_RVA 0x2aba03
#endif

#define VERSION_LIMIT 96
#define ID_LIMIT 64
#define URL_LIMIT 2048

struct msvc_string {
    union {
        char bytes[16];
        WCHAR wide[8];
        DWORD heap;
    } storage;
    DWORD size;
    DWORD capacity;
};

struct ota_component {
    char before_version[0x268];
    struct msvc_string version;
    char before_url[0x18];
    struct msvc_string url;
    struct msvc_string version_id;
};

_Static_assert(sizeof(void *) == 4, "Build the OTA logger for 32-bit Windows.");

static BOOL verify_binary(HANDLE file)
{
    BCRYPT_ALG_HANDLE algorithm = NULL;
    BCRYPT_HASH_HANDLE hash = NULL;
    unsigned char digest[32], buffer[32768];
    char hex[65];
    DWORD count;
    BOOL matches = FALSE;
    if (BCryptOpenAlgorithmProvider(&algorithm, BCRYPT_SHA256_ALGORITHM, NULL, 0) < 0 ||
        BCryptCreateHash(algorithm, &hash, NULL, 0, NULL, 0, 0) < 0) {
        goto finish;
    }
    for (;;) {
        if (!ReadFile(file, buffer, sizeof(buffer), &count, NULL)) {
            goto finish;
        }
        if (!count) {
            break;
        }
        if (BCryptHashData(hash, buffer, count, 0) < 0) {
            goto finish;
        }
    }
    if (BCryptFinishHash(hash, digest, sizeof(digest), 0) >= 0) {
        for (size_t i = 0; i < sizeof(digest); i++) {
            snprintf(hex + 2 * i, 3, "%02x", digest[i]);
        }
        matches = strcmp(hex, HISUITE_SHA256) == 0;
    }
finish:
    if (hash) {
        BCryptDestroyHash(hash);
    }
    if (algorithm) {
        BCryptCloseAlgorithmProvider(algorithm, 0);
    }
    return matches;
}

static BOOL read_remote(HANDLE process, DWORD address, void *dest, SIZE_T length)
{
    SIZE_T got;
    return ReadProcessMemory(process, (const void *)(ULONG_PTR)address, dest, length, &got) && got == length;
}

static BOOL read_string(HANDLE process, const struct msvc_string *string,
                        void *dest, DWORD limit, DWORD unit)
{
    if (string->size == 0 || string->size > limit || string->size > string->capacity) {
        return FALSE;
    }
    DWORD length = string->size * unit;
    if (string->capacity < sizeof(string->storage) / unit) {
        memcpy(dest, &string->storage, length);
        return TRUE;
    }
    return read_remote(process, string->storage.heap, dest, length);
}

static BOOL id_character(char ch)
{
    return (ch >= 'a' && ch <= 'z') || (ch >= 'A' && ch <= 'Z') ||
           (ch >= '0' && ch <= '9') || ch == '.' || ch == '-' || ch == '_';
}

/* Preserve the package URL path. Drop query strings and fragments and reject userinfo. */
static size_t public_url_length(const char *url, size_t size)
{
    size_t end;
    if (size >= 8 && memcmp(url, "https://", 8) == 0) {
        end = 8;
    } else if (size >= 7 && memcmp(url, "http://", 7) == 0) {
        end = 7;
    } else {
        return 0;
    }
    size_t host_start = end;
    while (end < size && url[end] != '/') {
        if (!id_character(url[end]) && url[end] != ':') {
            return 0;
        }
        end++;
    }
    if (end == host_start || end == size) {
        return 0;
    }
    while (end < size && url[end] != '?' && url[end] != '#') {
        unsigned char ch = url[end];
        if (ch <= ' ' || ch >= 127 || ch == '\\') {
            return 0;
        }
        end++;
    }
    return end;
}

static BOOL log_component(HANDLE process, DWORD frame, FILE *log)
{
    DWORD address;
    struct ota_component component;
    WCHAR version_wide[VERSION_LIMIT];
    char version[VERSION_LIMIT * 3 + 1], id[ID_LIMIT + 1], url[URL_LIMIT + 1];
    if (!read_remote(process, frame - 0x66c, &address, sizeof(address)) ||
        !read_remote(process, address, &component, sizeof(component)) ||
        !read_string(process, &component.version, version_wide, VERSION_LIMIT, sizeof(WCHAR)) ||
        !read_string(process, &component.version_id, id, ID_LIMIT, 1) ||
        !read_string(process, &component.url, url, URL_LIMIT, 1)) {
        return TRUE;
    }
    size_t url_length = public_url_length(url, component.url.size);
    if (!url_length) {
        return TRUE;
    }
    for (DWORD i = 0; i < component.version_id.size; i++) {
        if (!id_character(id[i])) {
            return TRUE;
        }
    }
    for (DWORD i = 0; i < component.version.size; i++) {
        if (version_wide[i] < ' ' || (version_wide[i] >= 127 && version_wide[i] <= 159)) {
            return TRUE;
        }
    }
    int utf8 = WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, version_wide, (int)component.version.size,
                                   version, sizeof(version) - 1, NULL, NULL);
    if (utf8 == 0) {
        return TRUE;
    }
    version[utf8] = '\0';
    id[component.version_id.size] = '\0';
    url[url_length] = '\0';
    return fprintf(log, "version=%s\tid=%s\turl=%s\r\n", version, id, url) >= 0 && fflush(log) == 0;
}

static BOOL arm_thread(HANDLE thread, DWORD address)
{
    CONTEXT context = { .ContextFlags = CONTEXT_DEBUG_REGISTERS };
    if (!GetThreadContext(thread, &context)) {
        return FALSE;
    }
    context.Dr0 = address;
    context.Dr7 = (context.Dr7 & ~0x000f0003u) | 1;
    return SetThreadContext(thread, &context);
}

static BOOL observe_breakpoint(HANDLE process, DWORD thread_id, FILE *log)
{
    HANDLE thread = OpenThread(THREAD_GET_CONTEXT | THREAD_SET_CONTEXT, FALSE, thread_id);
    if (!thread) {
        return FALSE;
    }
    CONTEXT context = { .ContextFlags = CONTEXT_CONTROL | CONTEXT_DEBUG_REGISTERS };
    BOOL result = GetThreadContext(thread, &context);
    if (result) {
        BOOL logged = log_component(process, context.Ebp, log);
        context.EFlags |= 0x10000; /* Resume past the execution breakpoint once. */
        context.Dr6 = 0;
        result = SetThreadContext(thread, &context) && logged;
    }
    CloseHandle(thread);
    return result;
}

static int observe_process(const PROCESS_INFORMATION *process, FILE *log)
{
    DWORD address = 0;
    BOOL initial_break = TRUE;
    for (;;) {
        DEBUG_EVENT event;
        if (!WaitForDebugEvent(&event, INFINITE)) {
            fprintf(stderr, "WaitForDebugEvent failed (Windows error %lu).\n", GetLastError());
            return 1;
        }
        DWORD action = DBG_CONTINUE;
        BOOL observed = TRUE;
        BOOL exited = FALSE;
        switch (event.dwDebugEventCode) {
        case CREATE_PROCESS_DEBUG_EVENT:
            address = (DWORD)(ULONG_PTR)event.u.CreateProcessInfo.lpBaseOfImage + HISUITE_HOOK_RVA;
            observed = arm_thread(event.u.CreateProcessInfo.hThread, address);
            if (event.u.CreateProcessInfo.hFile) {
                CloseHandle(event.u.CreateProcessInfo.hFile);
            }
            break;
        case CREATE_THREAD_DEBUG_EVENT:
            observed = arm_thread(event.u.CreateThread.hThread, address);
            break;
        case LOAD_DLL_DEBUG_EVENT:
            if (event.u.LoadDll.hFile) {
                CloseHandle(event.u.LoadDll.hFile);
            }
            break;
        case EXCEPTION_DEBUG_EVENT: {
            const EXCEPTION_RECORD *exception = &event.u.Exception.ExceptionRecord;
            DWORD code = exception->ExceptionCode;
            if ((code == EXCEPTION_SINGLE_STEP || code == 0x4000001e) &&
                (DWORD)(ULONG_PTR)exception->ExceptionAddress == address) {
                observed = observe_breakpoint(process->hProcess, event.dwThreadId, log);
            } else if (initial_break && (code == EXCEPTION_BREAKPOINT || code == 0x4000001f)) {
                initial_break = FALSE;
            } else {
                if (!event.u.Exception.dwFirstChance) {
                    fprintf(stderr, "HiSuite raised an unhandled exception (%#lx).\n", code);
                }
                action = DBG_EXCEPTION_NOT_HANDLED;
            }
            break;
        }
        case EXIT_PROCESS_DEBUG_EVENT:
            exited = TRUE;
            break;
        }
        if (!ContinueDebugEvent(event.dwProcessId, event.dwThreadId, action)) {
            fprintf(stderr, "ContinueDebugEvent failed (Windows error %lu).\n", GetLastError());
            return 1;
        }
        if (exited) {
            if (event.u.ExitProcess.dwExitCode != 0) {
                fprintf(stderr, "HiSuite exited with status %#lx.\n", event.u.ExitProcess.dwExitCode);
            }
            return event.u.ExitProcess.dwExitCode != 0;
        }
        if (!observed) {
            fprintf(stderr, "The OTA observer lost access to a thread or to the log file.\n");
            /* Closing this debugging session closes its child. A detached
               process would still carry our execution breakpoints. */
            return 1;
        }
    }
}

int wmain(int argc, WCHAR **argv)
{
    if (argc > 2) {
        fprintf(stderr, "Usage: HiSuite-OTA-Logger.exe [path to signed HiSuite.exe]\n");
        return 1;
    }
    WCHAR log_path[MAX_PATH], path[MAX_PATH], working[MAX_PATH];
    DWORD length = GetModuleFileNameW(NULL, log_path, MAX_PATH);
    if (!length || length >= MAX_PATH) {
        return 1;
    }
    WCHAR *name = wcsrchr(log_path, L'\\');
    static const WCHAR logfile[] = L"HiSuite-OTA-URLs.log";
    static const WCHAR executable[] = L"HiSuite.exe";
    if (!name || (size_t)(name + 1 - log_path) + ARRAYSIZE(logfile) > MAX_PATH) {
        return 1;
    }
    size_t directory_length = (size_t)(name + 1 - log_path);
    if (argc == 2) {
        length = GetFullPathNameW(argv[1], MAX_PATH, path, &name);
        if (!length || length >= MAX_PATH || !name) {
            return 1;
        }
    } else {
        memcpy(path, log_path, directory_length * sizeof(WCHAR));
        name = path + directory_length;
        memcpy(name, executable, sizeof(executable));
    }
    size_t working_length = (size_t)(name - path);
    if (working_length == 0) {
        return 1;
    }
    memcpy(working, path, working_length * sizeof(WCHAR));
    working[working_length] = L'\0';
    memcpy(log_path + directory_length, logfile, sizeof(logfile));
    HANDLE original = CreateFileW(path, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
    if (original == INVALID_HANDLE_VALUE || !verify_binary(original)) {
        if (original != INVALID_HANDLE_VALUE) {
            CloseHandle(original);
        }
        fprintf(stderr, "Use this logger with the original Windows HiSuite.exe 14.0.0.380.\n");
        return 1;
    }
    FILE *log = _wfopen(log_path, L"ab");
    if (!log) {
        fprintf(stderr, "The logger directory must be writable for the OTA log.\n");
        CloseHandle(original);
        return 1;
    }

    STARTUPINFOW startup = { .cb = sizeof(startup) };
    PROCESS_INFORMATION process;
    BOOL started = CreateProcessW(path, NULL, NULL, NULL, FALSE, DEBUG_ONLY_THIS_PROCESS, NULL, working, &startup, &process);
    CloseHandle(original);
    if (!started) {
        fprintf(stderr, "Could not start the signed HiSuite executable (Windows error %lu).\n", GetLastError());
        fclose(log);
        return 1;
    }
    puts("Watching HiSuite OTA offers. Output: HiSuite-OTA-URLs.log");
    fflush(stdout);
    int status = observe_process(&process, log);
    CloseHandle(process.hThread);
    CloseHandle(process.hProcess);
    fclose(log);
    return status;
}
