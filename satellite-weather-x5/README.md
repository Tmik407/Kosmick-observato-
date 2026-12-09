# SATELLITE WEATHER X-5

Android application prototype for reception of weather images from polar-orbiting satellites.

## Current prototype (0.5.0)
- Czech-language, tablet-friendly Compose interface.
- Detects Airspy HF+ Discovery by USB VID:PID `03EB:800C`.
- Detects RTL-SDR based on Realtek RTL2838U by USB VID:PID `0BDA:2838`.
- Requests Android USB permission and opens the authorized Android USB connection for either recognized device.
- Closes the USB connection on detach or activity stop.
- Meteor-M N2-3 / N2-4 LRPT frequency presets (137.900 and 137.100 MHz).
- Clearly distinguishes USB detection/opening from a functioning RF data stream.

## Current satellite target
The first real reception target is Meteor-M LRPT, not legacy NOAA APT. Frequency presets are starting points and must be checked against current reception information and the satellite's active transmission.

## Hardware and driver status
This version recognizes the USB identifiers for Airspy HF+ Discovery and RTL-SDR (Realtek RTL2838U). It can request Android USB permission and open the Android USB connection. It does **not** yet include either native SDR driver, tune the receiver, stream IQ samples, demodulate LRPT, or decode images. A successful USB connection is not proof of radio reception.

RTL-SDR devices are sold with different tuner/board variants and may use different USB identifiers. This first compatibility step explicitly recognizes the ID observed on the user's tablet: `0BDA:2838`. Other RTL-SDR identifiers are not yet included.

## RTL-SDR Blog V4 Android integration
The known hardware target is RTL-SDR Blog V4 (R828D / RTL2832U), confirmed from the user's hardware photo. The USB ID `0BDA:2838` is detected, but that ID alone does not uniquely identify the V4 board revision. V4 requires a driver with its specific R828D tuner and RF switching changes. See [RTL-SDR Blog V4 Android integration decision](docs/RTL_SDR_BLOG_V4_ANDROID.md).

## Licensing
No third-party native SDR driver or LRPT decoder has been bundled in this change. The RTL-SDR Blog V4-capable driver fork is GPL-2.0; the separate Android SDR Driver app is GPL-2.0-or-later. Before selecting a backend for a commercial distribution, review the license and obtain any required permission. Keep GPL-licensed components out of the commercial app unless distribution is intentionally made license-compliant.

## Build
Open this directory in Android Studio (recent stable version), allow Gradle sync, then run the app on an Android device with USB host support. Connect the SDR using a suitable OTG adapter.

## Development status 0.5.0
- [x] USB identification for Airspy HF+ Discovery and Realtek RTL2838U.
- [x] Android USB permission request for either recognized device.
- [x] Open and safely close the authorized Android USB connection.
- [x] Meteor-M LRPT frequency presets.
- [ ] Integrate license-approved native Airspy and RTL-SDR backends.
- [ ] Live IQ streaming and physical RF verification.
- [ ] Meteor-M LRPT demodulation and image decoding.
- [ ] Satellite pass prediction, automatic capture and image archive.

The current native Airspy JNI library remains a stub. RTL-SDR native support is not implemented. Do not present USB detection as a working receiver.
