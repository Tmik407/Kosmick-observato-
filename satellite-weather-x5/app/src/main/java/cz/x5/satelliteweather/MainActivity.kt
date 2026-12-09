package cz.x5.satelliteweather

import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.hardware.usb.UsbDevice
import android.hardware.usb.UsbDeviceConnection
import android.hardware.usb.UsbManager
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp

private const val USB_PERMISSION_ACTION = "cz.x5.satelliteweather.USB_PERMISSION"
private const val AIRSPY_HF_VENDOR_ID = 0x03EB
private const val AIRSPY_HF_PRODUCT_ID = 0x800C

private data class SatellitePreset(val name: String, val frequency: String, val note: String)

class MainActivity : ComponentActivity() {
    private val usbStatus = mutableStateOf("Připoj Airspy HF+ Discovery přes USB OTG.")
    private val usbManager by lazy { getSystemService(USB_SERVICE) as UsbManager }

    // Keep the Android USB descriptor alive for a future native airspyhf_open_fd() call.
    // The connection must be closed only after the native stream has stopped.
    private var airspyConnection: UsbDeviceConnection? = null
    private var connectedDeviceName: String? = null

    private val usbReceiver = object : BroadcastReceiver() {
        override fun onReceive(context: Context, intent: Intent) {
            when (intent.action) {
                USB_PERMISSION_ACTION -> {
                    val granted = intent.getBooleanExtra(UsbManager.EXTRA_PERMISSION_GRANTED, false)
                    val device = intent.usbDeviceExtra()
                    if (device == null) {
                        usbStatus.value = "USB zařízení se odpojilo."
                    } else if (granted) {
                        openAuthorizedAirspy(device)
                    } else {
                        usbStatus.value = "Přístup k USB nebyl povolen."
                    }
                }
                UsbManager.ACTION_USB_DEVICE_DETACHED -> {
                    val device = intent.usbDeviceExtra()
                    if (device != null && device.vendorId == AIRSPY_HF_VENDOR_ID && device.productId == AIRSPY_HF_PRODUCT_ID) {
                        closeUsbConnection()
                        usbStatus.value = "Airspy byl odpojen. Připoj přijímač znovu."
                    }
                }
            }
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent { SatelliteWeatherScreen(usbStatus.value, onScanUsb = { scanAndRequestUsb() }) }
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
        // No native streaming exists yet, so it is safe to close the descriptor here.
        closeUsbConnection()
        super.onStop()
    }

    private fun scanAndRequestUsb() {
        val devices = usbManager.deviceList.values
        if (devices.isEmpty()) {
            usbStatus.value = "Nebylo nalezeno žádné USB zařízení. Zkontroluj OTG adaptér a napájení."
            return
        }

        val airspy = devices.firstOrNull {
            it.vendorId == AIRSPY_HF_VENDOR_ID && it.productId == AIRSPY_HF_PRODUCT_ID
        }

        if (airspy == null) {
            val listing = devices.joinToString { "VID ${it.vendorId.toString(16)} / PID ${it.productId.toString(16)}" }
            usbStatus.value = "USB zařízení nalezena, ale Airspy HF+ Discovery nebyl rozpoznán: $listing"
            return
        }

        if (usbManager.hasPermission(airspy)) {
            openAuthorizedAirspy(airspy)
        } else {
            val permissionIntent = PendingIntent.getBroadcast(
                this, 0, Intent(USB_PERMISSION_ACTION).setPackage(packageName),
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
            )
            usbStatus.value = "Airspy HF+ Discovery nalezen. Čekám na povolení přístupu k USB."
            usbManager.requestPermission(airspy, permissionIntent)
        }
    }

    private fun openAuthorizedAirspy(device: UsbDevice) {
        closeUsbConnection()
        val connection = usbManager.openDevice(device)
        if (connection == null) {
            usbStatus.value = "Android povolil USB, ale zařízení nelze otevřít. Zkontroluj OTG kabel a napájení."
            return
        }

        airspyConnection = connection
        connectedDeviceName = device.deviceName
        val nativeResult = if (NativeAirspyBridge.isLoaded) {
            NativeAirspyBridge.nativeOpenFromFd(connection.fileDescriptor)
        } else {
            Int.MIN_VALUE
        }
        usbStatus.value = when {
            nativeResult == 0 -> "USB a nativní ovladač otevřeny: ${device.deviceName}. Před živým příjmem je ještě nutné ověřit IQ stream."
            nativeResult == NativeAirspyBridge.BACKEND_NOT_BUNDLED ->
                "USB spojení otevřeno: ${device.deviceName}. JNI most funguje, ale skutečný Airspy ovladač není přibalen."
            nativeResult == Int.MIN_VALUE ->
                "USB spojení otevřeno: ${device.deviceName}. Nativní knihovna se nenačetla."
            else -> "USB spojení otevřeno, ale nativní ovladač vrátil chybu $nativeResult."
        }
    }

    private fun closeUsbConnection() {
        runCatching { airspyConnection?.close() }
        airspyConnection = null
        connectedDeviceName = null
    }

    @Suppress("DEPRECATION")
    private fun Intent.usbDeviceExtra(): UsbDevice? =
        if (Build.VERSION.SDK_INT >= 33) getParcelableExtra(UsbManager.EXTRA_DEVICE, UsbDevice::class.java)
        else getParcelableExtra(UsbManager.EXTRA_DEVICE)
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun SatelliteWeatherScreen(usbStatus: String, onScanUsb: () -> Unit) {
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
                            Text("Podporované zařízení v této etapě: Airspy HF+ Discovery přes USB OTG.", style = MaterialTheme.typography.bodySmall)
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
                            Button(onClick = { }, enabled = false, modifier = Modifier.fillMaxWidth()) {
                                Text("PŘÍJEM IQ BUDE ZAPNUT PO DOPLNĚNÍ NATIVNÍHO OVLADAČE")
                            }
                            Text(
                                "USB spojení a descriptor lze připravit. Skutečný IQ stream, demodulace LRPT a tvorba snímků zatím nejsou aktivní.",
                                style = MaterialTheme.typography.bodySmall
                            )
                        }
                    }
                }
                item { Text("X-5 • Vývojová verze 0.4.0 • JNI bridge", style = MaterialTheme.typography.labelSmall) }
            }
        }
    }
}
