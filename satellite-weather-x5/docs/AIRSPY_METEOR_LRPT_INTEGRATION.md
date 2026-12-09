# Airspy HF+ Discovery → Meteor-M LRPT: integration decision

Status: engineering plan for v0.3.0. No live RF reception is claimed yet.

## Confirmed Android USB path

Android exposes an already-authorized device through `UsbManager.openDevice(device)`; the resulting `UsbDeviceConnection.fileDescriptor` must remain valid for the complete native session. On detach or stop, stop the native stream first, then close the connection. Never keep using the descriptor after closing it.

Airspy HF+ Discovery USB identity: VID `03EB`, PID `800C`.

The Airspy HF+ host API provides `airspyhf_open_fd(device, fd)`, specifically useful for Android where the app receives the USB descriptor rather than enumerating USB itself. The app must package a native Android build containing that API. The presence of a Kotlin USB permission dialog alone is not a receiver.

## Signal processing chain

1. Open Airspy HF+ using the granted Android USB file descriptor.
2. Configure a supported device sample rate and tune to the selected Meteor-M LRPT channel.
3. Receive complex IQ sample blocks on a native callback thread.
4. Move blocks through a bounded, non-blocking buffer; count overruns and dropped samples.
5. Apply channel filtering, rate conversion, carrier/timing recovery and QPSK/OQPSK demodulation as required by the selected LRPT mode.
6. Apply differential decoding when required, CCSDS convolutional/Viterbi decoding, frame synchronization/deframing and Reed-Solomon error correction.
7. Reassemble LRPT packets and image segments, then publish image updates to the Android UI and archive.

Do not run DSP on the USB callback thread. Stop streaming and join worker threads before closing the USB connection.

## Decoder and licensing decision

SatDump has a mature Meteor LRPT decoder and Android build work, but its project is GPL-3.0. The upstream Airspy HF+ host library's CMake project declares GPL-2.0-or-later. RFAnalyzer's Android wrapper is also GPL-2.0-or-later. Linking these into a distributed application can impose source-distribution and license obligations on the combined application.

This project may later be sold as a paid Android app. Therefore, do not copy or link these GPL components into the distributable app until the owner explicitly chooses either:
- publish the app under a compatible open-source license and meet all corresponding source/license obligations; or
- obtain separate commercial licensing/permission from the relevant rights holders, if available.

A clean-room implementation from published protocol specifications is another option, but is a substantial DSP/FEC project and must be validated against real off-air IQ recordings.

## Implementation gates

- [x] Android USB host detection and permission request.
- [ ] Open the authorized USB descriptor and retain its lifetime safely.
- [ ] Build/package arm64-v8a native Airspy HF+ transport with a license-approved dependency path.
- [ ] Verify device initialization and IQ streaming on the actual Lenovo tablet/phone.
- [ ] Record raw IQ for offline repeatable testing.
- [ ] Implement or license a Meteor LRPT decoder.
- [ ] Validate lock, frame error rate and image output against known recordings and an actual satellite pass.

## Acceptance criteria for “LIVE RECEIVER”

The app may show LIVE only after the native driver opens the physical receiver, starts IQ streaming, receives non-empty sample blocks and the decoder reports valid synchronized LRPT frames. USB permission granted is not sufficient.
