# SATELLITE WEATHER X-5

Android application prototype for simple reception of weather images from polar-orbiting satellites.

## Current prototype
- Czech-language, tablet-friendly Compose interface.
- USB host detection: lists devices attached to Android via USB OTG.
- NOAA APT preset frequencies: NOAA 15 (137.620 MHz), NOAA 18 (137.9125 MHz), NOAA 19 (137.100 MHz).
- Clear status that USB detection is not the same as a working SDR data stream.

## Important hardware note
Airspy HF+ Discovery covers the 137 MHz weather-satellite band, but this prototype only detects USB devices. It does **not** yet initialize the Airspy, stream IQ samples, demodulate APT, or decode images. Those require an Android-compatible Airspy USB transport/driver and DSP/decoder implementation. Do not present a detected USB device as a working receiver.

## Build
Open this directory in Android Studio (recent stable version), allow Gradle sync, then run the app on an Android device with USB host support. Connect the SDR using a suitable OTG adapter.

## Planned stages
1. USB device detection and permission flow.
2. Airspy HF+ Discovery transport and IQ streaming.
3. NOAA APT demodulation and image decoding.
4. Satellite pass prediction and automatic capture.
5. Image archive and export to Observatory X-5.

The first release targets NOAA APT. Meteor-M LRPT is a later stage because its digital decoding pipeline is more involved.
