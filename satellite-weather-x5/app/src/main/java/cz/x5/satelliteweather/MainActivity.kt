package cz.x5.satelliteweather

import android.hardware.usb.UsbDevice
import android.hardware.usb.UsbManager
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

private data class SatellitePreset(val name: String, val frequency: String, val note: String)

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent { SatelliteWeatherScreen(onScanUsb = { scanUsbDevices() }) }
    }

    private fun scanUsbDevices(): List<String> {
        val manager = getSystemService(USB_SERVICE) as UsbManager
        return manager.deviceList.values.map { device: UsbDevice ->
            "${device.deviceName} • VID ${device.vendorId} / PID ${device.productId}"
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun SatelliteWeatherScreen(onScanUsb: () -> List<String>) {
    val presets = listOf(
        SatellitePreset("NOAA 19", "137.100 MHz", "APT • analogový obraz"),
        SatellitePreset("NOAA 18", "137.9125 MHz", "APT • analogový obraz"),
        SatellitePreset("NOAA 15", "137.620 MHz", "APT • analogový obraz")
    )
    var usbDevices by remember { mutableStateOf(emptyList<String>()) }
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
                        Column(Modifier.fillMaxWidth().padding(18.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                            Text("PŘIJÍMAČ SDR", style = MaterialTheme.typography.titleMedium)
                            Text(if (usbDevices.isEmpty()) "Zatím nebyl nalezen USB přijímač" else "USB zařízení nalezena: ${usbDevices.size}")
                            Button(onClick = { usbDevices = onScanUsb() }, modifier = Modifier.fillMaxWidth()) {
                                Text("VYHLEDAT SDR")
                            }
                            Text("Připoj SDR přes USB OTG a potom spusť vyhledávání.", style = MaterialTheme.typography.bodySmall)
                        }
                    }
                }
                item { Text("DRUŽICE NOAA APT", style = MaterialTheme.typography.titleLarge) }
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
                            Text("VYBRANÁ DRUŽICE", style = MaterialTheme.typography.labelLarge)
                            Text(selected.name, style = MaterialTheme.typography.headlineSmall)
                            Text(selected.frequency)
                            Button(onClick = { }, enabled = false, modifier = Modifier.fillMaxWidth()) {
                                Text("PŘÍJEM BUDE DOSTUPNÝ V DALŠÍ VERZI")
                            }
                            Text(
                                "Tato vývojová verze ověřuje rozhraní a detekci USB. Zatím nepřenáší rádiová data ani nevytváří satelitní snímky.",
                                style = MaterialTheme.typography.bodySmall
                            )
                        }
                    }
                }
                if (usbDevices.isNotEmpty()) {
                    item { Text("USB ZAŘÍZENÍ", style = MaterialTheme.typography.titleMedium) }
                    items(usbDevices) { Text(it, style = MaterialTheme.typography.bodyMedium) }
                }
                item {
                    Text("X-5 • Vývojová verze 0.1.0", style = MaterialTheme.typography.labelSmall)
                }
            }
        }
    }
}
