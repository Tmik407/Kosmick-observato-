# SATELLITE WEATHER X-5

Android application prototype for reception of weather images from polar-orbiting satellites.

## Current prototype (1.2.0)
- Shows next 48-hour Meteor-M N2-3/N2-4 passes over Litvínov using refreshed SGP4 predictions.
- Displays AOS, maximum elevation/time, LOS and azimuth at culmination; supports manual refresh.
- Pass data is generated from current CelesTrak GP TLE by the scheduled GitHub Actions workflow every six hours.
- Detects non-DC spectral peak candidates when the strongest non-center FFT bin is above -90 dBFS and at least 10 dB above the mean of the non-center spectrum bands.
- Stores up to 100 candidate events with timestamp, center frequency, absolute candidate frequency, level and prominence.
- Stores up to 120 spectrum comparison records at approximately 30-second intervals, including RMS, average and maximum spectrum levels.
- Keeps the signal archive locally in Android SharedPreferences; provides share/export as plain text and a clear-archive action.
- Czech-language, tablet-friendly Compose interface.
- Detects Airspy HF+ Discovery by USB VID:PID `03EB:800C`.
- Detects the observed RTL-SDR USB ID `0BDA:2838`; the user's hardware photo identifies the receiver as RTL-SDR Blog V4 (R828D / RTL2832U).
- Uses the external Android SDR Driver app for RTL-SDR V4 USB ownership and driver support.
- Launches the driver's documented `iqsrc://` activity contract and requests a local rtl_tcp stream on `127.0.0.1:1234`.
- Reads the rtl_tcp 12-byte device header, sends standard sample-rate and frequency commands, and counts received interleaved unsigned 8-bit IQ bytes.
- Calculates live IQ diagnostics: RMS and peak levels in relative dBFS, DC offset, clipping percentage, strongest FFT bin offset and a 64-band relative spectrum from a 1024-point complex FFT.
- Offers selectable receive-only presets for Meteor-M LRPT (137.900, 137.100 and 137.9125 MHz) and ISS downlinks (145.800 MHz voice, 145.825 MHz packet/APRS, 437.550 MHz occasional SSTV, 437.800 MHz FM repeater).
- Labels NOAA-15/18/19 APT as retired; they are not offered as active weather-image sources.
- Parses decimal MHz frequencies accurately, including 4-decimal presets such as 137.9125 MHz.
- Presets only tune the receiver; they do not prove a satellite is transmitting or decode LRPT, voice, packet or SSTV.
- Keeps the Airspy USB identification path separate.

## RTL-SDR Blog V4 Android path
Install **SDR Driver** (package `marto.rtl_tcp_andro`) from [Google Play](https://play.google.com/store/apps/details?id=marto.rtl_tcp_andro) or [F-Droid](https://f-droid.org/packages/marto.rtl_tcp_andro/). The app's documented integration uses an `ACTION_VIEW` intent with an `iqsrc://` URI, returns `RESULT_OK` when the receiver is opened, then exposes an rtl_tcp-compatible TCP stream on the requested localhost port. X-5 uses this public integration contract and does not bundle the driver's GPL implementation.

When the user taps **SPUSTIT RTL-SDR BLOG V4 OVLADAČ**, X-5 asks the external driver to open the receiver at the currently selected frequency, using a 1.024 MS/s sample rate. After the driver returns success, X-5 connects to localhost port 1234, reads the rtl_tcp device header, sends the standard frequency and sample-rate commands, and counts IQ bytes. If the driver is absent, X-5 reports that it must be installed.

The driver must be closed by X-5 before opening the same USB device directly. Therefore the RTL-SDR scan path does not hold a competing Android USB connection; the external driver owns the V4 USB device.

## Satellite receive presets (1.2.0)
The menu includes Meteor-M LRPT and receive-only ISS downlink frequencies. Frequencies are starting points; actual activity and mode must be checked against current satellite status. NOAA-15/18/19 APT services are retired and are not listed as active.
The ISS downlink presets are receive-only. Do not transmit on them. X-5 currently provides tuning and IQ diagnostics only; demodulation/decoding for these modes is not implemented.

## Important limits
A successful external-driver result and TCP connection prove that the driver opened the device and the local IQ transport connected. A growing byte count confirms data is arriving over TCP, but does not by itself prove a valid antenna signal, correct tuning, usable IQ samples, successful demodulation, or decoded satellite images.

The IQ diagnostics are raw-stream measurements, not calibrated dBm or proof of a valid satellite signal. The spectrum is a coarse 64-band view derived from a 1024-point FFT, shown on a fixed -100 to 0 dBFS scale across the configured 1.024 MS/s span (±512 kHz). Five frequency labels mark the center and quarter-span positions. The strongest 64-band bucket is highlighted. This supports visual comparison between captures but is not a calibrated RF power measurement.

This version does **not** yet implement IQ filtering, carrier/symbol synchronization, LRPT demodulation, error correction, or image reconstruction. Those are the next DSP/decoder stages. The user has demonstrated live IQ data on the tablet with RTL-SDR Blog V4. The spectral candidate logger is heuristic only and has not been validated as a signal classifier.

The RTL-SDR Blog V4 requires V4-capable driver support for its R828D tuner and RF switching. See the [RTL-SDR Blog V4 guide](https://www.rtl-sdr.com/v4/).

## Licensing
The external SDR Driver app is GPL-2.0-or-later. X-5 launches its documented public intent/TCP interface and does not copy, link, or bundle its GPL source. Re-check the driver's terms and interface before commercial distribution. See [RTL-SDR Blog V4 Android integration decision](docs/RTL_SDR_BLOG_V4_ANDROID.md).

## Build
Open this directory in Android Studio (recent stable version), allow Gradle sync, then run the app on an Android device with USB host support and local networking permission. Connect the SDR using a suitable OTG adapter.

## Development status 1.1.0
- [x] Record non-DC spectral peak candidates with timestamp and frequency using a prominence threshold.
- [x] Persist a rolling local archive of candidate events and spectrum comparison records.
- [x] Share/export the local archive as text and clear it from the app.
- [x] USB identification for Airspy HF+ Discovery and the observed RTL-SDR ID.
- [x] Android USB handling retained for Airspy.
- [x] External SDR Driver launch for RTL-SDR V4 using the documented `iqsrc://` intent contract.
- [x] Local rtl_tcp connection, device-header read, standard sample-rate/frequency commands and IQ byte counter.
- [ ] Verify driver hand-off and live IQ byte flow on the user's tablet with the physical V4 dongle.
- [x] Add live IQ RMS/peak, DC offset, clipping and coarse FFT spectrum diagnostics.
- [x] Add fixed dBFS display scale, frequency-axis labels and strongest-band highlight.
- [x] Separate the center/DC bin from RF peak search; display average/maximum spectrum and rolling 60-second RMS history.
- [x] Fix DC-spur threshold by comparing the center FFT bin against the mean of the other 63 bands (warning threshold >10 dB).
- [ ] Add IQ buffering/backpressure and robust stream-quality checks.
- [ ] Implement Meteor-M LRPT demodulation, synchronization, error correction and image decoding.
- [ ] Verify decoded satellite images with a suitable antenna and a real satellite pass.

The native Airspy JNI library remains a stub. Do not present USB detection or a TCP byte counter as a decoded satellite receiver.
