# METEOR-M LRPT X-5 — decoder implementation stages

## Scope of this commit

This is the first clean-room decoder-core milestone. It adds tested, dependency-light Kotlin primitives:
- QPSK I/Q component soft-bit polarity helper.
- CCSDS Attached Sync Marker search for `0x1ACFFC1D`.
- CADU extraction for the 1024-byte unit (4-byte ASM + 1020-byte transfer frame).
- CCSDS TM pseudo-noise derandomization of the transfer-frame bytes.

The functions consume decoded bits. They do **not** yet turn the app's RTL-SDR IQ stream into decoded bits.

## Remaining stages before a weather image can be claimed

1. IQ channel filtering and resampling.
2. QPSK/OQPSK carrier and symbol timing recovery at the selected 72 ksym/s or 80 ksym/s mode.
3. Continuous soft-decision rate-1/2, constraint-length-7 Viterbi decoder, including correct polarity and interleaver handling for the active Meteor-M mode.
4. CADU synchronization on Viterbi output and validated frame-length/mode handling.
5. CCSDS Reed-Solomon decoding with the correct dual-basis/interleave parameters.
6. LRPT packet/APID parsing and MSU-MR image segment reconstruction.
7. Save/preview/export decoded image and report sync/frame/RS quality metrics.

## Validation boundary

Unit tests in `LrptCcsdsCoreTest` cover synthetic bitstreams and reversible PN operation. They are not a substitute for recorded off-air IQ fixtures or a successful real satellite pass. Do not label the receiver as decoding images until a real capture yields synchronized frames, acceptable FEC statistics, and a reconstructed image.

## Licensing

This implementation is written independently from protocol descriptions and test vectors. It does not import, copy, link, or bundle SatDump or other GPL decoder source. Keep all future dependencies subject to license review because the app may be commercially distributed.
