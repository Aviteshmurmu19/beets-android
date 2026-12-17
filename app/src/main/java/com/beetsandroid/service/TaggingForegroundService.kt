package com.beetsandroid.service

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import android.os.PowerManager
import android.util.Log
import androidx.core.app.NotificationCompat
import com.beetsandroid.diagnostics.Diagnostics
import com.beetsandroid.diagnostics.DiagnosticsCollector
import com.beetsandroid.diagnostics.DiagnosticsStore
import com.beetsandroid.diagnostics.ErrorReporting
import com.beetsandroid.diagnostics.FailureInfo
import com.beetsandroid.os.CoverDownscaler
import com.beetsandroid.os.MediaStoreNotifier
import com.beetsandroid.os.StoragePermissions
import com.chaquo.python.PyObject
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicInteger
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import org.json.JSONObject

data class ProgressInfo(
    val done: Int,
    val total: Int,
    val currentPath: String,
)

data class ServiceState(
    val running: Boolean = false,
    val progress: ProgressInfo? = null,
    val lastAction: String? = null,
    val lastJson: String? = null,
    val selfTestJson: String? = null,
    val lastRunJson: String? = null,
    val error: String? = null,
    val errorStackTrace: String? = null,
    val coverStatus: String? = null,
    val mediaStoreStatus: String? = null,
    val bridgeLogTail: String? = null,
    val diagnosticsStatus: String? = null,
    val lastUpdatedAt: String? = null,
)

/** SAM callback invoked from Python via Chaquopy as `progress_cb(done, total, path)`. */
fun interface ProgressCallback {
    fun onProgress(done: Int, total: Int, path: String)
}

/** SAM callback invoked from Python via Chaquopy as `cancel_check()`. */
fun interface CancelCheck {
    fun isCancelled(): Boolean
}

class TaggingForegroundService : Service() {
    private val worker = Executors.newSingleThreadExecutor()
    private val cancelRequested = AtomicBoolean(false)
    private val pendingTasks = AtomicInteger(0)

    @Volatile
    private var bridgeInitialized = false

    @Volatile
    private var activeWakeLock: PowerManager.WakeLock? = null

    private lateinit var bridgeCacheDir: File

    override fun onCreate() {
        super.onCreate()
        bridgeCacheDir = File(cacheDir, "beets_bridge").apply { mkdirs() }
        createNotificationChannel()
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        val action = intent?.action
        if (action == null) {
            stopSelf(startId)
            return START_NOT_STICKY
        }
        if (action == ACTION_CANCEL) {
            cancelRequested.set(true)
            DiagnosticsStore.appendServiceLog(
                applicationContext,
                "ACTION_CANCEL requested (running=${_state.value.running})",
            )
            if (!_state.value.running) {
                stopSelf(startId)
            }
            return START_NOT_STICKY
        }

        startForegroundCompat(buildNotification("Beets Android", "Running smoke action"))
        cancelRequested.set(false)
        pendingTasks.incrementAndGet()
        val now = Diagnostics.nowIsoTimestamp()
        _state.update {
            it.copy(
                running = true,
                progress = null,
                lastAction = action,
                error = null,
                errorStackTrace = null,
                coverStatus = null,
                mediaStoreStatus = null,
                lastUpdatedAt = now,
            )
        }
        DiagnosticsStore.appendServiceLog(
            applicationContext,
            "ACTION requested: $action pending=${pendingTasks.get()}",
        )

        worker.execute {
            val wakeLock = acquireWakeLock()
            var api: PyObject? = null
            try {
                DiagnosticsStore.appendServiceLog(
                    applicationContext,
                    "action=$action started",
                )
                api = ensureBridge()
                _state.update {
                    it.copy(lastUpdatedAt = Diagnostics.nowIsoTimestamp())
                }
                when (action) {
                    ACTION_SELF_TEST -> handleSelfTest(api)
                    ACTION_FIND_MATCHES -> handleFindMatches(api, intent)
                    ACTION_APPLY_MATCH -> handleApplyMatch(api, intent)
                    else -> failAction("Unknown action: $action")
                }
            } catch (t: Throwable) {
                val message = t.message?.takeIf { it.isNotBlank() } ?: t.javaClass.simpleName
                val trace = Diagnostics.formatThrowable(t)
                val nowError = Diagnostics.nowIsoTimestamp()
                _state.update {
                    it.copy(
                        running = false,
                        progress = null,
                        error = message,
                        errorStackTrace = trace,
                        lastUpdatedAt = nowError,
                    )
                }
                DiagnosticsStore.appendServiceLog(
                    applicationContext,
                    "action=$action FAILED: $message\n$trace",
                )
            } finally {
                try {
                    val bridgeLog = api?.let { collectBridgeLog(it) }
                    val current = _state.value
                    val bridgeLogToUse = bridgeLog ?: current.bridgeLogTail
                    val nowDone = Diagnostics.nowIsoTimestamp()
                    val snapshotState = current.copy(
                        bridgeLogTail = bridgeLogToUse,
                        lastUpdatedAt = nowDone,
                    )
                    val status = DiagnosticsCollector.persist(
                        applicationContext,
                        snapshotState,
                        StoragePermissions.hasAccess(applicationContext),
                        bridgeLogToUse,
                        nowDone,
                    )
                    _state.update {
                        it.copy(
                            bridgeLogTail = bridgeLogToUse,
                            diagnosticsStatus = status,
                            lastUpdatedAt = nowDone,
                        )
                    }
                    DiagnosticsStore.appendServiceLog(
                        applicationContext,
                        "action=$action diagnostics persisted -> $status",
                    )
                } catch (t: Throwable) {
                    DiagnosticsStore.appendServiceLog(
                        applicationContext,
                        "action=$action diagnostics persist FAILED: ${t.message}\n" +
                            Diagnostics.formatThrowable(t),
                    )
                }
                releaseWakeLock(wakeLock)
                if (pendingTasks.decrementAndGet() <= 0) {
                    stopForegroundCompat()
                    stopSelf()
                }
            }
        }
        return START_NOT_STICKY
    }

    override fun onDestroy() {
        DiagnosticsStore.appendServiceLog(applicationContext, "service onDestroy")
        cancelRequested.set(true)
        releaseWakeLock(activeWakeLock)
        worker.shutdownNow()
        super.onDestroy()
    }

    @Synchronized
    private fun ensureBridge(): PyObject {
        if (!Python.isStarted()) {
            Python.start(AndroidPlatform(applicationContext))
        }
        val api = Python.getInstance().getModule("beets_bridge.api")
        if (!bridgeInitialized) {
            if (!bridgeCacheDir.exists()) {
                bridgeCacheDir.mkdirs()
            }
            val initJson = api.callAttr(
                "init_bridge",
                bridgeCacheDir.absolutePath,
                USER_AGENT,
            ).toString()
            var initError: String? = null
            try {
                val initResult = JSONObject(initJson)
                if (!initResult.optBoolean("ok", false)) {
                    val errorText = initResult.optString("error")
                        .takeIf { it.isNotBlank() }
                        ?: initJson
                    val pyTraceback = if (
                        initResult.has("traceback") && !initResult.isNull("traceback")
                    ) {
                        initResult.optString("traceback")
                    } else {
                        null
                    }
                    initError = Diagnostics.combineErrorWithTraceback(
                        errorText,
                        pyTraceback,
                    )
                }
            } catch (_: Throwable) {
                initError = initJson
            }
            if (initError != null) {
                throw IllegalStateException("init_bridge failed: $initError")
            }
            bridgeInitialized = true
            DiagnosticsStore.appendServiceLog(
                applicationContext,
                "bridge initialized (cache=${bridgeCacheDir.absolutePath})",
            )
        }
        return api
    }

    private fun failAction(message: String) {
        val trace = Diagnostics.formatThrowable(IllegalStateException(message))
        val now = Diagnostics.nowIsoTimestamp()
        _state.update {
            it.copy(
                running = false,
                progress = null,
                error = message,
                errorStackTrace = trace,
                lastUpdatedAt = now,
            )
        }
        DiagnosticsStore.appendServiceLog(
            applicationContext,
            "action failed: $message\n$trace",
        )
    }

    private fun handleSelfTest(api: PyObject) {
        val json = api.callAttr("run_self_test", bridgeCacheDir.absolutePath).toString()
        val fields = extractJsonFailureFields(json)
        val ok = try {
            JSONObject(json).optBoolean("ok", false)
        } catch (_: Throwable) {
            false
        }
        val failure = ErrorReporting.selfTestFailure(
            ok,
            fields.error,
            fields.stackTrace,
        )
        DiagnosticsStore.appendServiceLog(
            applicationContext,
            "self_test completed ok=$ok bytes=${json.length}",
        )
        if (failure != null) {
            DiagnosticsStore.appendServiceLog(
                applicationContext,
                "self_test error: ${failure.message}\n${failure.stackTrace.orEmpty()}",
            )
        }
        val now = Diagnostics.nowIsoTimestamp()
        _state.update {
            it.copy(
                running = false,
                progress = null,
                selfTestJson = json,
                lastJson = json,
                error = ErrorReporting.combineMessages(it.error, failure?.message),
                errorStackTrace = ErrorReporting.combineStackTraces(
                    it.errorStackTrace,
                    failure?.stackTrace,
                ),
                lastUpdatedAt = now,
            )
        }
    }

    private fun handleFindMatches(api: PyObject, intent: Intent) {
        val folderPath = intent.getStringExtra(EXTRA_FOLDER_PATH)?.trim().orEmpty()
        if (folderPath.isEmpty()) {
            failAction("Folder path is empty")
            return
        }
        if (!File(folderPath).isDirectory) {
            failAction("Folder not found: $folderPath")
            return
        }

        val inspectJson = api.callAttr("inspect_folder", folderPath).toString()
        val paths = extractAudioPaths(inspectJson)
        if (paths.isEmpty()) {
            val message = "No readable audio files in $folderPath"
            val now = Diagnostics.nowIsoTimestamp()
            _state.update {
                it.copy(
                    running = false,
                    lastJson = inspectJson,
                    lastRunJson = inspectJson,
                    error = message,
                    errorStackTrace = Diagnostics.formatThrowable(
                        IllegalStateException(message),
                    ),
                    lastUpdatedAt = now,
                )
            }
            DiagnosticsStore.appendServiceLog(applicationContext, message)
            return
        }

        _state.update { it.copy(progress = ProgressInfo(0, paths.size, "Searching MusicBrainz")) }
        val searchId = normalizeSearchId(intent.getStringExtra(EXTRA_SEARCH_ID))
        DiagnosticsStore.appendServiceLog(
            applicationContext,
            "find_matches folder=$folderPath paths=${paths.size} search_id=${searchId ?: "(none)"}",
        )
        val result = api.callAttr(
            "find_matches",
            paths.toTypedArray(),
            searchId,
            null,
            null,
            false,
        ).toString()
        DiagnosticsStore.appendServiceLog(
            applicationContext,
            "find_matches completed bytes=${result.length}",
        )
        val fields = extractJsonFailureFields(result)
        val failure = ErrorReporting.findMatchesFailure(
            fields.error,
            fields.stackTrace,
        )
        if (failure != null) {
            DiagnosticsStore.appendServiceLog(
                applicationContext,
                "find_matches error: ${failure.message}\n${failure.stackTrace.orEmpty()}",
            )
        }
        val now = Diagnostics.nowIsoTimestamp()
        _state.update {
            it.copy(
                running = false,
                progress = null,
                lastJson = result,
                lastRunJson = result,
                error = ErrorReporting.combineMessages(it.error, failure?.message),
                errorStackTrace = ErrorReporting.combineStackTraces(
                    it.errorStackTrace,
                    failure?.stackTrace,
                ),
                lastUpdatedAt = now,
            )
        }
    }

    private fun handleApplyMatch(api: PyObject, intent: Intent) {
        val rawMatch = intent.getStringExtra(EXTRA_MATCH_JSON)?.trim().orEmpty()
        if (rawMatch.isEmpty()) {
            failAction("No match candidate selected")
            return
        }
        val payloadJson = normalizeMatchPayload(rawMatch)
        val paths = resolveApplyPaths(api, intent, payloadJson)
        if (paths.isEmpty()) {
            failAction("No audio paths to apply")
            return
        }

        val coverResolution = downloadAndDownscaleCover(
            intent.getStringExtra(EXTRA_COVER_URL),
        )
        val coverBytes = coverResolution.bytes
        val coverFailure = coverResolution.failure
        val coverNow = Diagnostics.nowIsoTimestamp()
        _state.update {
            it.copy(
                coverStatus = coverResolution.status,
                error = ErrorReporting.combineMessages(it.error, coverFailure?.message),
                errorStackTrace = ErrorReporting.combineStackTraces(
                    it.errorStackTrace,
                    coverFailure?.stackTrace,
                ),
                lastUpdatedAt = coverNow,
            )
        }
        DiagnosticsStore.appendServiceLog(
            applicationContext,
            "cover: ${coverResolution.status}",
        )
        if (coverFailure != null) {
            DiagnosticsStore.appendServiceLog(
                applicationContext,
                "cover error: ${coverFailure.message}\n${coverFailure.stackTrace.orEmpty()}",
            )
        }
        val coverPy = coverBytes?.let {
            Python.getInstance().getModule("builtins").callAttr("bytes", it)
        }
        val progressCallback = object : ProgressCallback {
            override fun onProgress(done: Int, total: Int, path: String) {
                _state.update { state ->
                    state.copy(progress = ProgressInfo(done, total, path))
                }
                DiagnosticsStore.appendServiceLog(
                    applicationContext,
                    "apply progress $done/$total $path",
                )
            }
        }
        val cancelCheck = object : CancelCheck {
            override fun isCancelled(): Boolean = cancelRequested.get()
        }

        _state.update { it.copy(progress = ProgressInfo(0, paths.size, "Applying tags")) }
        DiagnosticsStore.appendServiceLog(
            applicationContext,
            "apply_match started paths=${paths.size} cover=${coverBytes?.size ?: 0}B",
        )
        val result = api.callAttr(
            "apply_match",
            paths.toTypedArray(),
            payloadJson,
            coverPy,
            false,
            progressCallback,
            cancelCheck,
        ).toString()
        val applySummary = summarizeApplyResult(result)
        DiagnosticsStore.appendServiceLog(
            applicationContext,
            "apply_match result: $applySummary",
        )
        val applyFailure = extractApplyFailure(result)
        if (applyFailure != null) {
            DiagnosticsStore.appendServiceLog(
                applicationContext,
                "apply_match error: ${applyFailure.message}\n" +
                    applyFailure.stackTrace.orEmpty(),
            )
        }
        val mediaStoreResolution = notifyMediaStore(result)
        DiagnosticsStore.appendServiceLog(
            applicationContext,
            "mediastore: ${mediaStoreResolution.status}",
        )
        if (mediaStoreResolution.failure != null) {
            DiagnosticsStore.appendServiceLog(
                applicationContext,
                "mediastore error: ${mediaStoreResolution.failure.message}\n" +
                    mediaStoreResolution.failure.stackTrace.orEmpty(),
            )
        }
        val now = Diagnostics.nowIsoTimestamp()
        _state.update {
            val combinedError = ErrorReporting.combineMessages(
                ErrorReporting.combineMessages(it.error, applyFailure?.message),
                mediaStoreResolution.failure?.message,
            )
            val combinedStackTrace = ErrorReporting.combineStackTraces(
                ErrorReporting.combineStackTraces(
                    it.errorStackTrace,
                    applyFailure?.stackTrace,
                ),
                mediaStoreResolution.failure?.stackTrace,
            )
            it.copy(
                running = false,
                progress = null,
                lastJson = result,
                lastRunJson = result,
                mediaStoreStatus = mediaStoreResolution.status,
                error = combinedError,
                errorStackTrace = combinedStackTrace,
                lastUpdatedAt = now,
            )
        }
    }

    private fun summarizeApplyResult(resultJson: String): String {
        return try {
            val obj = JSONObject(resultJson)
            val tagged = obj.optJSONArray("tagged")?.length() ?: 0
            val skipped = obj.optJSONArray("skipped")?.length() ?: 0
            val errors = obj.optJSONArray("errors")?.length() ?: 0
            val cancelled = obj.optBoolean("cancelled", false)
            "tagged=$tagged skipped=$skipped errors=$errors cancelled=$cancelled " +
                "bytes=${resultJson.length}"
        } catch (_: Throwable) {
            "unparseable result bytes=${resultJson.length}"
        }
    }

    private data class JsonFailureFields(
        val error: String?,
        val stackTrace: String?,
    )

    private fun extractJsonFailureFields(json: String): JsonFailureFields {
        return try {
            val obj = JSONObject(json)
            val error = if (obj.has("error") && !obj.isNull("error")) {
                obj.optString("error").trim().takeIf { it.isNotEmpty() }
            } else {
                null
            }
            val traces = ArrayList<String>()
            if (obj.has("traceback") && !obj.isNull("traceback")) {
                obj.optString("traceback").trim()
                    .takeIf { it.isNotEmpty() }
                    ?.let { traces.add(it) }
            }
            val array = obj.optJSONArray("tracebacks")
            if (array != null) {
                for (index in 0 until array.length()) {
                    if (array.isNull(index)) {
                        continue
                    }
                    val value = array.optString(index).trim()
                    if (value.isNotEmpty()) {
                        traces.add(value)
                    }
                }
            }
            JsonFailureFields(
                error,
                traces.takeIf { it.isNotEmpty() }?.joinToString("\n\n"),
            )
        } catch (_: Throwable) {
            JsonFailureFields(null, null)
        }
    }

    private fun extractApplyFailure(resultJson: String): FailureInfo? {
        return try {
            val root = JSONObject(resultJson)
            val errors = root.optJSONArray("errors") ?: return null
            if (errors.length() == 0) {
                return null
            }
            val details = ArrayList<String>(errors.length())
            val traces = ArrayList<String>()
            for (index in 0 until errors.length()) {
                if (errors.isNull(index)) {
                    details.add("unknown error")
                    continue
                }
                val entry = errors.optJSONObject(index)
                if (entry == null) {
                    details.add(errors.optString(index).ifBlank { "unknown error" })
                    continue
                }
                val path = if (entry.has("path") && !entry.isNull("path")) {
                    entry.optString("path").trim().takeIf { it.isNotEmpty() }
                } else {
                    null
                }
                val message = if (entry.has("error") && !entry.isNull("error")) {
                    entry.optString("error").trim().takeIf { it.isNotEmpty() }
                } else {
                    null
                }
                details.add(
                    when {
                        path != null && message != null -> "$path: $message"
                        message != null -> message
                        path != null -> "error for $path"
                        else -> "unknown error"
                    },
                )
                if (entry.has("traceback") && !entry.isNull("traceback")) {
                    entry.optString("traceback").trim()
                        .takeIf { it.isNotEmpty() }
                        ?.let { traces.add(it) }
                }
            }
            val tagged = root.optJSONArray("tagged")?.length() ?: 0
            ErrorReporting.applyFailures(
                tagged,
                details,
                traces.takeIf { it.isNotEmpty() }?.joinToString("\n\n"),
            )
        } catch (_: Throwable) {
            FailureInfo(
                "apply_match result unreadable: ${resultJson.take(200)}",
                null,
            )
        }
    }

    private fun collectBridgeLog(api: PyObject): String {
        return try {
            val raw = api.callAttr(
                "get_bridge_log",
                bridgeCacheDir.absolutePath,
                BRIDGE_LOG_MAX_LINES,
            ).toString()
            extractBridgeLog(raw)
        } catch (t: Throwable) {
            "(get_bridge_log unavailable: ${t.javaClass.simpleName}: ${t.message})"
        }
    }

    private fun extractBridgeLog(raw: String): String {
        val trimmed = raw.trim()
        if (trimmed.isEmpty()) {
            return "(bridge log empty)"
        }
        return try {
            if (trimmed.startsWith("{")) {
                val obj = JSONObject(trimmed)
                val error = obj.optString("error").takeIf { it.isNotBlank() && !obj.isNull("error") }
                for (key in listOf("tail", "text", "log", "content", "entries")) {
                    if (obj.has(key) && !obj.isNull(key)) {
                        val value = obj.optJSONArray(key)
                        if (value != null) {
                            val joined = (0 until value.length()).joinToString("\n") {
                                value.optString(it)
                            }
                            if (joined.isNotBlank()) {
                                return joined
                            }
                        } else {
                            val text = obj.optString(key)
                            if (text.isNotBlank()) {
                                return text
                            }
                        }
                    }
                }
                val lines = obj.optJSONArray("lines")
                if (lines != null) {
                    val joined = (0 until lines.length()).joinToString("\n") {
                        lines.optString(it)
                    }
                    if (joined.isNotBlank()) {
                        return joined
                    }
                }
                if (error != null) {
                    return "(get_bridge_log error: $error)"
                }
                if (obj.has("tail") || obj.has("path")) {
                    return "(bridge log empty)"
                }
            }
            raw
        } catch (_: Throwable) {
            raw
        }
    }

    private fun extractAudioPaths(inspectJson: String): List<String> {
        return try {
            val files = JSONObject(inspectJson).optJSONArray("files") ?: return emptyList()
            val paths = ArrayList<String>(files.length())
            for (index in 0 until files.length()) {
                val item = files.optJSONObject(index) ?: continue
                val path = item.optString("path")
                if (path.isNotEmpty()) {
                    paths.add(path)
                }
            }
            paths
        } catch (_: Throwable) {
            emptyList()
        }
    }

    private fun normalizeSearchId(raw: String?): String? {
        val trimmed = raw?.trim().orEmpty()
        if (trimmed.isEmpty()) {
            return null
        }
        return UUID_REGEX.find(trimmed)?.value ?: trimmed
    }

    private fun normalizeMatchPayload(raw: String): String {
        return try {
            val obj = JSONObject(raw)
            val nested = obj.optJSONObject("payload")
            when {
                nested != null -> nested.toString()
                obj.has("payload") && obj.optString("payload").isNotBlank() &&
                    obj.optString("payload") != "null" -> obj.optString("payload")
                else -> raw
            }
        } catch (_: Throwable) {
            raw
        }
    }

    private fun resolveApplyPaths(api: PyObject, intent: Intent, payloadJson: String): List<String> {
        val fromPayload = try {
            val tracks = JSONObject(payloadJson).optJSONObject("tracks")
            if (tracks != null) {
                val keys = tracks.keys()
                val items = ArrayList<String>()
                while (keys.hasNext()) {
                    val key = keys.next()
                    if (key.isNotBlank()) {
                        items.add(key)
                    }
                }
                items
            } else {
                emptyList()
            }
        } catch (_: Throwable) {
            emptyList()
        }
        if (fromPayload.isNotEmpty()) {
            return fromPayload
        }
        val folderPath = intent.getStringExtra(EXTRA_FOLDER_PATH)?.trim().orEmpty()
        if (folderPath.isEmpty()) {
            return emptyList()
        }
        return extractAudioPaths(api.callAttr("inspect_folder", folderPath).toString())
    }

    private data class CoverResolution(
        val bytes: ByteArray?,
        val status: String,
        val failure: FailureInfo? = null,
    )

    private fun downloadAndDownscaleCover(urlRaw: String?): CoverResolution {
        val url = urlRaw?.trim().orEmpty()
        if (url.isEmpty()) {
            return CoverResolution(null, "not requested (no cover_url)")
        }
        if (!url.startsWith("https://") && !url.startsWith("http://")) {
            return CoverResolution(null, "not requested (unsupported cover_url: $url)")
        }
        var connection: HttpURLConnection? = null
        return try {
            val conn = (URL(url).openConnection() as HttpURLConnection).apply {
                connectTimeout = 15_000
                readTimeout = 20_000
                instanceFollowRedirects = true
                setRequestProperty("User-Agent", USER_AGENT)
            }
            connection = conn
            val statusCode = conn.responseCode
            if (statusCode !in 200..299) {
                coverFailure("download failed: HTTP $statusCode")
            } else {
                val raw = conn.inputStream.use { it.readBytes() }
                if (raw.isEmpty()) {
                    coverFailure("download failed: empty response body")
                } else {
                    val jpeg = CoverDownscaler.downscaleToJpeg(raw)
                    if (jpeg == null) {
                        coverFailure(
                            "downscale failed: raw=${raw.size} B not a decodable image",
                        )
                    } else {
                        CoverResolution(
                            jpeg,
                            "downloaded raw=${raw.size} B -> jpeg=${jpeg.size} B",
                        )
                    }
                }
            }
        } catch (t: Throwable) {
            val detail = "download/downscale failed: " +
                "${t.javaClass.simpleName}: ${t.message}"
            coverFailure(detail, Diagnostics.formatThrowable(t))
        } finally {
            connection?.disconnect()
        }
    }

    private fun coverFailure(
        status: String,
        stackTrace: String? = null,
    ): CoverResolution = CoverResolution(
        null,
        status,
        ErrorReporting.coverFailure(status, stackTrace),
    )

    private data class MediaStoreResolution(
        val status: String,
        val failure: FailureInfo? = null,
    )

    private fun notifyMediaStore(resultJson: String): MediaStoreResolution {
        return try {
            val tagged = JSONObject(resultJson).optJSONArray("tagged")
                ?: return MediaStoreResolution("no tagged paths in result")
            val paths = ArrayList<String>(tagged.length())
            for (index in 0 until tagged.length()) {
                val path = tagged.optString(index)
                if (path.isNotEmpty()) {
                    paths.add(path)
                }
            }
            if (paths.isEmpty()) {
                MediaStoreResolution("no tagged paths in result")
            } else {
                MediaStoreNotifier.scanPaths(applicationContext, paths)
                MediaStoreResolution(
                    "requested MediaScanner.scanFile for ${paths.size} path(s)",
                )
            }
        } catch (t: Throwable) {
            val detail = "MediaScanner notify failed: " +
                "${t.javaClass.simpleName}: ${t.message}"
            MediaStoreResolution(
                detail,
                FailureInfo(detail, Diagnostics.formatThrowable(t)),
            )
        }
    }

    private fun acquireWakeLock(): PowerManager.WakeLock? {
        return try {
            val powerManager = getSystemService(Context.POWER_SERVICE) as PowerManager
            val lock = powerManager.newWakeLock(
                PowerManager.PARTIAL_WAKE_LOCK,
                "beetsandroid:tagging",
            )
            lock.setReferenceCounted(false)
            lock.acquire(WAKE_LOCK_TIMEOUT_MS)
            activeWakeLock = lock
            lock
        } catch (t: Throwable) {
            Log.w(TAG, "WakeLock acquire failed", t)
            null
        }
    }

    private fun releaseWakeLock(lock: PowerManager.WakeLock?) {
        if (lock == null) {
            return
        }
        try {
            if (lock.isHeld) {
                lock.release()
            }
        } catch (t: Throwable) {
            Log.w(TAG, "WakeLock release failed", t)
        }
        if (activeWakeLock === lock) {
            activeWakeLock = null
        }
    }

    private fun startForegroundCompat(notification: Notification) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            startForeground(
                NOTIFICATION_ID,
                notification,
                ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC,
            )
        } else {
            startForeground(NOTIFICATION_ID, notification)
        }
    }

    private fun stopForegroundCompat() {
        stopForeground(STOP_FOREGROUND_REMOVE)
    }

    private fun createNotificationChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val manager = getSystemService(NotificationManager::class.java)
            val channel = NotificationChannel(
                CHANNEL_ID,
                "Beets tagging",
                NotificationManager.IMPORTANCE_LOW,
            )
            manager?.createNotificationChannel(channel)
        }
    }

    private fun buildNotification(title: String, text: String): Notification {
        return NotificationCompat.Builder(this, CHANNEL_ID)
            .setSmallIcon(android.R.drawable.ic_dialog_info)
            .setContentTitle(title)
            .setContentText(text)
            .setOngoing(true)
            .setPriority(NotificationCompat.PRIORITY_LOW)
            .build()
    }

    companion object {
        const val ACTION_SELF_TEST = "com.beetsandroid.action.SELF_TEST"
        const val ACTION_FIND_MATCHES = "com.beetsandroid.action.FIND_MATCHES"
        const val ACTION_APPLY_MATCH = "com.beetsandroid.action.APPLY_MATCH"
        const val ACTION_CANCEL = "com.beetsandroid.action.CANCEL"

        const val EXTRA_FOLDER_PATH = "folder_path"
        const val EXTRA_SEARCH_ID = "search_id"
        const val EXTRA_MATCH_JSON = "match_json"
        const val EXTRA_COVER_URL = "cover_url"

        private const val TAG = "BeetsTaggingService"
        private const val USER_AGENT = "BeetsAndroid/0.1"
        private const val CHANNEL_ID = "beets_tagging"
        private const val NOTIFICATION_ID = 101
        private const val BRIDGE_LOG_MAX_LINES = 120
        private const val WAKE_LOCK_TIMEOUT_MS = 15L * 60L * 1000L
        private val UUID_REGEX = Regex(
            "[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}",
        )

        private val _state = MutableStateFlow(ServiceState())
        val state: StateFlow<ServiceState> = _state.asStateFlow()
    }
}
