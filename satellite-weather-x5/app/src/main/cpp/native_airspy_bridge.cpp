#include <jni.h>

namespace {
constexpr jint kBackendNotBundled = -100;
}

// This JNI scaffold is intentionally non-functional as an SDR driver.
// It makes the Kotlin/native boundary buildable without copying GPL code
// into the planned commercial app. Replace these return values only after
// an appropriately licensed Airspy HF+ Android backend is integrated.

extern "C" JNIEXPORT jint JNICALL
Java_cz_x5_satelliteweather_NativeAirspyBridge_nativeOpenFromFd(
    JNIEnv* /* env */, jobject /* thiz */, jint file_descriptor) {
    return file_descriptor >= 0 ? kBackendNotBundled : -1;
}

extern "C" JNIEXPORT jint JNICALL
Java_cz_x5_satelliteweather_NativeAirspyBridge_nativeStart(
    JNIEnv* /* env */, jobject /* thiz */) {
    return kBackendNotBundled;
}

extern "C" JNIEXPORT jint JNICALL
Java_cz_x5_satelliteweather_NativeAirspyBridge_nativeStop(
    JNIEnv* /* env */, jobject /* thiz */) {
    return kBackendNotBundled;
}

extern "C" JNIEXPORT jint JNICALL
Java_cz_x5_satelliteweather_NativeAirspyBridge_nativeClose(
    JNIEnv* /* env */, jobject /* thiz */) {
    return kBackendNotBundled;
}
