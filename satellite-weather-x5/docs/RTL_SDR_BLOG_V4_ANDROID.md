# RTL-SDR Blog V4 Android integration

## Confirmed target hardware
The user's photographed receiver is marked RTL-SDR Blog V4, with RTL2832U, R828D, TCXO and Bias-T. The tablet reported USB VID:PID `0BDA:2838`. The app recognizes this observed USB ID. The USB ID alone does not uniquely prove the V4 board revision; the V4 identification comes from the user's photo.

## Driver selection
RTL-SDR Blog states that V4 requires updated driver support because of its circuit changes and R828D tuner behavior. The official Android path is the external **SDR Driver** app. The V4 guide states that the Android SDR Driver app supports the Blog V4. The app is available at:
- [Google Play – SDR Driver](https://play.google.com/store/apps/details?id=marto.rtl_tcp_andro)
- [F-Droid – Rtl-sdr driver](https://f-droid.org/packages/marto.rtl_tcp_andro/)

The external driver is GPL-2.0-or-later. X-5 does not bundle or link its source code. Instead, X-5 uses the documented public Android intent and rtl_tcp-compatible TCP interface.

## Implemented X-5 integration (0.6.0)
1. User selects a Meteor-M preset.
2. User taps **SPUSTIT RTL-SDR BLOG V4 OVLADAČ**.
3. X-5 launches `ACTION_VIEW` with `iqsrc://-a 127.0.0.1 -p 1234 -s 1024000`.
4. The external driver takes ownership of the USB device and requests Android USB permission if needed.
5. On `RESULT_OK`, X-5 connects to `127.0.0.1:1234`.
6. X-5 reads the 12-byte rtl_tcp device header, sends standard rtl_tcp sample-rate and frequency commands, and reads incoming IQ bytes.
7. The UI reports the cumulative number of bytes received.

The RTL-SDR direct USB path in X-5 intentionally does not open a competing UsbDeviceConnection. The external driver must own the USB receiver.

## Protocol details
The integration follows the driver's published README: use an `iqsrc://` URI with rtl_tcp-compatible arguments; check the activity result; after `RESULT_OK`, connect to the requested localhost port. The stream consists of interleaved unsigned 8-bit I and Q samples. The standard rtl_tcp command byte and 32-bit big-endian parameter are used for sample rate (command 0x02) and center frequency (command 0x01).

## Current limitations and test plan
- [x] Identify the user's observed USB ID.
- [x] Launch the external V4-capable Android driver using its documented intent.
- [x] Connect to the local rtl_tcp endpoint after a successful driver result.
- [x] Send frequency and sample-rate settings.
- [x] Count bytes from the IQ stream.
- [ ] Verify on the user's tablet that the driver launches, receives USB permission and opens the actual V4 device.
- [ ] Confirm continuous IQ byte flow and sensible signal statistics with an antenna connected.
- [ ] Add robust driver disconnect/reconnect and lifecycle handling.
- [ ] Implement Meteor-M LRPT demodulation, synchronization, error correction and image reconstruction.

A TCP byte counter is not proof of valid RF reception. No physical reception or LRPT decoding has been verified yet.

## Licensing
The external driver is GPL-2.0-or-later. This integration invokes its documented public Android intent/TCP interface and does not bundle the GPL driver code. Re-check applicable terms and interface compatibility before commercial release.
