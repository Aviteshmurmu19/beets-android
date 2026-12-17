package com.beetsandroid.diagnostics

import android.content.Context
import android.os.Build
import com.beetsandroid.BuildConfig
import com.beetsandroid.os.StoragePermissions
import com.beetsandroid.service.ServiceState

/** Collects device/filesystem/service state into the persistent diagnostics report. */
object DiagnosticsCollector {
    fun snapshot(
        context: Context,
        state: ServiceState,
        hasStorageAccess: Boolean,
        pythonBridgeLog: String?,
        nowIso: String = Diagnostics.nowIsoTimestamp(),
    ): DiagnosticsSnapshot {
        val appContext = context.applicationContext
        val progressText = state.progress?.let {
            "${it.done}/${it.total} ${it.currentPath}"
        }
        val diagnosticsPaths = ArrayList<String>()
        DiagnosticsStore.externalDiagnosticsFile(appContext)?.let {
            diagnosticsPaths.add("external: ${it.absolutePath}")
        }
        diagnosticsPaths.add(
            "internal: ${DiagnosticsStore.internalDiagnosticsFile(appContext).absolutePath}",
        )
        diagnosticsPaths.add(
            "serviceLog: ${DiagnosticsStore.serviceLogFile(appContext).absolutePath}",
        )
        diagnosticsPaths.add(
            "pythonBridgeLog: ${DiagnosticsStore.bridgeLogPath(appContext)}",
        )
        return DiagnosticsSnapshot(
            timestamp = nowIso,
            sdkInt = Build.VERSION.SDK_INT,
            device = "${Build.MANUFACTURER} ${Build.MODEL}",
            abi = Build.SUPPORTED_ABIS.firstOrNull() ?: "unknown",
            flavor = BuildConfig.FLAVOR,
            storageMode = StoragePermissions.requiredMode(Build.VERSION.SDK_INT).name,
            storageAccessGranted = hasStorageAccess,
            lastUpdatedAt = state.lastUpdatedAt,
            lastAction = state.lastAction,
            running = state.running,
            progressText = progressText,
            error = state.error,
            errorStackTrace = state.errorStackTrace,
            coverStatus = state.coverStatus,
            mediaStoreStatus = state.mediaStoreStatus,
            selfTestJson = state.selfTestJson,
            lastRunJson = state.lastRunJson,
            lastJson = state.lastJson,
            serviceLogTail = DiagnosticsStore.readServiceLogTail(appContext),
            pythonBridgeLog = pythonBridgeLog
                ?: state.bridgeLogTail
                ?: "(not collected)",
            pythonBridgeLogPath = DiagnosticsStore.bridgeLogPath(appContext),
            serviceLogPath = DiagnosticsStore.serviceLogFile(appContext).absolutePath,
            diagnosticsPaths = diagnosticsPaths,
            directoriesReport = DiagnosticsStore.directoriesAndFreeSpace(appContext),
        )
    }

    fun buildMarkdown(
        context: Context,
        state: ServiceState,
        hasStorageAccess: Boolean,
        pythonBridgeLog: String?,
        nowIso: String = Diagnostics.nowIsoTimestamp(),
    ): String = Diagnostics.renderMarkdown(
        snapshot(context, state, hasStorageAccess, pythonBridgeLog, nowIso),
    )

    fun persist(
        context: Context,
        state: ServiceState,
        hasStorageAccess: Boolean,
        pythonBridgeLog: String?,
        nowIso: String = Diagnostics.nowIsoTimestamp(),
    ): String {
        val markdown = buildMarkdown(
            context,
            state,
            hasStorageAccess,
            pythonBridgeLog,
            nowIso,
        )
        return DiagnosticsStore.writeDiagnostics(context.applicationContext, markdown)
    }
}
