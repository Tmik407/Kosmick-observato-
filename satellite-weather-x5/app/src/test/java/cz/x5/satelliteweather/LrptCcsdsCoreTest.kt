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

    private fun convolutionallyEncode(input: ByteArray, tailBits: Int = 0): FloatArray {
        var state = 0
        val output = FloatArray((input.size + tailBits) * 2)
        val polynomials = intArrayOf(0x79, 0x5B)
        fun parity(value: Int) = Integer.bitCount(value) and 1
        for (index in 0 until input.size + tailBits) {
            val bit = if (index < input.size) input[index].toInt() else 0
            val reg = ((state shl 1) or bit) and 0x7F
            output[index * 2] = if (parity(reg and polynomials[0]) == 0) 1f else -1f
            output[index * 2 + 1] = if (parity(reg and polynomials[1]) == 0) 1f else -1f
            state = reg and 0x3F
        }
        return output
    }

    @Test fun viterbiDecodesKnownSequenceWithZeroTermination() {
        val message = byteArrayOf(1, 0, 1, 1, 0, 0, 1, 0, 1, 0, 1, 1)
        val coded = convolutionallyEncode(message, tailBits = 6)
        val decoded = LrptCcsdsCore.viterbiDecode(coded, forceZeroTermination = true)
        assertArrayEquals(message + ByteArray(6), decoded)
    }

    @Test fun viterbiDecodesUnterminatedSequenceFromBestFinalState() {
        val message = byteArrayOf(1, 1, 0, 1, 0, 0, 1, 1, 1, 0, 1)
        val coded = convolutionallyEncode(message)
        val decoded = LrptCcsdsCore.viterbiDecode(coded, forceZeroTermination = false)
        assertArrayEquals(message, decoded)
    }

    @Test fun viterbiCorrectsLowConfidenceBitErrors() {
        val message = byteArrayOf(1, 0, 1, 1, 1, 0, 0, 1, 0, 1)
        val coded = convolutionallyEncode(message, tailBits = 6)
        coded[5] = -coded[5] * 0.08f
        coded[12] = -coded[12] * 0.12f
        val decoded = LrptCcsdsCore.viterbiDecode(coded, forceZeroTermination = true)
        assertArrayEquals(message + ByteArray(6), decoded)
    }


    @Test fun rtlUnsignedIqConversionCentersZeroAtMidpoint() {
        val converted = LrptDsp.unsigned8IqToFloat(byteArrayOf(0, 127, 128.toByte(), 255.toByte()))
        assertEquals(-1f, converted[0], 0.0001f)
        assertEquals(1f / 255f, converted[2], 0.0001f)
        assertEquals(1f, converted[3], 0.0001f)
    }

    @Test fun lowPassFirHasUnityDcGainAndSymmetricTaps() {
        val taps = LrptDsp.designLowPass(1_024_000.0, 100_000.0, 9)
        assertEquals(1f, taps.sum(), 0.0001f)
        for (i in taps.indices) assertEquals(taps[i], taps[taps.lastIndex - i], 0.000001f)
    }

    @Test fun complexFirPreservesConstantIqAwayFromEdges() {
        val taps = LrptDsp.designLowPass(1_024_000.0, 100_000.0, 9)
        val input = FloatArray(200 * 2)
        for (i in 0 until 200) { input[2 * i] = 0.25f; input[2 * i + 1] = -0.5f }
        val filtered = LrptDsp.filterComplex(input, taps)
        for (i in 10 until 190) {
            assertEquals(0.25f, filtered[2 * i], 0.0001f)
            assertEquals(-0.5f, filtered[2 * i + 1], 0.0001f)
        }
    }

    @Test fun linearResamplerPreservesEndpointsAndComplexPairing() {
        val input = floatArrayOf(0f, 1f, 2f, 3f, 4f, 5f, 6f, 7f)
        val output = LrptDsp.resampleLinear(input, 4.0, 2.0)
        assertEquals(7, output.size / 2)
        assertEquals(0f, output[0], 0.0001f)
        assertEquals(1f, output[1], 0.0001f)
        assertEquals(6f, output[6], 0.0001f)
        assertEquals(7f, output[7], 0.0001f)
    }


    @Test fun streamingConditionerIsInvariantToTcpChunkBoundaries() {
        val input = ByteArray(4096) { ((it * 37 + 11) and 0xFF).toByte() }
        val whole = LrptDsp.StreamingIqConditioner().process(input)
        val chunkedConditioner = LrptDsp.StreamingIqConditioner()
        val pieces = ArrayList<Float>()
        var offset = 0
        val sizes = intArrayOf(1, 17, 128, 3, 511, 64, 1024, 7, 2341)
        var part = 0
        while (offset < input.size) {
            val count = minOf(sizes[part % sizes.size], input.size - offset)
            val chunk = input.copyOfRange(offset, offset + count)
            pieces.addAll(chunkedConditioner.process(chunk).toList())
            offset += count
            part++
        }
        assertEquals(whole.size, pieces.size)
        for (i in whole.indices) assertEquals(whole[i], pieces[i], 0.000001f)
    }

    @Test fun streamingConditionerCarriesOddByteAcrossChunks() {
        val input = byteArrayOf(0, 127, 128.toByte(), 255.toByte(), 10, 20, 30, 40)
        val single = LrptDsp.StreamingIqConditioner(decimation = 1).process(input)
        val split = LrptDsp.StreamingIqConditioner(decimation = 1)
        val first = split.process(input.copyOfRange(0, 3))
        val second = split.process(input.copyOfRange(3, input.size))
        assertEquals(single.size, first.size + second.size)
        val joined = first + second
        for (i in single.indices) assertEquals(single[i], joined[i], 0.000001f)
    }

}
