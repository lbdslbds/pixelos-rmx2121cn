// Read-only target smoke test. Only query public build and boot status properties.
#include <bpf/KernelUtils.h>

static bool propertyIs(const char* name, const char* expected) {
    char value[PROP_VALUE_MAX] = {};
    const int n = __system_property_get(name, value);
    const bool match = n > 0 && strcmp(value, expected) == 0;
    printf("%s  %s\n", match ? "PASS" : "FAIL", name);
    return match;
}

int main() {
    bool ok = android::bpf::isRmx2121LegacyKernel() &&
              android::bpf::isKernelVersion(4, 14) &&
              !android::bpf::isAtLeastKernelVersion(4, 19);
    printf("%s  RMX2121CN and 4.14.186+ feature selection\n", ok ? "PASS" : "FAIL");
    ok &= propertyIs("ro.board.platform", "mt6885");
    ok &= propertyIs("ro.vndk.version", "31");
    ok &= propertyIs("ro.build.version.sdk", "37");
    ok &= propertyIs("ro.zygote", "zygote64_32");
    ok &= propertyIs("sys.boot_completed", "1");
    ok &= propertyIs("init.svc.netd", "running");
    return ok ? 0 : 1;
}
