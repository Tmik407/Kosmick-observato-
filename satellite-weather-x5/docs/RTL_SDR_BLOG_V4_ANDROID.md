# RTL-SDR Blog V4 Android integration decision

## Confirmed target hardware

The user's photographed receiver is marked RTL-SDR Blog V4, with RTL2832U, R828D, TCXO and Bias-T. The tablet reported USB VID:PID `0BDA:2838`. The app currently recognizes this USB ID and opens the Android USB device connection.

The USB ID alone is not a unique proof of the V4 board revision. The V4 model identification comes from the user's photograph; the app's runtime message should be understood as the configured target model, not as electronic verification of the tuner revision.

## V4-specific driver requirement

RTL-SDR Blog documents that V4 requires updated driver support. Its R828D implementation needs V4-specific tuner/local-oscillator and RF input switching behavior. A generic older RTL-SDR backend may open the USB device but tune incorrectly or produce unusable samples.

The RTL-SDR Blog minimal driver fork describes the V4-specific changes and is GPL-2.0. The broader rtl-sdr-blog driver fork is also GPL-2.0.

## Android integration options

1. **Bundled native backend:** build an Android-compatible backend based on the V4-capable driver and libusb/Android USB transport. This is technically direct but GPL-2.0 obligations must be resolved before bundling it into the planned commercial X-5 app. Do not copy or link the GPL driver into the app without an explicit licensing decision.
2. **External Android driver:** RTL-SDR Blog documents Android support through the separate SDR Driver app, which supports the Blog V4 and exposes an RTL-TCP/IQ source workflow. The app itself is GPL-2.0-or-later. X-5 would need an explicit, tested integration to consume the external driver's IQ stream; merely installing the driver does not make X-5 receive data.
3. **Separate open-source edition:** if the project owner chooses to distribute a GPL-compliant edition, a bundled GPL backend can be evaluated under that distribution model. This is a product/licensing decision, not assumed by this change.

## Current implementation status

- [x] Detect USB ID `0BDA:2838`.
- [x] Request Android USB permission and open the USB connection.
- [x] Label the known target as RTL-SDR Blog V4 in the UI, based on the user's hardware photo.
- [ ] Integrate a V4-capable Android RTL-SDR backend.
- [ ] Tune 137.900 / 137.100 MHz and verify stable IQ capture.
- [ ] Implement Meteor-M LRPT demodulation and image decoding.
- [ ] Verify reception with the actual V4 dongle and suitable antenna.

**Important:** USB detection/opening is not RF reception. No IQ stream, tuning, LRPT demodulation or image decoding is active in the current app.
