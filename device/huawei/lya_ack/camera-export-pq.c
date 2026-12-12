#include <dlfcn.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>

int main(int argc, char **argv)
{
    if (argc != 4) {
        fprintf(stderr, "usage: %s library scene module\n", argv[0]);
        return 2;
    }

    void *lib = dlopen(argv[1], RTLD_NOW | RTLD_LOCAL);
    if (!lib) {
        fprintf(stderr, "%s\n", dlerror());
        return 1;
    }
    int (*get_size)(void) = dlsym(lib, "getPqSettingSize");
    int (*get_setting)(const char *, char *, const char *, void *, int) =
        dlsym(lib, "getPqSetting");
    if (!get_size || !get_setting || get_size() != 0x1a2c98)
        return 1;

    size_t length = get_size();
    char selected[256] = {0};
    void *data = calloc(length, 1);
    if (!data || get_setting(argv[2], selected, argv[3], data, length))
        return 1;
    fprintf(stderr, "scene %s, module %s, selected %s, bytes %zu\n",
            argv[2], argv[3], selected, length);
    return fwrite(data, 1, length, stdout) == length && fflush(stdout) == 0 ? 0 : 1;
}
