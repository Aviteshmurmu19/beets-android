package com.beetsandroid.diagnostics

import android.content.Context
import android.os.StatFs
import android.util.Log
import java.io.File

/**
 * Persistent service log (`filesDir/logs/service.log`) and shared diagnostics
 * file (`getExternalFilesDir(null)/diagnostics/latest.md` + internal copy).
 */
object DiagnosticsStore {
    private const val TAG = "BeetsDiagnostics"
    private const val SERVICE_LOG_TAIL_LINES = 160
    private val lock = Any()

    fun serviceLogFile(context: Context): File =
        File(File(context.applicationContext.filesDir, "logs"), "service.log")

    fun internalDiagnosticsFile(context: Context): File =
        File(File(context.applicationContext.filesDir, "diagnostics"), "latest.md")

    fun externalDiagnosticsFile(context: Context): File? =
        context.applicationContext.getExternalFilesDir(null)
            ?.let { File(File(it, "diagnostics"), "latest.md") }

    fun bridgeLogPath(context: Context): String =
        File(File(context.applicationContext.cacheDir, "beets_bridge"), "logs/bridge.jsonl")
            .absolutePath

    fun appendServiceLog(context: Context, message: String) {
        val appContext = context.applicationContext
        val timestamp = Diagnostics.nowIsoTimestamp()
        val prefixed = message.trimEnd()
            .split('\n')
            .joinToString("\n") { "$timestamp $it" }
        synchronized(lock) {
            try {
                val file = serviceLogFile(appContext)
                file.parentFile?.mkdirs()
                file.appendText(prefixed + "\n")
            } catch (t: Throwable) {
                Log.w(TAG, "service log append failed", t)
            }
        }
    }

    fun readServiceLogTail(
        context: Context,
        maxLines: Int = SERVICE_LOG_TAIL_LINES,
    ): String {
        synchronized(lock) {
            return try {
                val file = serviceLogFile(context.applicationContext)
                if (!file.isFile) {
                    "(no service log yet)"
                } else {
                    Diagnostics.tailLines(file.readText(), maxLines)
                        .ifBlank { "(service log empty)" }
                }
            } catch (t: Throwable) {
                "(service log read failed: ${t.javaClass.simpleName}: ${t.message})"
            }
        }
    }

    fun writeDiagnostics(context: Context, markdown: String): String {
        val appContext = context.applicationContext
        val targets = ArrayList<File>()
        externalDiagnosticsFile(appContext)?.let { targets.add(it) }
        targets.add(internalDiagnosticsFile(appContext))

        val results = ArrayList<String>()
        synchronized(lock) {
            for (file in targets) {
                if (writeAtomically(file, markdown)) {
                    results.add("ok: ${file.absolutePath}")
                } else {
                    results.add("FAILED: ${file.absolutePath}")
                }
            }
        }
        val status = results.joinToString("; ")
        appendServiceLog(appContext, "diagnostics written -> $status")
        return status
    }

    private fun writeAtomically(file: File, text: String): Boolean {
        return try {
            file.parentFile?.mkdirs()
            val tmp = File(file.parentFile, ".${file.name}.tmp")
            tmp.writeText(text)
            if (tmp.renameTo(file)) {
                return true
            }
            tmp.delete()
            file.writeText(text)
            true
        } catch (t: Throwable) {
            Log.w(TAG, "diagnostics write failed for ${file.absolutePath}", t)
            false
        }
    }

    fun directoriesAndFreeSpace(context: Context): String {
        val appContext = context.applicationContext
        val entries = ArrayList<Pair<File?, String>>()
        entries.add(appContext.cacheDir to "cacheDir")
        entries.add(appContext.filesDir to "filesDir")
        entries.add(appContext.getExternalFilesDir(null) to "externalFilesDir")
        entries.add(File("/storage/emulated/0") to "sharedStorageRoot")
        entries.add(File(appContext.cacheDir, "beets_bridge") to "bridgeCacheDir")
        entries.add(serviceLogFile(appContext) to "serviceLog")
        entries.add(internalDiagnosticsFile(appContext) to "internalDiagnostics")
        externalDiagnosticsFile(appContext)?.let { entries.add(it to "externalDiagnostics") }

        return entries.joinToString("\n") { (file, label) ->
            if (file == null) {
                "- $label: unavailable"
            } else {
                val free = freeBytes(file)
                "- $label: ${file.absolutePath} (free ${Diagnostics.formatBytes(free)})"
            }
        }
    }

    private fun freeBytes(file: File): Long {
        return try {
            var target: File? = file
            while (target != null && !target.exists()) {
                target = target.parentFile
            }
            if (target == null) {
                -1L
            } else {
                StatFs(target.absolutePath).availableBytes
            }
        } catch (_: Throwable) {
            -1L
        }
    }
}
