package cz.x5.satelliteweather

/**
 * JNI boundary for the future native Airspy HF+ transport.
 *
 * The current native library is deliberately a stub: it validates the integration
 * boundary but does not open the receiver or claim to stream IQ samples.
 */
internal object NativeAirspyBridge {
    const val BACKEND_NOT_BUNDLED = -100

    val isLoaded: Boolean by lazy {
        runCatching { System.loadLibrary("x5airspy") }.isSuccess
    }

    external fun nativeOpenFromFd(fileDescriptor: Int): Int
    external fun nativeStart(): Int
    external fun nativeStop(): Int
    external fun nativeClose(): Int
}
