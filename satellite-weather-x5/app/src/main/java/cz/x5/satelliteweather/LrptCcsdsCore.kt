package cz.x5.satelliteweather

/**
 * Clean-room CCSDS primitives for the Meteor-M LRPT receive chain.
 *
 * Provides signal-bit helpers and CCSDS frame primitives. RF demodulation,
 * symbol timing/carrier recovery, Reed-Solomon and image reconstruction remain separate stages.
 */
internal object LrptCcsdsCore {
    const val CADU_BYTES = 1024
    const val ASM_BYTES = 4
    const val TRANSFER_FRAME_BYTES = CADU_BYTES - ASM_BYTES
    const val ASM = 0x1ACFFC1DL

    data class Sync(val bitOffset: Int, val bitErrors: Int)
    data class Cadu(val sync: Sync, val transferFrame: ByteArray)

    /**
     * Finds the CCSDS Attached Sync Marker in a decoded 0/1 bit stream.
     * Bits are MSB-first. A caller should continue searching after the end of
     * the previous CADU rather than assume that arbitrary input starts aligned.
     */
    fun findAsm(bits: ByteArray, startAt: Int = 0, maxErrors: Int = 2): Sync? {
        require(maxErrors in 0..32)
        val marker = IntArray(32) { i -> ((ASM ushr (31 - i)) and 1L).toInt() }
        if (bits.size < 32 || startAt < 0) return null
        for (offset in startAt..(bits.size - 32)) {
            var errors = 0
            for (i in 0 until 32) {
                val bit = bits[offset + i].toInt()
                if (bit != 0 && bit != 1) {
                    errors = maxErrors + 1
                    break
                }
                if (bit != marker[i] && ++errors > maxErrors) break
            }
            if (errors <= maxErrors) return Sync(offset, errors)
        }
        return null
    }

    /** Extracts one complete 1024-byte CADU after the 32-bit ASM. */
    fun extractCadu(decodedBits: ByteArray, startAt: Int = 0, maxAsmErrors: Int = 2): Cadu? {
        val sync = findAsm(decodedBits, startAt, maxAsmErrors) ?: return null
        val payloadStart = sync.bitOffset + 32
        val payloadBits = TRANSFER_FRAME_BYTES * 8
        if (decodedBits.size - payloadStart < payloadBits) return null
        val frame = ByteArray(TRANSFER_FRAME_BYTES)
        for (byteIndex in frame.indices) {
            var value = 0
            for (bitIndex in 0 until 8) {
                val bit = decodedBits[payloadStart + byteIndex * 8 + bitIndex].toInt()
                if (bit != 0 && bit != 1) return null
                value = (value shl 1) or bit
            }
            frame[byteIndex] = value.toByte()
        }
        return Cadu(sync, frame)
    }

    /**
     * CCSDS TM derandomizer. Applied to the transfer-frame bytes after ASM;
     * the ASM itself is not randomized. The same operation randomizes data.
     */
    fun derandomize(data: ByteArray): ByteArray {
        val pn = pnSequence(data.size)
        return ByteArray(data.size) { i -> (data[i].toInt() xor pn[i].toInt()).toByte() }
    }

    /**
     * Generates the CCSDS PN sequence using x^8 + x^7 + x^5 + x^3 + 1,
     * all-ones initial state, MSB-first output.
     */
    fun pnSequence(length: Int): ByteArray {
        require(length >= 0)
        var register = 0xFF
        return ByteArray(length) {
            var value = 0
            repeat(8) {
                value = (value shl 1) or ((register ushr 7) and 1)
                val feedback = (register xor (register ushr 2) xor
                    (register ushr 4) xor (register ushr 7)) and 1
                register = ((register shl 1) or feedback) and 0xFF
            }
            value.toByte()
        }
    }

    /**
     * Soft QPSK slicer helper. Each complex symbol produces I then Q bits.
     * Positive component maps to bit 0; negative component maps to bit 1.
     * Values are clipped to [-1,+1] for a later soft-decision Viterbi stage.
     */
    fun qpskSoftBits(iq: FloatArray): FloatArray {
        require(iq.size % 2 == 0) { "IQ input must contain I/Q pairs" }
        val result = FloatArray(iq.size)
        for (i in iq.indices) result[i] = iq[i].coerceIn(-1f, 1f)
        return result
    }


    /**
     * Soft-decision, rate-1/2, constraint-length-7 Viterbi decoder using the
     * conventional CCSDS polynomials 171 and 133 (octal).
     *
     * Input is interleaved coded-bit confidence: positive favors zero,
     * negative favors one. Output is one decoded bit per input pair.
     * If forceZeroTermination is true, traceback starts at state zero.
     *
     * This is a generic convolutional decoder primitive; the correct LRPT
     * symbol mapping, inversion and frame mode must be established against
     * real receiver captures before claiming protocol-level compatibility.
     */
    fun viterbiDecode(
        softBits: FloatArray,
        forceZeroTermination: Boolean = true
    ): ByteArray {
        require(softBits.size % 2 == 0) { "Rate-1/2 input must contain bit pairs" }
        val steps = softBits.size / 2
        if (steps == 0) return ByteArray(0)
        val states = 64
        val negInf = Float.NEGATIVE_INFINITY
        var metrics = FloatArray(states) { negInf }
        metrics[0] = 0f
        val predecessors = Array(steps) { ByteArray(states) }
        val decisions = Array(steps) { ByteArray(states) }
        val polynomials = intArrayOf(0x79, 0x5B) // 171, 133 octal

        fun parity(value: Int): Int = Integer.bitCount(value) and 1

        for (t in 0 until steps) {
            val nextMetrics = FloatArray(states) { negInf }
            for (state in 0 until states) {
                val base = metrics[state]
                if (base == negInf) continue
                for (input in 0..1) {
                    val reg = ((state shl 1) or input) and 0x7F
                    val next = reg and 0x3F
                    val out0 = parity(reg and polynomials[0])
                    val out1 = parity(reg and polynomials[1])
                    val s0 = softBits[t * 2].coerceIn(-1f, 1f)
                    val s1 = softBits[t * 2 + 1].coerceIn(-1f, 1f)
                    val branch = (if (out0 == 0) s0 else -s0) +
                        (if (out1 == 0) s1 else -s1)
                    val candidate = base + branch
                    if (candidate > nextMetrics[next]) {
                        nextMetrics[next] = candidate
                        predecessors[t][next] = state.toByte()
                        decisions[t][next] = input.toByte()
                    }
                }
            }
            metrics = nextMetrics
        }

        var state = if (forceZeroTermination) 0 else
            metrics.indices.maxByOrNull { metrics[it] } ?: 0
        val decoded = ByteArray(steps)
        for (t in steps - 1 downTo 0) {
            decoded[t] = decisions[t][state]
            state = predecessors[t][state].toInt() and 0xFF
        }
        return decoded
    }

    /** Hard decisions for diagnostics/tests only; not a replacement for soft Viterbi. */
    fun hardBits(softBits: FloatArray): ByteArray =
        ByteArray(softBits.size) { i -> if (softBits[i] < 0f) 1 else 0 }
}
