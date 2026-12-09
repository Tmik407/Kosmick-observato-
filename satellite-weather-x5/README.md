# SATELLITE WEATHER X-5

Android application prototype for simple reception of weather images from polar-orbiting satellites.

## Current prototype
- Czech-language, tablet-friendly Compose interface.
- USB host detection: lists devices attached to Android via USB OTG.
- Meteor-M N2-3 / N2-4 LRPT frequency presets (137.900 and 137.100 MHz).
- Clear status that USB detection is not the same as a working SDR data stream.

## Current satellite target
The first real reception target is Meteor-M LRPT, not legacy NOAA APT. NOAA-15, NOAA-18 and NOAA-19 were decommissioned in 2025. Meteor-M N2-3 and N2-4 continue to provide LRPT transmissions in the 137 MHz band. The operator can change the active frequency and symbol rate, so presets must be treated as starting points and checked against recent reception reports.

## Important hardware note
Airspy HF+ Discovery covers 64–260 MHz in VHF, including the 137 MHz weather-satellite band. This prototype only detects USB devices. It does **not** yet initialize the Airspy, stream IQ samples, demodulate LRPT, or decode images. Those require an Android-compatible Airspy USB transport/driver and DSP/decoder implementation. Do not present a detected USB device as a working receiver.

## Build
Open this directory in Android Studio (recent stable version), allow Gradle sync, then run the app on an Android device with USB host support. Connect the SDR using a suitable OTG adapter.

## Planned stages
1. USB device detection and permission flow.
2. Airspy HF+ Discovery transport and IQ streaming.
3. Meteor-M LRPT demodulation (QPSK) and image decoding.
4. Satellite pass prediction and automatic capture.
5. Image archive and export to Observatory X-5.

The first release targets Meteor-M LRPT. NOAA APT is not a suitable primary target because the NOAA POES satellites have been decommissioned.
