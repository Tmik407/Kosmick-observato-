package cz.x5.satelliteweather

import android.app.PendingIntent
import android.content.ActivityNotFoundException
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.hardware.usb.UsbDevice
import android.hardware.usb.UsbDeviceConnection
import android.hardware.usb.UsbManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import java.net.InetSocketAddress
import java.net.Socket
import java.util.concurrent.atomic.AtomicBoolean
import org.json.JSONArray
import org.json.JSONObject

private const val USB_PERMISSION_ACTION = "cz.x5.satelliteweather.USB_PERMISSION"
private const val AIRSPY_HF_VENDOR_ID = 0x03EB
private const val AIRSPY_HF_PRODUCT_ID = 0x800C
private const val REALTEK_VENDOR_ID = 0x0BDA
private const val RTL2838_PRODUCT_ID = 0x2838
private const val RTL_TCP_HOST = "127.0.0.1"
private const val RTL_TCP_PORT = 1234
private const val RTL_SAMPLE_RATE = 1_024_000

private enum class SdrType(val displayName: String) {
    AIRSPY("Airspy HF+ Discovery"),
    RTL_SDR("RTL-SDR Blog V4 (R828D / RTL2832U)")
}

private data class SatellitePass(val satellite: String, val aosLocal: String, val maxLocal: String, val losLocal: String, val maxElevationDeg: Double, val azimuthAtMaxDeg: Double)

private data class IqMetrics(
    val bytesReceived: Long = 0L,
    val rmsDbfs: Double = -120.0,
    val peakDbfs: Double = -120.0,
    val dcOffset: Double = 0.0,
    val clippingPercent: Double = 0.0,
    val peakOffsetHz: Double = 0.0,
    val strongestNonDcDbfs: Double = -120.0,
    val peakProminenceDb: Double = 0.0,
    val peakBand: Int = 32,
    val dcBinDbfs: Double = -120.0,
    val dcSpikeDetected: Boolean = false,
    val dcToBackgroundDb: Double = 0.0,
    val averageNonDcSpectrumDbfs: Double = -120.0,
    val averageSpectrumDbfs: Double = -120.0,
    val maximumSpectrumDbfs: Double = -120.0,
    val spectrum: List<Float> = List(64) { -100f },
    val rmsHistory: List<Float> = emptyList(),
    val updatedAt: Long = 0L
)


private data class PeakEvent(val timestamp: Long, val centerFrequencyHz: Long, val offsetHz: Long, val levelDbfs: Double, val prominenceDb: Double) {
    val absoluteFrequencyHz: Long get() = centerFrequencyHz + offsetHz
}
private data class SpectrumRecord(val timestamp: Long, val centerFrequencyHz: Long, val rmsDbfs: Double, val averageDbfs: Double, val maximumDbfs: Double, val peakFrequencyHz: Long, val peakLevelDbfs: Double)

private data class SatellitePreset(val name: String, val frequency: String, val note: String) {
    val frequencyHz: Long
        get() = ((frequency.substringBefore(" ").toDoubleOrNull() ?: 137.900) * 1_000_000.0).toLong()
}

class MainActivity : ComponentActivity() {
    private val usbStatus = mutableStateOf("Připoj SDR přijímač přes USB OTG.")

    private val iqMetrics = mutableStateOf(IqMetrics())
    private val satellitePasses = mutableStateOf<List<SatellitePass>>(emptyList())
    private val passStatus = mutableStateOf("Načítám předpověď průletů…")
    private val peakEvents = mutableStateOf<List<PeakEvent>>(emptyList())
    private val spectrumRecords = mutableStateOf<List<SpectrumRecord>>(emptyList())
    private val archivePrefs by lazy { getSharedPreferences("x5_signal_archive", MODE_PRIVATE) }
    @Volatile private var lastPeakLoggedAt = 0L
    @Volatile private var lastPeakLoggedFrequencyHz = Long.MIN_VALUE
    @Volatile private var lastSpectrumRecordAt = 0L
    private val usbManager by lazy { getSystemService(USB_SERVICE) as UsbManager }
    private var usbConnection: UsbDeviceConnection? = null
    private var connectedDeviceName: String? = null
    private var rtlSocket: Socket? = null
    private val rtlStreaming = AtomicBoolean(false)

    private val rtlDriverLauncher = registerForActivityResult(ActivityResultContracts.StartActivityForResult()) { result ->
        if (result.resultCode == RESULT_OK) {
            rtlSupportedTcpCommands = result.data?.getIntArrayExtra("supportedTcpCommands")?.toSet()
            startRtlTcpStream()
        } else {
            val detail = result.data?.getStringExtra("detailed_exception_message")
            usbStatus.value = "RTL-SDR ovladač se nespustil.${detail?.let { " $it" } ?: " Zkontroluj USB povolení a připojení přijímače."}"
        }
    }

    private val usbReceiver = object : BroadcastReceiver() {
        override fun onReceive(context: Context, intent: Intent) {
            when (intent.action) {
                USB_PERMISSION_ACTION -> {
                    val granted = intent.getBooleanExtra(UsbManager.EXTRA_PERMISSION_GRANTED, false)
                    val device = intent.usbDeviceExtra()
                    if (device == null) {
                        usbStatus.value = "USB zařízení se odpojilo."
                    } else if (granted) {
                        openAuthorizedSdr(device)
                    } else {
                        usbStatus.value = "Přístup k USB nebyl povolen."
                    }
                }
                UsbManager.ACTION_USB_DEVICE_DETACHED -> {
                    val device = intent.usbDeviceExtra()
                    if (device != null && device.deviceName == connectedDeviceName) {
                        closeUsbConnection()
                        usbStatus.value = "SDR přijímač byl odpojen. Připoj jej znovu."
                    } else if (device != null && device.vendorId == REALTEK_VENDOR_ID && device.productId == RTL2838_PRODUCT_ID) {
                        stopRtlTcpStream()
                        usbStatus.value = "RTL-SDR Blog V4 byl odpojen."
                    }
                }
            }
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        loadSignalArchive()
        refreshSatellitePasses()
        setContent {
            SatelliteWeatherScreen(
                usbStatus.value, iqMetrics.value,
                onScanUsb = { scanAndRequestUsb() },
                onStartRtlDriver = { frequencyHz -> launchRtlDriver(frequencyHz) },
                peakEvents = peakEvents.value,
                spectrumRecords = spectrumRecords.value,
                onClearArchive = { clearSignalArchive() },
                onShareArchive = { shareSignalArchive() },
                satellitePasses = satellitePasses.value,
                passStatus = passStatus.value,
                onRefreshPasses = { refreshSatellitePasses() }
            )
        }
    }

    override fun onStart() {
        super.onStart()
        val filter = IntentFilter().apply {
            addAction(USB_PERMISSION_ACTION)
            addAction(UsbManager.ACTION_USB_DEVICE_DETACHED)
        }
        if (Build.VERSION.SDK_INT >= 33) {
            registerReceiver(usbReceiver, filter, Context.RECEIVER_NOT_EXPORTED)
        } else {
            @Suppress("DEPRECATION")
            registerReceiver(usbReceiver, filter)
        }
    }

    override fun onStop() {
        runCatching { unregisterReceiver(usbReceiver) }
        closeUsbConnection()
        stopRtlTcpStream()
        super.onStop()
    }

    private fun sdrType(device: UsbDevice): SdrType? = when {
        device.vendorId == AIRSPY_HF_VENDOR_ID && device.productId == AIRSPY_HF_PRODUCT_ID -> SdrType.AIRSPY
        device.vendorId == REALTEK_VENDOR_ID && device.productId == RTL2838_PRODUCT_ID -> SdrType.RTL_SDR
        else -> null
    }

    private fun scanAndRequestUsb() {
        val devices = usbManager.deviceList.values
        if (devices.isEmpty()) {
            usbStatus.value = "Nebylo nalezeno žádné USB zařízení. Zkontroluj OTG adaptér a napájení."
            return
        }

        val supported = devices.firstOrNull { sdrType(it) != null }
        if (supported == null) {
            val listing = devices.joinToString { "VID ${it.vendorId.toString(16).uppercase()} / PID ${it.productId.toString(16).uppercase()}" }
            usbStatus.value = "USB zařízení nalezena, ale podporovaný SDR přijímač nebyl rozpoznán: $listing"
            return
        }

        val type = sdrType(supported)!!
        if (type == SdrType.RTL_SDR) {
            closeUsbConnection()
            usbStatus.value = "RTL-SDR Blog V4 nalezen (VID 0BDA / PID 2838). Připojení a USB oprávnění převezme aplikace SDR Driver."
            return
        }

        if (usbManager.hasPermission(supported)) {
            openAuthorizedSdr(supported)
        } else {
            val permissionIntent = PendingIntent.getBroadcast(
                this, 0, Intent(USB_PERMISSION_ACTION).setPackage(packageName),
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
            )
            usbStatus.value = "${type.displayName} nalezen. Čekám na povolení přístupu k USB."
            usbManager.requestPermission(supported, permissionIntent)
        }
    }

    private fun launchRtlDriver(frequencyHz: Long) {        stopRtlTcpStream()
        closeUsbConnection()
        val uri = Uri.parse("iqsrc://-a $RTL_TCP_HOST -p $RTL_TCP_PORT -s $RTL_SAMPLE_RATE")
        val intent = Intent(Intent.ACTION_VIEW).setData(uri)
        try {
            usbStatus.value = "Spouštím SDR Driver pro RTL-SDR Blog V4. Potvrď USB přístup, pokud se Android zeptá."
            pendingRtlFrequencyHz = frequencyHz
            rtlDriverLauncher.launch(intent)
        } catch (_: ActivityNotFoundException) {
            usbStatus.value = "Aplikace SDR Driver není nainstalována. Nainstaluj ji z Google Play nebo F-Droid a potom se vrať sem."
        } catch (error: Exception) {
            usbStatus.value = "SDR Driver nelze spustit: ${error.message ?: "neznámá chyba"}"
        }
    }

    @Volatile private var pendingRtlFrequencyHz: Long = 137_900_000L

    @Volatile private var rtlSupportedTcpCommands: Set<Int>? = null
    private val rmsHistory = java.util.ArrayDeque<Float>()

    private fun startRtlTcpStream() {
        stopRtlTcpStream()
        iqMetrics.value = IqMetrics()
        synchronized(rmsHistory) { rmsHistory.clear() }
        lastPeakLoggedAt = 0L
        lastPeakLoggedFrequencyHz = Long.MIN_VALUE
        lastSpectrumRecordAt = 0L
        rtlStreaming.set(true)
        usbStatus.value = "Ovladač potvrdil otevření přijímače. Připojuji IQ stream přes místní TCP…"
        Thread {
            try {
                val socket = Socket()
                rtlSocket = socket
                socket.connect(InetSocketAddress(RTL_TCP_HOST, RTL_TCP_PORT), 8_000)
                socket.soTimeout = 12_000
                val input = socket.getInputStream()
                val output = socket.getOutputStream()

                val header = ByteArray(12)
                var headerRead = 0
                while (headerRead < header.size && rtlStreaming.get()) {
                    val count = input.read(header, headerRead, header.size - headerRead)
                    if (count < 0) throw IllegalStateException("Ovladač ukončil spojení před hlavičkou IQ streamu.")
                    headerRead += count
                }
                if (!rtlStreaming.get()) return@Thread

                val supported = rtlSupportedTcpCommands
                if (supported == null || 0x02 in supported) sendRtlCommand(output, 0x02, RTL_SAMPLE_RATE.toLong())
                if (supported == null || 0x01 in supported) sendRtlCommand(output, 0x01, pendingRtlFrequencyHz)
                if (supported != null && (0x01 !in supported || 0x02 !in supported)) {
                    throw IllegalStateException("Ovladač nepodporuje příkaz pro frekvenci nebo vzorkovací frekvenci.")
                }
                runOnUiThread {
                    usbStatus.value = "RTL-SDR Blog V4: TCP/IQ stream navázán. Ladění ${pendingRtlFrequencyHz / 1_000_000.0} MHz, vzorkování 1,024 MS/s. Ověřuji tok dat…"
                }

                val buffer = ByteArray(64 * 1024)
                val lrptConditioner = LrptDsp.StreamingIqConditioner()
                var conditionedSamples = 0L
                var totalBytes = 0L
                var lastReport = System.currentTimeMillis()
                while (rtlStreaming.get()) {
                    val count = input.read(buffer)
                    if (count < 0) throw IllegalStateException("IQ stream byl ukončen.")
                    if (count == 0) continue
                    totalBytes += count
                    val conditionedIq = lrptConditioner.process(buffer, count)
                    conditionedSamples += conditionedIq.size / 2
                    val metrics = calculateIqMetrics(buffer, count, totalBytes)
                    val now = System.currentTimeMillis()
                    if (now - lastReport >= 1_000) {
                        val history = synchronized(rmsHistory) {
                            rmsHistory.addLast(metrics.rmsDbfs.toFloat())
                            while (rmsHistory.size > 60) rmsHistory.removeFirst()
                            rmsHistory.toList()
                        }
                        val displayedMetrics = metrics.copy(rmsHistory = history)
                        runOnUiThread {
                            if (rtlStreaming.get()) {
                                recordSignalObservations(displayedMetrics, pendingRtlFrequencyHz, now)
                                iqMetrics.value = displayedMetrics
                                usbStatus.value = "RTL-SDR Blog V4: IQ stream běží. ${totalBytes / 1_000_000} MB přijato; ${pendingRtlFrequencyHz / 1_000_000.0} MHz. LRPT filtr: 60 kHz, výstup 256 kS/s; zpracováno ${conditionedSamples / 1_000} k komplexních vzorků. Demodulace a dekódování rámců jsou další etapa."
                            }
                        }
                        lastReport = now
                    }
                }
            } catch (error: Exception) {
                if (rtlStreaming.get()) {
                    runOnUiThread {
                        usbStatus.value = "RTL-SDR ovladač byl spuštěn, ale IQ stream se nepodařilo udržet: ${error.message ?: "chyba TCP"}"
                    }
                }
            } finally {
                rtlStreaming.set(false)
                runCatching { rtlSocket?.close() }
                rtlSocket = null
            }
        }.apply { name = "X5-RTL-TCP"; isDaemon = true }.start()
    }



    private fun refreshSatellitePasses() {
        passStatus.value = "Aktualizuji předpověď průletů pro Litvínov…"
        Thread {
            var lastError: Exception? = null
            var loadedRoot: JSONObject? = null
            val dataUrls = listOf(
                "https://raw.githubusercontent.com/Tmik407/Kosmick-observato-/main/satellite-weather-x5/data/meteor-passes.json",
                "https://raw.githubusercontent.com/Tmik407/Kosmick-observato-/feature/satellite-weather-x5-lrpt-core/satellite-weather-x5/data/meteor-passes.json"
            )
            for (address in dataUrls) {
                var connection: java.net.HttpURLConnection? = null
                try {
                    connection = (java.net.URL(address).openConnection() as java.net.HttpURLConnection).apply {
                        connectTimeout = 12_000
                        readTimeout = 12_000
                        requestMethod = "GET"
                        setRequestProperty("Cache-Control", "no-cache")
                    }
                    val statusCode = connection.responseCode
                    if (statusCode !in 200..299) {
                        throw java.io.IOException("HTTP $statusCode")
                    }
                    val body = connection.inputStream.bufferedReader().use { it.readText() }
                    loadedRoot = JSONObject(body)
                    break
                } catch (error: Exception) {
                    lastError = error
                } finally {
                    connection?.disconnect()
                }
            }
            val root = loadedRoot
            if (root == null) {
                runOnUiThread {
                    passStatus.value = "Předpověď není dostupná ze zdrojů GitHub. (${lastError?.message ?: "síťová chyba"})"
                }
                return@Thread
            }
            val arr = root.optJSONArray("passes") ?: JSONArray()
            val parsed = (0 until arr.length()).mapNotNull { i ->
                runCatching {
                    val p = arr.getJSONObject(i)
                    SatellitePass(p.getString("satellite"), p.getString("aosLocal"), p.getString("maxLocal"), p.getString("losLocal"), p.getDouble("maxElevationDeg"), p.getDouble("azimuthAtMaxDeg"))
                }.getOrNull()
            }
            runOnUiThread {
                satellitePasses.value = parsed
                val generated = root.optString("generatedLocal", "neznámý čas")
                passStatus.value = if (root.isNull("generatedUtc") || generated == "neznámý čas") {
                    "Data pro Litvínov jsou dostupná, ale čekají na první výpočet SGP4."
                } else {
                    "Litvínov • aktualizováno $generated • ${parsed.size} průletů v následujících 48 hodinách"
                }
            }
        }.apply { name = "X5-Pass-Refresh"; isDaemon = true }.start()
    }

    private fun loadSignalArchive() {
        val events = JSONArray(archivePrefs.getString("peak_events", "[]"))
        peakEvents.value = (0 until events.length()).mapNotNull { i -> runCatching {
            val x = events.getJSONObject(i)
            PeakEvent(x.getLong("timestamp"), x.getLong("centerFrequencyHz"), x.getLong("offsetHz"), x.getDouble("levelDbfs"), x.getDouble("prominenceDb"))
        }.getOrNull() }
        val records = JSONArray(archivePrefs.getString("spectrum_records", "[]"))
        spectrumRecords.value = (0 until records.length()).mapNotNull { i -> runCatching {
            val x = records.getJSONObject(i)
            SpectrumRecord(x.getLong("timestamp"), x.getLong("centerFrequencyHz"), x.getDouble("rmsDbfs"), x.getDouble("averageDbfs"), x.getDouble("maximumDbfs"), x.getLong("peakFrequencyHz"), x.getDouble("peakLevelDbfs"))
        }.getOrNull() }
        lastPeakLoggedAt = peakEvents.value.lastOrNull()?.timestamp ?: 0L
        lastPeakLoggedFrequencyHz = peakEvents.value.lastOrNull()?.absoluteFrequencyHz ?: Long.MIN_VALUE
        lastSpectrumRecordAt = spectrumRecords.value.lastOrNull()?.timestamp ?: 0L
    }

    private fun persistSignalArchive() {
        val events = JSONArray()
        peakEvents.value.forEach { e -> events.put(JSONObject().apply {
            put("timestamp", e.timestamp); put("centerFrequencyHz", e.centerFrequencyHz); put("offsetHz", e.offsetHz)
            put("levelDbfs", e.levelDbfs); put("prominenceDb", e.prominenceDb)
        }) }
        val records = JSONArray()
        spectrumRecords.value.forEach { r -> records.put(JSONObject().apply {
            put("timestamp", r.timestamp); put("centerFrequencyHz", r.centerFrequencyHz); put("rmsDbfs", r.rmsDbfs)
            put("averageDbfs", r.averageDbfs); put("maximumDbfs", r.maximumDbfs)
            put("peakFrequencyHz", r.peakFrequencyHz); put("peakLevelDbfs", r.peakLevelDbfs)
        }) }
        archivePrefs.edit().putString("peak_events", events.toString()).putString("spectrum_records", records.toString()).apply()
    }

    private fun recordSignalObservations(m: IqMetrics, centerHz: Long, now: Long) {
        val absoluteHz = centerHz + m.peakOffsetHz.toLong()
        val candidate = m.strongestNonDcDbfs > -90.0 && m.peakProminenceDb >= 10.0
        if (candidate) {
            val changed = lastPeakLoggedFrequencyHz == Long.MIN_VALUE || kotlin.math.abs(absoluteHz - lastPeakLoggedFrequencyHz) >= 5_000L
            if (changed || now - lastPeakLoggedAt >= 30_000L) {
                peakEvents.value = (peakEvents.value + PeakEvent(now, centerHz, m.peakOffsetHz.toLong(), m.strongestNonDcDbfs, m.peakProminenceDb)).takeLast(100)
                lastPeakLoggedAt = now
                lastPeakLoggedFrequencyHz = absoluteHz
                persistSignalArchive()
            }
        }
        if (now - lastSpectrumRecordAt >= 30_000L) {
            spectrumRecords.value = (spectrumRecords.value + SpectrumRecord(now, centerHz, m.rmsDbfs, m.averageSpectrumDbfs, m.maximumSpectrumDbfs, absoluteHz, m.strongestNonDcDbfs)).takeLast(120)
            lastSpectrumRecordAt = now
            persistSignalArchive()
        }
    }

    private fun clearSignalArchive() {
        peakEvents.value = emptyList()
        spectrumRecords.value = emptyList()
        lastPeakLoggedAt = 0L
        lastPeakLoggedFrequencyHz = Long.MIN_VALUE
        lastSpectrumRecordAt = 0L
        persistSignalArchive()
    }

    private fun shareSignalArchive() {
        val fmt = java.text.SimpleDateFormat("yyyy-MM-dd HH:mm:ss", java.util.Locale.getDefault())
        val text = buildString {
            appendLine("SATELLITE WEATHER X-5 • ARCHIV SIGNÁLŮ")
            appendLine("Spektrální kandidáti (nejde o automatickou identifikaci družice):")
            peakEvents.value.forEach { e ->
                appendLine(fmt.format(java.util.Date(e.timestamp)) + "; střed " + e.centerFrequencyHz + " Hz; kandidát " + e.absoluteFrequencyHz + " Hz; úroveň " + String.format(java.util.Locale.US, "%.1f", e.levelDbfs) + " dBFS; převýšení " + String.format(java.util.Locale.US, "%.1f", e.prominenceDb) + " dB")
            }
            appendLine()
            appendLine("Záznamy spektra (přibližně po 30 s):")
            spectrumRecords.value.forEach { r ->
                appendLine(fmt.format(java.util.Date(r.timestamp)) + "; RMS " + String.format(java.util.Locale.US, "%.1f", r.rmsDbfs) + "; průměr " + String.format(java.util.Locale.US, "%.1f", r.averageDbfs) + "; maximum " + String.format(java.util.Locale.US, "%.1f", r.maximumDbfs) + " dBFS; kandidát " + r.peakFrequencyHz + " Hz")
            }
            appendLine("Relativní digitální IQ diagnostika; nikoli kalibrované RF měření ani potvrzení družicového signálu.")
        }
        val intent = Intent(Intent.ACTION_SEND).apply {
            type = "text/plain"
            putExtra(Intent.EXTRA_SUBJECT, "X-5 archiv rádiových měření")
            putExtra(Intent.EXTRA_TEXT, text)
        }
        startActivity(Intent.createChooser(intent, "Sdílet archiv X-5"))
    }

    private fun calculateIqMetrics(data: ByteArray, length: Int, totalBytes: Long): IqMetrics {
        val pairs = length / 2
        if (pairs < 2) return iqMetrics.value.copy(bytesReceived = totalBytes)
        var sumI = 0.0
        var sumQ = 0.0
        var sumPower = 0.0
        var peak = 0.0
        var clipped = 0
        for (n in 0 until pairs) {
            val i = (data[n * 2].toInt() and 0xFF) - 127.5
            val q = (data[n * 2 + 1].toInt() and 0xFF) - 127.5
            sumI += i
            sumQ += q
            sumPower += i * i + q * q
            peak = maxOf(peak, kotlin.math.sqrt(i * i + q * q))
            if (kotlin.math.abs(i) >= 125.0 || kotlin.math.abs(q) >= 125.0) clipped++
        }
        val rms = kotlin.math.sqrt(sumPower / (2.0 * pairs)) / 127.5
        val peakNorm = peak / (127.5 * kotlin.math.sqrt(2.0))
        val nFft = 1024
        val real = DoubleArray(nFft)
        val imag = DoubleArray(nFft)
        val usable = minOf(nFft, pairs)
        for (n in 0 until usable) {
            val window = 0.5 - 0.5 * kotlin.math.cos(2.0 * Math.PI * n / (usable - 1).coerceAtLeast(1))
            real[n] = ((data[n * 2].toInt() and 0xFF) - 127.5) * window
            imag[n] = ((data[n * 2 + 1].toInt() and 0xFF) - 127.5) * window
        }
        fft(real, imag)
        val magnitudes = DoubleArray(nFft)
        val windowSum = (0 until usable).sumOf { n ->
            0.5 - 0.5 * kotlin.math.cos(2.0 * Math.PI * n / (usable - 1).coerceAtLeast(1))
        }.coerceAtLeast(1.0)
        val fullScaleComplexPeak = 127.5 * kotlin.math.sqrt(2.0)
        for (k in 0 until nFft) {
            val shifted = (k + nFft / 2) % nFft
            magnitudes[k] = kotlin.math.sqrt(real[shifted] * real[shifted] + imag[shifted] * imag[shifted])
        }
        fun toDbfs(magnitude: Double): Double =
            20.0 * kotlin.math.log10((magnitude / (windowSum * fullScaleComplexPeak)).coerceAtLeast(1e-6))

        val centerBin = nFft / 2
        val dcBinDbfs = toDbfs(magnitudes[centerBin])
        var rfPeakMagnitude = 1e-12
        var rfPeakBin = centerBin
        for (bin in 0 until nFft) {
            // Exclude the central 5 bins from RF-peak search so a DC spur is not reported as a signal.
            if (kotlin.math.abs(bin - centerBin) <= 2) continue
            if (magnitudes[bin] > rfPeakMagnitude) {
                rfPeakMagnitude = magnitudes[bin]
                rfPeakBin = bin
            }
        }
        val bars = List(64) { bar ->
            val start = bar * nFft / 64
            val end = (bar + 1) * nFft / 64
            var bucketDb = -120.0
            for (bin in start until end) bucketDb = maxOf(bucketDb, toDbfs(magnitudes[bin]))
            bucketDb.toFloat().coerceIn(-100f, 0f)
        }
        val meanI = sumI / pairs
        val meanQ = sumQ / pairs
        val rmsDb = 20.0 * kotlin.math.log10(rms.coerceAtLeast(1e-6))
        val peakDb = 20.0 * kotlin.math.log10(peakNorm.coerceAtLeast(1e-6))
        val averageSpectrumDbfs = bars.average()
        val nonDcBands = bars.filterIndexed { index, _ -> index != 32 }
        val averageNonDcSpectrumDbfs = nonDcBands.average()
        val dcToBackgroundDb = dcBinDbfs - averageNonDcSpectrumDbfs
        val maximumSpectrumDbfs = bars.maxOrNull()?.toDouble() ?: -100.0
        // Flag a center-bin component only when it exceeds the mean of the other 63 bands by >10 dB.
        val dcSpikeDetected = dcToBackgroundDb > 10.0
        return IqMetrics(
            bytesReceived = totalBytes,
            rmsDbfs = rmsDb,
            peakDbfs = peakDb,
            dcOffset = kotlin.math.sqrt(meanI * meanI + meanQ * meanQ) / 127.5,
            clippingPercent = clipped * 100.0 / pairs,
            peakOffsetHz = (rfPeakBin - centerBin) * RTL_SAMPLE_RATE.toDouble() / nFft,
            strongestNonDcDbfs = toDbfs(rfPeakMagnitude),
            peakProminenceDb = toDbfs(rfPeakMagnitude) - averageNonDcSpectrumDbfs,
            peakBand = ((rfPeakBin * 64) / nFft).coerceIn(0, 63),
            dcBinDbfs = dcBinDbfs,
            dcSpikeDetected = dcSpikeDetected,
            dcToBackgroundDb = dcToBackgroundDb,
            averageNonDcSpectrumDbfs = averageNonDcSpectrumDbfs,
            averageSpectrumDbfs = averageSpectrumDbfs,
            maximumSpectrumDbfs = maximumSpectrumDbfs,
            spectrum = bars,
            updatedAt = System.currentTimeMillis()
        )
    }

    private fun fft(real: DoubleArray, imag: DoubleArray) {
        val n = real.size
        var j = 0
        for (i in 1 until n) {
            var bit = n shr 1
            while ((j and bit) != 0) { j = j xor bit; bit = bit shr 1 }
            j = j xor bit
            if (i < j) {
                val tr = real[i]; real[i] = real[j]; real[j] = tr
                val ti = imag[i]; imag[i] = imag[j]; imag[j] = ti
            }
        }
        var size = 2
        while (size <= n) {
            val angle = -2.0 * Math.PI / size
            val stepR = kotlin.math.cos(angle)
            val stepI = kotlin.math.sin(angle)
            var start = 0
            while (start < n) {
                var wr = 1.0
                var wi = 0.0
                for (k in 0 until size / 2) {
                    val even = start + k
                    val odd = even + size / 2
                    val vr = real[odd] * wr - imag[odd] * wi
                    val vi = real[odd] * wi + imag[odd] * wr
                    real[odd] = real[even] - vr
                    imag[odd] = imag[even] - vi
                    real[even] += vr
                    imag[even] += vi
                    val nextR = wr * stepR - wi * stepI
                    wi = wr * stepI + wi * stepR
                    wr = nextR
                }
                start += size
            }
            size = size shl 1
        }
    }

    private fun sendRtlCommand(output: java.io.OutputStream, command: Int, value: Long) {
        output.write(
            byteArrayOf(
                command.toByte(),
                (value shr 24).toByte(),
                (value shr 16).toByte(),
                (value shr 8).toByte(),
                value.toByte()
            )
        )
        output.flush()
    }

    private fun stopRtlTcpStream() {
        rtlStreaming.set(false)
        runCatching { rtlSocket?.close() }
        rtlSocket = null
    }

    private fun openAuthorizedSdr(device: UsbDevice) {
        val type = sdrType(device)
        if (type == null) {
            usbStatus.value = "Tento USB přijímač zatím není podporován."
            return
        }
        closeUsbConnection()
        val connection = usbManager.openDevice(device)
        if (connection == null) {
            usbStatus.value = "Android povolil USB, ale zařízení nelze otevřít. Zkontroluj OTG kabel a napájení."
            return
        }

        usbConnection = connection
        connectedDeviceName = device.deviceName
        usbStatus.value = "USB spojení otevřeno: Airspy HF+ Discovery. Nativní Airspy ovladač zatím není přibalen; živý příjem není aktivní."
    }

    private fun closeUsbConnection() {
        runCatching { usbConnection?.close() }
        usbConnection = null
        connectedDeviceName = null
    }

    @Suppress("DEPRECATION")
    private fun Intent.usbDeviceExtra(): UsbDevice? =
        if (Build.VERSION.SDK_INT >= 33) getParcelableExtra(UsbManager.EXTRA_DEVICE, UsbDevice::class.java)
        else getParcelableExtra(UsbManager.EXTRA_DEVICE)
}


@Composable
private fun IqDiagnosticsCard(metrics: IqMetrics, centerFrequencyHz: Long) {
    val centerMHz = centerFrequencyHz / 1_000_000.0
    val halfSpanMHz = RTL_SAMPLE_RATE / 2_000_000.0
    val frequencyLabels = listOf(-2, -1, 0, 1, 2).map { offset ->
        String.format(java.util.Locale.US, "%.3f", centerMHz + offset * halfSpanMHz / 2.0)
    }
    Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceVariant)) {
        Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text("DIAGNOSTIKA IQ SIGNÁLU", style = MaterialTheme.typography.titleMedium)
            Text("Přijato: ${metrics.bytesReceived / 1_000_000} MB")
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                Text("RMS: " + String.format(java.util.Locale.US, "%.1f", metrics.rmsDbfs) + " dBFS")
                Text("Špička: " + String.format(java.util.Locale.US, "%.1f", metrics.peakDbfs) + " dBFS")
            }
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                Text("DC offset: " + String.format(java.util.Locale.US, "%.3f", metrics.dcOffset))
                Text("Ořezání: " + String.format(java.util.Locale.US, "%.2f", metrics.clippingPercent) + " %")
            }
            Text("DC středový bin: " + String.format(java.util.Locale.US, "%.1f", metrics.dcBinDbfs) + " dBFS" +
                " • pozadí ostatních pásem: " + String.format(java.util.Locale.US, "%.1f", metrics.averageNonDcSpectrumDbfs) + " dBFS",
                style = MaterialTheme.typography.bodySmall)
            Text("Převýšení DC nad pozadím: " +
                String.format(java.util.Locale.US, "%+.1f", metrics.dcToBackgroundDb) + " dB • " +
                if (metrics.dcSpikeDetected) "UPOZORNĚNÍ: výrazná středová složka" else "bez výrazné středové složky",
                color = if (metrics.dcSpikeDetected) Color(0xFFB45309) else MaterialTheme.colorScheme.onSurfaceVariant,
                style = MaterialTheme.typography.bodySmall)
            Text("Průměr spektra: " + String.format(java.util.Locale.US, "%.1f", metrics.averageSpectrumDbfs) +
                " dBFS • maximum: " + String.format(java.util.Locale.US, "%.1f", metrics.maximumSpectrumDbfs) + " dBFS",
                style = MaterialTheme.typography.bodySmall)
            Text("Nejsilnější složka mimo střed: " + (if (metrics.peakOffsetHz >= 0) "+" else "") +
                metrics.peakOffsetHz.toLong() + " Hz od středu", style = MaterialTheme.typography.bodySmall)
            Text("SPEKTRUM • pevná stupnice −100 až 0 dBFS", style = MaterialTheme.typography.labelMedium)
            Row(Modifier.fillMaxWidth().height(154.dp), verticalAlignment = Alignment.CenterVertically) {
                Column(
                    Modifier.width(36.dp).fillMaxHeight(),
                    verticalArrangement = Arrangement.SpaceBetween,
                    horizontalAlignment = Alignment.End
                ) {
                    listOf("0", "−20", "−40", "−60", "−80", "−100").forEach {
                        Text(it, style = MaterialTheme.typography.labelSmall)
                    }
                }
                Row(
                    Modifier.weight(1f).fillMaxHeight(),
                    verticalAlignment = Alignment.Bottom,
                    horizontalArrangement = Arrangement.spacedBy(2.dp)
                ) {
                    metrics.spectrum.forEachIndexed { index, db ->
                        val normalized = ((db + 100f) / 100f).coerceIn(0f, 1f)
                        val color = if (index == metrics.peakBand) Color(0xFFE07A32) else Color(0xFF6550A4)
                        Box(
                            Modifier.weight(1f)
                                .fillMaxHeight(normalized.coerceAtLeast(0.02f))
                                .background(color, RoundedCornerShape(topStart = 2.dp, topEnd = 2.dp))
                        )
                    }
                }
            }
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                Text(frequencyLabels[0], style = MaterialTheme.typography.labelSmall)
                Text(frequencyLabels[1], style = MaterialTheme.typography.labelSmall)
                Text(frequencyLabels[2], style = MaterialTheme.typography.labelSmall)
                Text(frequencyLabels[3], style = MaterialTheme.typography.labelSmall)
                Text(frequencyLabels[4], style = MaterialTheme.typography.labelSmall)
            }
            Text("OSA X: MHz • rozsah ±512 kHz • oranžově nejsilnější oblast mimo střed", style = MaterialTheme.typography.bodySmall)
            Text("HISTORIE RMS • posledních až 60 sekund", style = MaterialTheme.typography.labelMedium)
            Row(
                Modifier.fillMaxWidth().height(72.dp),
                verticalAlignment = Alignment.Bottom,
                horizontalArrangement = Arrangement.spacedBy(2.dp)
            ) {
                metrics.rmsHistory.forEach { value ->
                    val normalized = ((value + 100f) / 100f).coerceIn(0f, 1f)
                    Box(
                        Modifier.weight(1f)
                            .fillMaxHeight(normalized.coerceAtLeast(0.02f))
                            .background(Color(0xFF6550A4), RoundedCornerShape(topStart = 2.dp, topEnd = 2.dp))
                    )
                }
            }
            Text(if (metrics.rmsHistory.isEmpty()) "Čekám na průběh měření…" else "Průběh RMS v čase • rozsah −100 až 0 dBFS",
                style = MaterialTheme.typography.bodySmall)
            Text("dBFS je digitální relativní úroveň, nikoli kalibrované dBm. Středový bin se porovnává s průměrem ostatních 63 pásem; upozornění se aktivuje při převýšení nad 10 dB. Nejde o identifikaci družicového signálu.",
                style = MaterialTheme.typography.bodySmall)
        }
    }
}


@Composable
private fun SignalArchiveCard(peakEvents: List<PeakEvent>, spectrumRecords: List<SpectrumRecord>, onClear: () -> Unit, onShare: () -> Unit) {
    Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceVariant)) {
        Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text("ARCHIV A ANALÝZA SIGNÁLŮ X-5", style = MaterialTheme.typography.titleMedium)
            Text("Kandidáti spektrálních špiček: " + peakEvents.size + " • uložené záznamy spektra: " + spectrumRecords.size)
            Text("Kandidát se zaznamená při úrovni nad −90 dBFS a převýšení alespoň 10 dB nad průměrem spektra. Stejná frekvence se zaznamenává nejvýše jednou za 30 sekund.", style = MaterialTheme.typography.bodySmall)
            if (peakEvents.isEmpty()) Text("Zatím nejsou zaznamenány žádné spektrální kandidáty.", style = MaterialTheme.typography.bodySmall)
            peakEvents.takeLast(5).reversed().forEach { e ->
                val t = java.text.SimpleDateFormat("HH:mm:ss", java.util.Locale.getDefault()).format(java.util.Date(e.timestamp))
                val freq = String.format(java.util.Locale.US, "%.3f", e.absoluteFrequencyHz / 1_000_000.0)
                val level = String.format(java.util.Locale.US, "%.1f", e.levelDbfs)
                val prom = String.format(java.util.Locale.US, "%.1f", e.prominenceDb)
                Text("$t • $freq MHz • $level dBFS • +$prom dB", style = MaterialTheme.typography.bodySmall)
            }
            Text("POROVNÁNÍ SPEKTER • poslední záznamy", style = MaterialTheme.typography.labelLarge)
            spectrumRecords.takeLast(5).reversed().forEach { r ->
                val t = java.text.SimpleDateFormat("HH:mm:ss", java.util.Locale.getDefault()).format(java.util.Date(r.timestamp))
                val rms = String.format(java.util.Locale.US, "%.1f", r.rmsDbfs)
                val avg = String.format(java.util.Locale.US, "%.1f", r.averageDbfs)
                val max = String.format(java.util.Locale.US, "%.1f", r.maximumDbfs)
                Text("$t • RMS $rms • průměr $avg • maximum $max dBFS", style = MaterialTheme.typography.bodySmall)
            }
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedButton(onClick = onShare, modifier = Modifier.weight(1f)) { Text("SDÍLET ARCHIV") }
                OutlinedButton(onClick = onClear, modifier = Modifier.weight(1f)) { Text("VYMAZAT") }
            }
            Text("Archiv je uložen lokálně v zařízení. Kandidáti nejsou automaticky rozpoznané rádiové ani družicové signály.", style = MaterialTheme.typography.bodySmall)
        }
    }
}

@Composable
private fun SatellitePassCard(passes: List<SatellitePass>, status: String, onRefresh: () -> Unit) {
    Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.tertiaryContainer)) {
        Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text("PŘELETY DRUŽIC • LITVÍNOV", style = MaterialTheme.typography.titleMedium)
            Text(status, style = MaterialTheme.typography.bodySmall)
            Button(onClick = onRefresh, modifier = Modifier.fillMaxWidth()) { Text("AKTUALIZOVAT PRŮLETY") }
            if (passes.isEmpty()) {
                Text("Zatím nejsou načtené žádné průlety. Počkej na první automatický výpočet orbitálních dat.", style = MaterialTheme.typography.bodyMedium)
            } else {
                passes.forEach { p ->
                    HorizontalDivider()
                    Text(p.satellite, style = MaterialTheme.typography.titleSmall)
                    Text("Začátek: ${p.aosLocal}")
                    Text("Maximum: ${p.maxLocal} • elevace ${p.maxElevationDeg}°")
                    Text("Konec: ${p.losLocal}")
                    Text("Azimut při maximu: ${p.azimuthAtMaxDeg}°", style = MaterialTheme.typography.bodySmall)
                }
            }
            Text("Výpočet SGP4 z aktuálních TLE. Průlety s maximální elevací alespoň 5°.", style = MaterialTheme.typography.bodySmall)
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun SatelliteWeatherScreen(
    usbStatus: String,
    iqMetrics: IqMetrics,
    onScanUsb: () -> Unit,
    onStartRtlDriver: (Long) -> Unit,
    peakEvents: List<PeakEvent>,
    spectrumRecords: List<SpectrumRecord>,
    onClearArchive: () -> Unit,
    onShareArchive: () -> Unit,
    satellitePasses: List<SatellitePass>,
    passStatus: String,
    onRefreshPasses: () -> Unit
) {
    val presets = listOf(
        SatellitePreset("Meteor-M N2-3 / N2-4", "137.900 MHz", "LRPT • hlavní výchozí kanál"),
        SatellitePreset("Meteor-M N2-3 / N2-4", "137.100 MHz", "LRPT • alternativní kanál"),
        SatellitePreset("Meteor-M N2-3 / N2-4", "137.9125 MHz", "LRPT • další hlášená varianta"),
        SatellitePreset("ISS – Mezinárodní vesmírná stanice", "145.800 MHz", "FM hlasový downlink • pouze poslech"),
        SatellitePreset("ISS – packet / APRS", "145.825 MHz", "FM paketový downlink • pouze poslech"),
        SatellitePreset("ISS – SSTV", "437.550 MHz", "SSTV downlink • jen při aktivním vysílání"),
        SatellitePreset("ISS – FM převaděč", "437.800 MHz", "FM downlink převaděče • pouze poslech")
    )
    var selected by remember { mutableStateOf(presets.first()) }

    MaterialTheme(colorScheme = lightColorScheme()) {
        Scaffold(
            topBar = {
                TopAppBar(title = {
                    Column {
                        Text("SATELLITE WEATHER X-5")
                        Text("Příjem meteorologických družic", style = MaterialTheme.typography.labelMedium)
                    }
                })
            }
        ) { padding ->
            LazyColumn(
                modifier = Modifier.fillMaxSize().padding(padding).padding(16.dp),
                verticalArrangement = Arrangement.spacedBy(14.dp)
            ) {
                item {
                    Card(shape = RoundedCornerShape(20.dp), colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.primaryContainer)) {
                        Column(Modifier.fillMaxWidth().padding(18.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                            Text("PŘIJÍMAČ SDR", style = MaterialTheme.typography.titleMedium)
                            Text(usbStatus, style = MaterialTheme.typography.bodyMedium)
                            Button(onClick = onScanUsb, modifier = Modifier.fillMaxWidth()) {
                                Text("VYHLEDAT A PŘIPOJIT SDR")
                            }
                            OutlinedButton(onClick = { onStartRtlDriver(selected.frequencyHz) }, modifier = Modifier.fillMaxWidth()) {
                                Text("SPUSTIT RTL-SDR BLOG V4 OVLADAČ")
                            }
                            Text("RTL-SDR V4 používá externí SDR Driver. Aplikace X-5 se k němu připojuje přes místní IQ/TCP rozhraní.", style = MaterialTheme.typography.bodySmall)
                        }
                    }
                }
                item { IqDiagnosticsCard(iqMetrics, selected.frequencyHz) }
                item { SignalArchiveCard(peakEvents, spectrumRecords, onClearArchive, onShareArchive) }
                item { SatellitePassCard(satellitePasses, passStatus, onRefreshPasses) }
                item { Text("VÝBĚR DRUŽICOVÝCH SIGNÁLŮ", style = MaterialTheme.typography.titleLarge) }
                items(presets) { preset ->
                    Card(
                        onClick = { selected = preset },
                        colors = CardDefaults.cardColors(
                            containerColor = if (selected == preset) MaterialTheme.colorScheme.secondaryContainer else MaterialTheme.colorScheme.surfaceVariant
                        )
                    ) {
                        Row(Modifier.fillMaxWidth().padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
                            Column(Modifier.weight(1f)) {
                                Text(preset.name, style = MaterialTheme.typography.titleMedium)
                                Text("${preset.frequency} • ${preset.note}")
                            }
                            RadioButton(selected == preset, onClick = { selected = preset })
                        }
                    }
                }
                item {
                    Card {
                        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                            Text("VYBRANÝ PŘENOS", style = MaterialTheme.typography.labelLarge)
                            Text(selected.name, style = MaterialTheme.typography.headlineSmall)
                            Text(selected.frequency)
                            Text("RTL-SDR V4 • IQ přes SDR Driver / rtl_tcp", style = MaterialTheme.typography.bodyMedium)
                            Text(
                                "X-5 nyní umí požádat externí ovladač o otevření přijímače a navázat místní TCP IQ stream. Demodulace LRPT a tvorba družicových snímků jsou další vývojová etapa.",
                                style = MaterialTheme.typography.bodySmall
                            )
                        }
                    }
                }
                item {
                    Text("NOAA-15/18/19 APT jsou vyřazené; nejsou nabízené jako aktivní zdroj snímků.", style = MaterialTheme.typography.bodySmall)
                    Text("Předvolba pouze nastaví frekvenci přijímače. Neověřuje aktivitu družice ani nedekóduje hlas, paket, SSTV či LRPT.", style = MaterialTheme.typography.bodySmall)
                    Text("X-5 • Vývojová verze 1.2.0 • rozšířený výběr signálů", style = MaterialTheme.typography.labelSmall)
                }
            }
        }
    }
}