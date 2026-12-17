package com.beetsandroid.diagnostics

import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.TimeZone

/**
 * Pure (Android-free) diagnostics snapshot and Markdown renderer.
 * Kept free of Android imports so it can be unit-tested on the JVM.
 */
data class DiagnosticsSnapshot(
    val timestamp: String,
    val sdkInt: Int,
    val device: String,
    val abi: String,
    val flavor: String,
    val storageMode: String,
    val storageAccessGranted: Boolean,
    val lastUpdatedAt: String?,
    val lastAction: String?,
    val running: Boolean,
    val progressText: String?,
    val error: String?,
    val errorStackTrace: String?,
    val coverStatus: String?,
    val mediaStoreStatus: String?,
    val selfTestJson: String?,
    val lastRunJson: String?,
    val lastJson: String?,
    val serviceLogTail: String,
    val pythonBridgeLog: String,
    val pythonBridgeLogPath: String,
    val serviceLogPath: String,
    val diagnosticsPaths: List<String>,
    val directoriesReport: String,
)

object Diagnostics {
    fun nowIsoTimestamp(): String {
        val formatter = SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss.SSS'Z'", Locale.US)
        formatter.timeZone = TimeZone.getTimeZone("UTC")
        return formatter.format(Date())
    }

    fun formatThrowable(t: Throwable): String = t.stackTraceToString()

    fun combineErrorWithTraceback(primary: String, traceback: String?): String {
        val base = primary.trim()
        val trace = traceback?.trim()?.takeIf { it.isNotEmpty() } ?: return base
        return "$base\nPython traceback:\n$trace"
    }

    fun tailLines(text: String, maxLines: Int): String {
        if (maxLines <= 0) {
            return ""
        }
        val normalized = text.replace("\r\n", "\n").replace('\r', '\n')
        if (normalized.isEmpty()) {
            return ""
        }
        val lines = normalized.split('\n')
        val effective = if (lines.isNotEmpty() && lines.last().isEmpty()) {
            lines.dropLast(1)
        } else {
            lines
        }
        if (effective.isEmpty()) {
            return ""
        }
        return effective.takeLast(maxLines).joinToString("\n")
    }

    fun formatBytes(bytes: Long): String {
        if (bytes < 0) {
            return "n/a"
        }
        if (bytes < 1024L) {
            return "$bytes B"
        }
        val units = listOf("KiB", "MiB", "GiB", "TiB")
        var value = bytes.toDouble() / 1024.0
        var index = 0
        while (value >= 1024.0 && index < units.lastIndex) {
            value /= 1024.0
            index += 1
        }
        return String.format(Locale.US, "%.1f %s", value, units[index])
    }

    fun renderMarkdown(snapshot: DiagnosticsSnapshot): String = buildString {
        appendLine("# Beets Android Smoke Diagnostics")
        appendLine()
        appendLine("- Generated (UTC): ${snapshot.timestamp}")
        appendLine("- Last updated (UTC): ${snapshot.lastUpdatedAt ?: "(never)"}")
        appendLine("- SDK_INT: ${snapshot.sdkInt}")
        appendLine("- Device: ${snapshot.device}")
        appendLine("- ABI: ${snapshot.abi}")
        appendLine("- Flavor: ${snapshot.flavor}")
        appendLine("- Storage mode: ${snapshot.storageMode}")
        appendLine("- Storage access granted: ${snapshot.storageAccessGranted}")
        appendLine("- Last action: ${snapshot.lastAction ?: "(none)"}")
        appendLine("- Running: ${snapshot.running}")
        appendLine("- Progress: ${snapshot.progressText ?: "(none)"}")
        appendLine()
        appendSection("Directories & Free Space", snapshot.directoriesReport, "text")
        appendSection(
            "Service State",
            buildString {
                appendLine("- error: ${snapshot.error ?: "(none)"}")
                appendLine("- coverStatus: ${snapshot.coverStatus ?: "(none)"}")
                appendLine("- mediaStoreStatus: ${snapshot.mediaStoreStatus ?: "(none)"}")
            },
            "text",
        )
        appendSection("Last Error", snapshot.error ?: "none", "text")
        appendSection("Error Stack Trace", snapshot.errorStackTrace, "text")
        appendSection("Cover Status", snapshot.coverStatus ?: "(not recorded)", "text")
        appendSection("MediaStore Status", snapshot.mediaStoreStatus ?: "(not recorded)", "text")
        appendSection("Self-test JSON", snapshot.selfTestJson, "json")
        appendSection("Last run JSON", snapshot.lastRunJson, "json")
        appendSection("Last JSON", snapshot.lastJson, "json")
        appendSection(
            "Service Log Tail (${snapshot.serviceLogPath})",
            snapshot.serviceLogTail,
            "text",
        )
        appendSection(
            "Python Bridge Log Tail (${snapshot.pythonBridgeLogPath})",
            snapshot.pythonBridgeLog,
            "text",
        )
        appendLine("## Diagnostics Output Paths")
        appendLine()
        if (snapshot.diagnosticsPaths.isEmpty()) {
            appendLine("- (none)")
        } else {
            snapshot.diagnosticsPaths.forEach { appendLine("- $it") }
        }
        appendLine()
    }

    private fun StringBuilder.appendSection(
        title: String,
        body: String?,
        language: String,
    ) {
        appendLine("## $title")
        appendLine()
        val content = body?.takeIf { it.isNotBlank() } ?: "(none)"
        appendLine("```$language")
        appendLine(content.trimEnd())
        appendLine("```")
        appendLine()
    }
}
