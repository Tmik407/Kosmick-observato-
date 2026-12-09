package cz.x5.satelliteweather

import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.hardware.usb.UsbDevice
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

    private val usbPermissionReceiver = object : BroadcastReceiver() {
        override fun onReceive(context: Context, intent: Intent) {
            if (intent.action != USB_PERMISSION_ACTION) return
            val granted = intent.getBooleanExtra(UsbManager.EXTRA_PERMISSION_GRANTED, false)
            val device = if (Build.VERSION.SDK_INT >= 33) {
                intent.getParcelableExtra(UsbManager.EXTRA_DEVICE, UsbDevice::class.java)
            } else {
                @Suppress("DEPRECATION")
                intent.getParcelableExtra(UsbManager.EXTRA_DEVICE)
            }
            usbStatus.value = when {
                device == null -> "USB zařízení se odpojilo."
                granted -> "Přístup k USB povolen: ${device.deviceName}. Ovladač a datový příjem ještě nejsou aktivní."
                else -> "Přístup k USB nebyl povolen."
            }
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent { SatelliteWeatherScreen(usbStatus.value, onScanUsb = { scanAndRequestUsb() }) }
    }

    override fun onStart() {
        super.onStart()
        val filter = IntentFilter(USB_PERMISSION_ACTION)
        if (Build.VERSION.SDK_INT >= 33) {
            registerReceiver(usbPermissionReceiver, filter, Context.RECEIVER_NOT_EXPORTED)
        } else {
            @Suppress("DEPRECATION")
            registerReceiver(usbPermissionReceiver, filter)
        }
    }

    override fun onStop() {
        runCatching { unregisterReceiver(usbPermissionReceiver) }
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
            usbStatus.value = "Airspy HF+ Discovery nalezen a USB přístup je povolen. Datový ovladač zatím není připojen."
        } else {
            val permissionIntent = PendingIntent.getBroadcast(
                this, 0, Intent(USB_PERMISSION_ACTION).setPackage(packageName),
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
            )
            usbStatus.value = "Airspy HF+ Discovery nalezen. Čekám na povolení přístupu k USB."
            usbManager.requestPermission(airspy, permissionIntent)
        }
    }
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
                                Text("PŘÍJEM BUDE AKTIVOVÁN PO DOPLNĚNÍ SDR DEKODÉRU")
                            }
                            Text(
                                "USB vyhledání a žádost o oprávnění jsou připravené. IQ streaming, demodulace LRPT a tvorba snímků zatím nejsou implementovány.",
                                style = MaterialTheme.typography.bodySmall
                            )
                        }
                    }
                }
                item { Text("X-5 • Vývojová verze 0.2.0", style = MaterialTheme.typography.labelSmall) }
            }
        }
    }
}
