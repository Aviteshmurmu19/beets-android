package com.beetsandroid.diagnostics

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class DiagnosticsTest {
    @Test
    fun formatThrowableIncludesMessageAndCauseStack() {
        val error = IllegalStateException(
            "outer boom",
            IllegalArgumentException("inner cause"),
        )
        val text = Diagnostics.formatThrowable(error)
        assertTrue(text.contains("IllegalStateException: outer boom"))
        assertTrue(text.contains("Caused by: java.lang.IllegalArgumentException: inner cause"))
        assertTrue(text.contains("DiagnosticsTest"))
    }

    @Test
    fun tailLinesKeepsLastLinesAndNormalizesCrlf() {
        assertEquals("c\nd", Diagnostics.tailLines("a\r\nb\nc\nd\n", 2))
        assertEquals("", Diagnostics.tailLines("", 5))
        assertEquals("a\nb", Diagnostics.tailLines("a\nb", 5))
        assertEquals("", Diagnostics.tailLines("a\nb", 0))
    }

    @Test
    fun combineErrorWithTracebackAppendsPythonTracebackWhenPresent() {
        val combined = Diagnostics.combineErrorWithTraceback(
            "RuntimeError: runtime boom",
            "Traceback (most recent call last):\n  File \"api.py\", line 1\nRuntimeError: runtime boom",
        )
        assertTrue(combined.contains("RuntimeError: runtime boom"))
        assertTrue(combined.contains("Python traceback:"))
        assertTrue(combined.contains("Traceback (most recent call last):"))
        assertTrue(combined.contains("File \"api.py\""))
        assertEquals("plain error", Diagnostics.combineErrorWithTraceback("plain error", null))
        assertEquals("plain error", Diagnostics.combineErrorWithTraceback("plain error", "   "))
    }

    @Test
    fun formatBytesUsesHumanReadableUnits() {
        assertEquals("0 B", Diagnostics.formatBytes(0))
        assertEquals("512 B", Diagnostics.formatBytes(512))
        assertEquals("1.5 KiB", Diagnostics.formatBytes(1536))
        assertEquals("2.0 MiB", Diagnostics.formatBytes(2L * 1024 * 1024))
        assertEquals("n/a", Diagnostics.formatBytes(-1))
    }

    @Test
    fun nowIsoTimestampMatchesUtcFormat() {
        val timestamp = Diagnostics.nowIsoTimestamp()
        assertTrue(
            Regex("\\d{4}-\\d{2}-\\d{2}T\\d{2}:\\d{2}:\\d{2}\\.\\d{3}Z")
                .matches(timestamp),
        )
    }

    @Test
    fun renderMarkdownIncludesAllDiagnosticSections() {
        val snapshot = DiagnosticsSnapshot(
            timestamp = "2026-12-17T00:00:00.000Z",
            sdkInt = 24,
            device = "motorola Moto G (4)",
            abi = "armeabi-v7a",
            flavor = "legacyV7a",
            storageMode = "LEGACY_RUNTIME",
            storageAccessGranted = true,
            lastUpdatedAt = "2026-12-17T00:00:01.000Z",
            lastAction = "com.beetsandroid.action.APPLY_MATCH",
            running = false,
            progressText = "9/9 /storage/emulated/0/Music/To_Convert/Thriller 1982/09.mp3",
            error = "PermissionError: boom",
            errorStackTrace = "java.lang.IllegalStateException: boom\n\tat com.beetsandroid.X.y(X.kt:1)",
            coverStatus = "downloaded 123 B -> jpeg 45 B",
            mediaStoreStatus = "requested MediaScanner.scanFile for 9 path(s)",
            selfTestJson = "{\"ok\": true}",
            lastRunJson = "{\"tagged\": [\"a.mp3\"]}",
            lastJson = "{\"tagged\": [\"a.mp3\"]}",
            serviceLogTail = "2026-12-17T00:00:00.000Z action=APPLY started",
            pythonBridgeLog = "{\"record\": {\"message\": \"bridge\"}}",
            pythonBridgeLogPath = "/data/user/0/com.beetsandroid/cache/beets_bridge/logs/bridge.jsonl",
            serviceLogPath = "/data/user/0/com.beetsandroid/files/logs/service.log",
            diagnosticsPaths = listOf(
                "external: /storage/emulated/0/Android/data/com.beetsandroid/files/diagnostics/latest.md",
            ),
            directoriesReport = "- cacheDir: /data/user/0/com.beetsandroid/cache (free 1.0 GiB)",
        )
        val markdown = Diagnostics.renderMarkdown(snapshot)
        assertTrue(markdown.startsWith("# Beets Android Smoke Diagnostics"))
        for (needle in listOf(
            "SDK_INT: 24",
            "Device: motorola Moto G (4)",
            "ABI: armeabi-v7a",
            "Flavor: legacyV7a",
            "Storage mode: LEGACY_RUNTIME",
            "Storage access granted: true",
            "## Directories & Free Space",
            "## Error Stack Trace",
            "at com.beetsandroid.X.y(X.kt:1)",
            "## Cover Status",
            "downloaded 123 B -> jpeg 45 B",
            "## MediaStore Status",
            "requested MediaScanner.scanFile for 9 path(s)",
            "## Self-test JSON",
            "{\"ok\": true}",
            "## Last run JSON",
            "## Service Log Tail",
            "action=APPLY started",
            "## Python Bridge Log Tail",
            "\"message\": \"bridge\"",
            "latest.md",
        )) {
            assertTrue("missing: $needle", markdown.contains(needle))
        }
    }
}
