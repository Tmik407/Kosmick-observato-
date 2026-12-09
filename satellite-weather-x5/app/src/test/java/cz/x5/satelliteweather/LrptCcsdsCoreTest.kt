package cz.x5.satelliteweather

import org.junit.Assert.*
import org.junit.Test

class LrptCcsdsCoreTest {
    private fun bitsOf(bytes: ByteArray): ByteArray =
        ByteArray(bytes.size * 8) { i ->
            ((bytes[i / 8].toInt() ushr (7 - (i % 8))) and 1).toByte()
        }

    @Test fun findsAsmAtOffsetAndAllowsLimitedErrors() {
        val frame = ByteArray(16) { (it * 13).toByte() }
        val stream = ByteArray(7) + bitsOf(byteArrayOf(0x1A, 0xCF.toByte(), 0xFC.toByte(), 0x1D)) + bitsOf(frame)
        val sync = LrptCcsdsCore.findAsm(stream)
        assertNotNull(sync)
        assertEquals(7, sync!!.bitOffset)
        assertEquals(0, sync.bitErrors)
        stream[7 + 4] = (stream[7 + 4].toInt() xor 1).toByte()
        val damaged = LrptCcsdsCore.findAsm(stream, maxErrors = 1)
        assertNotNull(damaged)
        assertEquals(1, damaged!!.bitErrors)
    }

    @Test fun extractsFullCaduPayloadAfterAsm() {
        val payload = ByteArray(LrptCcsdsCore.TRANSFER_FRAME_BYTES) { (it * 31).toByte() }
        val marker = byteArrayOf(0x1A, 0xCF.toByte(), 0xFC.toByte(), 0x1D)
        val bits = bitsOf(marker + payload)
        val cadu = LrptCcsdsCore.extractCadu(bits)
        assertNotNull(cadu)
        assertArrayEquals(payload, cadu!!.transferFrame)
    }

    @Test fun derandomizerIsReversible() {
        val input = ByteArray(1020) { (it * 17 + 3).toByte() }
        assertArrayEquals(input, LrptCcsdsCore.derandomize(LrptCcsdsCore.derandomize(input)))
    }

    @Test fun qpskSlicerKeepsIThenQPolarity() {
        val soft = LrptCcsdsCore.qpskSoftBits(floatArrayOf(0.8f, -0.7f, -0.2f, 0.3f))
        assertArrayEquals(floatArrayOf(0.8f, -0.7f, -0.2f, 0.3f), soft, 0.0001f)
        assertArrayEquals(byteArrayOf(0, 1, 1, 0), LrptCcsdsCore.hardBits(soft))
    }
}
