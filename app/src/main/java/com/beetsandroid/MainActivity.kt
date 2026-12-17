package com.beetsandroid

import android.Manifest
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.unit.dp
import androidx.core.content.ContextCompat
import com.beetsandroid.diagnostics.DiagnosticsCollector
import com.beetsandroid.diagnostics.DiagnosticsStore
import com.beetsandroid.os.StorageMode
import com.beetsandroid.os.StoragePermissions
import com.beetsandroid.service.TaggingForegroundService
import org.json.JSONObject

class MainActivity : ComponentActivity() {
    private val resumeTick = mutableStateOf(0)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            MaterialTheme {
                Surface(modifier = Modifier.fillMaxSize()) {
                    SmokeScreen(resumeTick = resumeTick.value)
                }
            }
        }
    }

    override fun onResume() {
        super.onResume()
        resumeTick.value += 1
    }
}

private data class CandidateSelection(
    val payloadJson: String,
    val coverUrl: String?,
    val summary: String,
)

private fun selectTopCandidate(findJson: String?): CandidateSelection? {
    if (findJson.isNullOrBlank()) {
        return null
    }
    return try {
        val root = JSONObject(findJson)
        if (!root.has("candidates")) {
            return null
        }
        val candidates = root.optJSONArray("candidates") ?: return null
        if (candidates.length() == 0) {
            return null
        }
        val candidate = candidates.optJSONObject(0) ?: return null
        val cover = listOf("cover_url", "cover_art_url", "caa_url")
            .map { candidate.optString(it) }
            .firstOrNull { it.isNotBlank() && it != "null" }
        val summary = buildString {
            append(candidate.optString("album").ifBlank { "(unknown album)" })
            val artist = candidate.optString("albumartist").ifBlank { candidate.optString("artist") }
            if (artist.isNotBlank() && artist != "null") {
                append(" — ")
                append(artist)
            }
            val year = candidate.optString("year")
            if (year.isNotBlank() && year != "null" && year != "0") {
                append(" (")
                append(year)
                append(")")
            }
            val trackCount = candidate.optJSONObject("tracks")?.length() ?: 0
            if (trackCount > 0) {
                append(" · ")
                append(trackCount)
                append(" tracks")
            }
            if (candidates.length() > 1) {
                append(" · ")
                append(candidates.length())
                append(" candidates")
            }
        }
        CandidateSelection(
            payloadJson = candidate.toString(),
            coverUrl = cover,
            summary = summary,
        )
    } catch (_: Throwable) {
        null
    }
}

@Composable
private fun SmokeScreen(resumeTick: Int) {
    val context = LocalContext.current
    val serviceState by TaggingForegroundService.state.collectAsState()
    var folderPath by remember { mutableStateOf("/storage/emulated/0/Music/To_Convert") }
    var releaseUrl by remember { mutableStateOf("") }
    var permissionVersion by remember { mutableStateOf(0) }
    val hasStorageAccess = remember(resumeTick, permissionVersion) {
        StoragePermissions.hasAccess(context)
    }
    val abi = remember { Build.SUPPORTED_ABIS.firstOrNull() ?: "unknown" }
    val topCandidate = remember(serviceState.lastJson) {
        selectTopCandidate(serviceState.lastJson)
    }

    val legacyPermissionLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestMultiplePermissions(),
    ) {
        permissionVersion += 1
    }
    val notificationPermissionLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestPermission(),
    ) {
        permissionVersion += 1
    }

    fun dispatchAction(action: String, configure: (Intent) -> Unit = {}) {
        val intent = Intent(context, TaggingForegroundService::class.java).setAction(action)
        configure(intent)
        ContextCompat.startForegroundService(context, intent)
    }

    fun cancelAction() {
        val intent = Intent(context, TaggingForegroundService::class.java)
            .setAction(TaggingForegroundService.ACTION_CANCEL)
        context.startService(intent)
    }

    val onGrantClick: () -> Unit = {
        when (StoragePermissions.requiredMode(Build.VERSION.SDK_INT)) {
            StorageMode.LEGACY_RUNTIME -> {
                legacyPermissionLauncher.launch(
                    arrayOf(
                        Manifest.permission.READ_EXTERNAL_STORAGE,
                        Manifest.permission.WRITE_EXTERNAL_STORAGE,
                    ),
                )
            }

            StorageMode.ALL_FILES_ACCESS -> {
                try {
                    context.startActivity(
                        StoragePermissions.allFilesSettingsIntent(context.packageName),
                    )
                } catch (_: Throwable) {
                    try {
                        context.startActivity(
                            Intent(Settings.ACTION_MANAGE_ALL_FILES_ACCESS_PERMISSION),
                        )
                    } catch (_: Throwable) {
                        Toast.makeText(
                            context,
                            "Cannot open All Files Access settings",
                            Toast.LENGTH_LONG,
                        ).show()
                    }
                }
            }
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            notificationPermissionLauncher.launch(Manifest.permission.POST_NOTIFICATIONS)
        }
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Text(
            text = "Beets Android Smoke",
            style = MaterialTheme.typography.headlineSmall,
        )

        Card(modifier = Modifier.fillMaxWidth()) {
            Column(
                modifier = Modifier.padding(16.dp),
                verticalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                Text(
                    text = "Device & Permission",
                    style = MaterialTheme.typography.titleMedium,
                )
                Text(
                    text = "SDK ${Build.VERSION.SDK_INT} · ABI $abi · Flavor ${BuildConfig.FLAVOR}",
                    style = MaterialTheme.typography.bodyMedium,
                )
                Text(
                    text = "Storage mode: ${
                        StoragePermissions.requiredMode(Build.VERSION.SDK_INT)
                    }",
                    style = MaterialTheme.typography.bodyMedium,
                )
                Text(
                    text = if (hasStorageAccess) {
                        "Storage access: GRANTED"
                    } else {
                        "Storage access: NOT GRANTED"
                    },
                    style = MaterialTheme.typography.bodyMedium,
                )
                Button(onClick = onGrantClick) {
                    Text("Grant storage access")
                }
            }
        }

        Card(modifier = Modifier.fillMaxWidth()) {
            Column(
                modifier = Modifier.padding(16.dp),
                verticalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                Text(
                    text = "Offline Self-Test",
                    style = MaterialTheme.typography.titleMedium,
                )
                Button(
                    onClick = {
                        dispatchAction(TaggingForegroundService.ACTION_SELF_TEST)
                    },
                    enabled = !serviceState.running,
                ) {
                    Text("Run Offline Self-Test")
                }
                serviceState.selfTestJson?.let { json ->
                    Text(
                        text = json,
                        fontFamily = FontFamily.Monospace,
                        style = MaterialTheme.typography.bodySmall,
                    )
                }
            }
        }

        Card(modifier = Modifier.fillMaxWidth()) {
            Column(
                modifier = Modifier.padding(16.dp),
                verticalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                Text(
                    text = "Live Folder Smoke Test",
                    style = MaterialTheme.typography.titleMedium,
                )
                OutlinedTextField(
                    value = folderPath,
                    onValueChange = { folderPath = it },
                    label = { Text("Folder path") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                OutlinedTextField(
                    value = releaseUrl,
                    onValueChange = { releaseUrl = it },
                    label = { Text("MusicBrainz /release/ URL (optional)") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Button(
                        onClick = {
                            dispatchAction(TaggingForegroundService.ACTION_FIND_MATCHES) { intent ->
                                intent.putExtra(
                                    TaggingForegroundService.EXTRA_FOLDER_PATH,
                                    folderPath.trim(),
                                )
                                if (releaseUrl.isNotBlank()) {
                                    intent.putExtra(
                                        TaggingForegroundService.EXTRA_SEARCH_ID,
                                        releaseUrl.trim(),
                                    )
                                }
                            }
                        },
                        enabled = !serviceState.running,
                    ) {
                        Text("Find Matches")
                    }
                    OutlinedButton(
                        onClick = { cancelAction() },
                        enabled = serviceState.running,
                    ) {
                        Text("Cancel")
                    }
                }
                if (topCandidate != null) {
                    Text(
                        text = "Top candidate: ${topCandidate.summary}",
                        style = MaterialTheme.typography.bodyMedium,
                    )
                    Button(
                        onClick = {
                            dispatchAction(TaggingForegroundService.ACTION_APPLY_MATCH) { intent ->
                                intent.putExtra(
                                    TaggingForegroundService.EXTRA_FOLDER_PATH,
                                    folderPath.trim(),
                                )
                                intent.putExtra(
                                    TaggingForegroundService.EXTRA_MATCH_JSON,
                                    topCandidate.payloadJson,
                                )
                                topCandidate.coverUrl?.let {
                                    intent.putExtra(
                                        TaggingForegroundService.EXTRA_COVER_URL,
                                        it,
                                    )
                                }
                            }
                        },
                        enabled = !serviceState.running,
                    ) {
                        Text("Apply in Foreground Service")
                    }
                }
                serviceState.progress?.let { progress ->
                    Text(
                        text = "Progress: ${progress.done}/${progress.total} ${progress.currentPath}",
                        style = MaterialTheme.typography.bodySmall,
                    )
                    if (progress.total > 0) {
                        LinearProgressIndicator(
                            progress = {
                                progress.done.toFloat() / progress.total.toFloat()
                            },
                            modifier = Modifier.fillMaxWidth(),
                        )
                    } else {
                        LinearProgressIndicator(modifier = Modifier.fillMaxWidth())
                    }
                }
                if (serviceState.running) {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        CircularProgressIndicator(modifier = Modifier.size(20.dp))
                        Text(
                            text = "Working in foreground service…",
                            style = MaterialTheme.typography.bodyMedium,
                        )
                    }
                }
                serviceState.error?.let { error ->
                    Text(
                        text = "Error: $error",
                        color = MaterialTheme.colorScheme.error,
                        style = MaterialTheme.typography.bodyMedium,
                    )
                }
                serviceState.errorStackTrace?.let { trace ->
                    Text(
                        text = "Error stack trace",
                        style = MaterialTheme.typography.titleSmall,
                    )
                    Text(
                        text = trace,
                        fontFamily = FontFamily.Monospace,
                        style = MaterialTheme.typography.bodySmall,
                    )
                }
                serviceState.coverStatus?.let { status ->
                    Text(
                        text = "Cover: $status",
                        style = MaterialTheme.typography.bodySmall,
                    )
                }
                serviceState.mediaStoreStatus?.let { status ->
                    Text(
                        text = "MediaStore: $status",
                        style = MaterialTheme.typography.bodySmall,
                    )
                }
                serviceState.diagnosticsStatus?.let { status ->
                    Text(
                        text = "Diagnostics file: $status",
                        style = MaterialTheme.typography.bodySmall,
                    )
                }
                serviceState.lastJson?.let { json ->
                    Text(
                        text = "Last JSON",
                        style = MaterialTheme.typography.titleSmall,
                    )
                    Text(
                        text = json,
                        fontFamily = FontFamily.Monospace,
                        style = MaterialTheme.typography.bodySmall,
                    )
                }
            }
        }

        Card(modifier = Modifier.fillMaxWidth()) {
            Column(
                modifier = Modifier.padding(16.dp),
                verticalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                Text(
                    text = "Diagnostics",
                    style = MaterialTheme.typography.titleMedium,
                )
                Button(
                    onClick = {
                        DiagnosticsStore.appendServiceLog(
                            context.applicationContext,
                            "Copy Diagnostics tapped from UI",
                        )
                        val report = DiagnosticsCollector.buildMarkdown(
                            context.applicationContext,
                            TaggingForegroundService.state.value,
                            hasStorageAccess,
                            TaggingForegroundService.state.value.bridgeLogTail,
                        )
                        DiagnosticsStore.writeDiagnostics(
                            context.applicationContext,
                            report,
                        )
                        val clipboard = context.getSystemService(
                            Context.CLIPBOARD_SERVICE,
                        ) as ClipboardManager
                        clipboard.setPrimaryClip(
                            ClipData.newPlainText("Beets diagnostics", report),
                        )
                        Toast.makeText(
                            context,
                            "Diagnostics copied + latest.md saved",
                            Toast.LENGTH_SHORT,
                        ).show()
                    },
                ) {
                    Text("Copy Diagnostics")
                }
            }
        }
    }
}
