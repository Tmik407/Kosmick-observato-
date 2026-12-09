# SATELLITE WEATHER X-5

Android application prototype for simple reception of weather images from polar-orbiting satellites.

## Current prototype (0.4.0)
- Czech-language, tablet-friendly Compose interface.
- Detects Airspy HF+ Discovery by USB VID:PID `03EB:800C`.
- Requests Android USB permission and opens the authorized Android USB connection.
- Keeps the USB file descriptor alive while the activity is active and closes it on disconnect/stop.
- Meteor-M N2-3 / N2-4 LRPT frequency presets (137.900 and 137.100 MHz).
- Clearly distinguishes USB permission from a functioning RF data stream.

## Current satellite target
The first real reception target is Meteor-M LRPT, not legacy NOAA APT. NOAA-15, NOAA-18 and NOAA-19 were decommissioned in 2025. Meteor-M N2-3 and N2-4 continue to provide LRPT transmissions in the 137 MHz band. The operator can change the active frequency and symbol rate, so presets must be treated as starting points and checked against recent reception reports.

## Important hardware note
Airspy HF+ Discovery covers 64–260 MHz in VHF, including the 137 MHz weather-satellite band. This prototype detects the Airspy HF+ Discovery, requests USB permission and opens the Android USB connection. It does **not** yet initialize the native Airspy driver, stream IQ samples, demodulate LRPT, or decode images. Those require an Android-compatible Airspy USB transport/driver and DSP/decoder implementation. Do not present a detected USB device as a working receiver.

## Build
Open this directory in Android Studio (recent stable version), allow Gradle sync, then run the app on an Android device with USB host support. Connect the SDR using a suitable OTG adapter.

## Development status 0.4.0
- [x] USB device detection and permission request.
- [x] Open the authorized Android USB connection and obtain its file descriptor.
- [x] Close the USB connection on detach or activity stop.
- [x] Buildable JNI/CMake bridge scaffold; USB file descriptor reaches native entry point.
- [ ] Integrate a license-approved Airspy HF+ backend; current native code intentionally returns BACKEND_NOT_BUNDLED.
- [ ] Live IQ streaming and hardware verification.
- [ ] Meteor-M LRPT demodulation and image decoding.
- [ ] Satellite pass prediction, automatic capture and image archive.

The USB descriptor and JNI boundary are implemented in code but still require an Android build and physical verification. The C++ JNI library is only a stub: it does not contain the Airspy driver, does not tune the radio and does not stream IQ. The app must not claim live reception.

The first release targets Meteor-M LRPT. NOAA APT is not a suitable primary target because the NOAA POES satellites have been decommissioned.

## Native integration decision

See [Airspy + Meteor LRPT integration requirements](docs/AIRSPY_METEOR_LRPT_INTEGRATION.md) for the Android USB descriptor lifetime, IQ-to-image processing chain, real-hardware acceptance tests, and GPL licensing considerations that must be resolved before bundling native driver/decoder components.
