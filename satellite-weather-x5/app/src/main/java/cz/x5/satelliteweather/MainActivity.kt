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
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import java.net.InetSocketAddress
import java.net.Socket
import java.util.concurrent.atomic.AtomicBoolean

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

private data class SatellitePreset(val name: String, val frequency: String, val note: String) {
    val frequencyHz: Long
        get() = frequency.substringBefore(" ").replace(".", "").toLong() * 1_000L
}

class MainActivity : ComponentActivity() {
    private val usbStatus = mutableStateOf("Připoj SDR přijímač přes USB OTG.")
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
        setContent {
            SatelliteWeatherScreen(
                usbStatus.value,
                onScanUsb = { scanAndRequestUsb() },
                onStartRtlDriver = { frequencyHz -> launchRtlDriver(frequencyHz) }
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

    private fun launchRtlDriver(frequencyHz: Long) {
        stopRtlTcpStream()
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

    private fun startRtlTcpStream() {
        stopRtlTcpStream()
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
                var totalBytes = 0L
                var lastReport = System.currentTimeMillis()
                while (rtlStreaming.get()) {
                    val count = input.read(buffer)
                    if (count < 0) throw IllegalStateException("IQ stream byl ukončen.")
                    totalBytes += count
                    val now = System.currentTimeMillis()
                    if (now - lastReport >= 2_000) {
                        val bytes = totalBytes
                        runOnUiThread {
                            if (rtlStreaming.get()) usbStatus.value =
                                "RTL-SDR Blog V4: přijímám IQ data přes TCP. ${bytes / 1_000_000} MB přijato; ${pendingRtlFrequencyHz / 1_000_000.0} MHz. LRPT dekodér zatím není připojen."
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

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun SatelliteWeatherScreen(
    usbStatus: String,
    onScanUsb: () -> Unit,
    onStartRtlDriver: (Long) -> Unit
) {
    val presets = listOf(
        SatellitePreset("Meteor-M N2-3 / N2-4", "137.900 MHz", "LRPT • digitální přenos"),
        SatellitePreset("Meteor-M N2-3 / N2-4", "137.100 MHz", "LRPT • alternativní kanál")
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
                item { Text("DRUŽICE METEOR-M", style = MaterialTheme.typography.titleLarge) }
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
                item { Text("X-5 • Vývojová verze 0.6.0 • RTL-SDR V4 IQ/TCP", style = MaterialTheme.typography.labelSmall) }
            }
        }
    }
}
