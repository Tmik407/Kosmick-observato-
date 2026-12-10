package cz.x5.satelliteweather

import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.sin

/**
 * Initial, testable IQ conditioning primitives for the LRPT receive chain.
 *
 * This is a batch-processing reference stage, not yet wired to the live RTL-TCP
 * stream. Streaming state, AGC, carrier recovery and symbol timing are separate
 * stages and must be validated with recorded off-air IQ before use for decoding.
 */
internal object LrptDsp {
    /** Convert unsigned RTL-SDR 8-bit interleaved I/Q bytes to normalized floats. */
    fun unsigned8IqToFloat(samples: ByteArray): FloatArray {
        require(samples.size % 2 == 0) { "IQ input must contain interleaved I/Q pairs" }
        return FloatArray(samples.size) { index ->
            (((samples[index].toInt() and 0xFF) - 127.5f) / 127.5f)
        }
    }

    /** Design an odd-length, Hamming-windowed low-pass FIR with unity DC gain. */
    fun designLowPass(sampleRateHz: Double, cutoffHz: Double, tapCount: Int =  nineTaps): FloatArray {
        require(sampleRateHz > 0.0)
        require(cutoffHz > 0.0 && cutoffHz < sampleRateHz / 2.0)
        require(tapCount >= 3 && tapCount % 2 == 1)
        val middle = tapCount / 2
        val taps = DoubleArray(tapCount)
        for (n in 0 until tapCount) {
            val offset = n - middle
            val ideal = if (offset == 0) {
                2.0 * cutoffHz / sampleRateHz
            } else {
                sin(2.0 * PI * cutoffHz * offset / sampleRateHz) / (PI * offset)
            }
            val window = 0.54 - 0.46 * cos(2.0 * PI * n / (tapCount - 1))
            taps[n] = ideal * window
        }
        val sum = taps.sum()
        require(sum != 0.0)
        return FloatArray(tapCount) { (taps[it] / sum).toFloat() }
    }

    /** Apply the same real FIR coefficients independently to I and Q. */
    fun filterComplex(iq: FloatArray, taps: FloatArray): FloatArray {
        require(iq.size % 2 == 0) { "IQ input must contain I/Q pairs" }
        require(taps.isNotEmpty())
        val symbols = iq.size / 2
        val result = FloatArray(iq.size)
        val half = taps.size / 2
        for (sample in 0 until symbols) {
            var iValue = 0.0
            var qValue = 0.0
            for (tap in taps.indices) {
                val source = sample + tap - half
                if (source in 0 until symbols) {
                    iValue += iq[source * 2] * taps[tap]
                    qValue += iq[source * 2 + 1] * taps[tap]
                }
            }
            result[sample * 2] = iValue.toFloat()
            result[sample * 2 + 1] = qValue.toFloat()
        }
        return result
    }

    /**
     * Resample interleaved complex samples using linear interpolation.
     * Always low-pass filter before reducing the sample rate.
     */
    fun resampleLinear(iq: FloatArray, inputRateHz: Double, outputRateHz: Double): FloatArray {
        require(iq.size % 2 == 0) { "IQ input must contain I/Q pairs" }
        require(inputRateHz > 0.0 && outputRateHz > 0.0)
        val inputCount = iq.size / 2
        if (inputCount == 0) return FloatArray(0)
        val outputCount = (((inputCount - 1) * outputRateHz / inputRateHz).toInt() + 1).coerceAtLeast(1)
        val result = FloatArray(outputCount * 2)
        for (out in 0 until outputCount) {
            val position = out * inputRateHz / outputRateHz
            val left = position.toInt().coerceIn(0, inputCount - 1)
            val right = (left + 1).coerceAtMost(inputCount - 1)
            val fraction = (position - left).toFloat()
            for (component in 0..1) {
                val a = iq[left * 2 + component]
                val b = iq[right * 2 + component]
                result[out * 2 + component] = a + (b - a) * fraction
            }
        }
        return result
    }

    private const val nineTaps = 9

    /**
     * Stateful RTL-SDR byte-stream conditioner. Preserves FIR history,
     * decimation phase and odd-byte alignment across arbitrary TCP chunks.
     * Default output is 256 kcomplex-samples/s from the 1.024 MS/s RTL stream.
     */
    class StreamingIqConditioner(
        private val decimation: Int = 4,
        sampleRateHz: Double = 1_024_000.0,
        cutoffHz: Double = 60_000.0,
        tapCount: Int =  nineTaps
    ) {
        private val taps = designLowPass(sampleRateHz, cutoffHz, tapCount)
        private val historyI = FloatArray(taps.size)
        private val historyQ = FloatArray(taps.size)
        private var historyPosition = 0
        private var samplePhase = 0
        private var pendingByte: Int? = null

        init { require(decimation >= 1) }

        /** Accepts any byte chunk boundary; returns filtered/decimated I/Q pairs. */
        @Synchronized
        fun process(bytes: ByteArray, length: Int = bytes.size): FloatArray {
            require(length in 0..bytes.size)
            val output = ArrayList<Float>()
            var index = 0
            while (index < length) {
                val iByte: Int
                val qByte: Int
                val pending = pendingByte
                if (pending == null) {
                    if (index + 1 >= length) {
                        pendingByte = bytes[index].toInt() and 0xFF
                        break
                    }
                    iByte = bytes[index].toInt() and 0xFF
                    qByte = bytes[index + 1].toInt() and 0xFF
                    index += 2
                } else {
                    if (index >= length) break
                    iByte = pending
                    qByte = bytes[index].toInt() and 0xFF
                    pendingByte = null
                    index += 1
                }
                historyI[historyPosition] = (iByte - 127.5f) / 127.5f
                historyQ[historyPosition] = (qByte - 127.5f) / 127.5f
                samplePhase++
                if (samplePhase >= decimation) {
                    samplePhase = 0
                    var filteredI = 0.0
                    var filteredQ = 0.0
                    for (tap in taps.indices) {
                        val historyIndex = (historyPosition - tap + taps.size) % taps.size
                        filteredI += historyI[historyIndex] * taps[tap]
                        filteredQ += historyQ[historyIndex] * taps[tap]
                    }
                    output.add(filteredI.toFloat())
                    output.add(filteredQ.toFloat())
                }
                historyPosition = (historyPosition + 1) % taps.size
            }
            return FloatArray(output.size) { output[it] }
        }
    }

}
