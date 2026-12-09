package cz.x5.satelliteweather

/**
 * Clean-room CCSDS primitives for the Meteor-M LRPT receive chain.
 *
 * Input to this class is post-demodulator/post-Viterbi decoded bits. It does
 * not claim to demodulate RF IQ or perform Viterbi/RS/image decoding yet.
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
        for (i in iq.indices) result[i] = (-iq[i]).coerceIn(-1f, 1f)
        return result
    }

    /** Hard decisions for diagnostics/tests only; not a replacement for soft Viterbi. */
    fun hardBits(softBits: FloatArray): ByteArray =
        ByteArray(softBits.size) { i -> if (softBits[i] < 0f) 1 else 0 }
}
