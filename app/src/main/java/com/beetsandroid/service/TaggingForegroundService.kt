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
import com.beetsandroid.os.CoverDownscaler
import com.beetsandroid.os.MediaStoreNotifier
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
            if (!_state.value.running) {
                stopSelf(startId)
            }
            return START_NOT_STICKY
        }

        startForegroundCompat(buildNotification("Beets Android", "Running smoke action"))
        cancelRequested.set(false)
        pendingTasks.incrementAndGet()
        _state.update {
            it.copy(
                running = true,
                progress = null,
                lastAction = action,
                error = null,
            )
        }

        worker.execute {
            val wakeLock = acquireWakeLock()
            try {
                val api = ensureBridge()
                when (action) {
                    ACTION_SELF_TEST -> handleSelfTest(api)
                    ACTION_FIND_MATCHES -> handleFindMatches(api, intent)
                    ACTION_APPLY_MATCH -> handleApplyMatch(api, intent)
                    else -> _state.update {
                        it.copy(running = false, error = "Unknown action: $action")
                    }
                }
            } catch (t: Throwable) {
                val message = t.message?.takeIf { it.isNotBlank() } ?: t.javaClass.simpleName
                _state.update { it.copy(running = false, progress = null, error = message) }
            } finally {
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
                    initError = initResult.optString("error")
                        .takeIf { it.isNotBlank() }
                        ?: initJson
                }
            } catch (_: Throwable) {
                initError = initJson
            }
            if (initError != null) {
                throw IllegalStateException("init_bridge failed: $initError")
            }
            bridgeInitialized = true
        }
        return api
    }

    private fun handleSelfTest(api: PyObject) {
        val json = api.callAttr("run_self_test", bridgeCacheDir.absolutePath).toString()
        _state.update {
            it.copy(
                running = false,
                progress = null,
                selfTestJson = json,
                lastJson = json,
            )
        }
    }

    private fun handleFindMatches(api: PyObject, intent: Intent) {
        val folderPath = intent.getStringExtra(EXTRA_FOLDER_PATH)?.trim().orEmpty()
        if (folderPath.isEmpty()) {
            _state.update { it.copy(running = false, error = "Folder path is empty") }
            return
        }
        if (!File(folderPath).isDirectory) {
            _state.update { it.copy(running = false, error = "Folder not found: $folderPath") }
            return
        }

        val inspectJson = api.callAttr("inspect_folder", folderPath).toString()
        val paths = extractAudioPaths(inspectJson)
        if (paths.isEmpty()) {
            _state.update {
                it.copy(
                    running = false,
                    lastJson = inspectJson,
                    lastRunJson = inspectJson,
                    error = "No readable audio files in $folderPath",
                )
            }
            return
        }

        _state.update { it.copy(progress = ProgressInfo(0, paths.size, "Searching MusicBrainz")) }
        val searchId = normalizeSearchId(intent.getStringExtra(EXTRA_SEARCH_ID))
        val result = api.callAttr(
            "find_matches",
            paths.toTypedArray(),
            searchId,
            null,
            null,
            false,
        ).toString()
        _state.update {
            it.copy(
                running = false,
                progress = null,
                lastJson = result,
                lastRunJson = result,
            )
        }
    }

    private fun handleApplyMatch(api: PyObject, intent: Intent) {
        val rawMatch = intent.getStringExtra(EXTRA_MATCH_JSON)?.trim().orEmpty()
        if (rawMatch.isEmpty()) {
            _state.update { it.copy(running = false, error = "No match candidate selected") }
            return
        }
        val payloadJson = normalizeMatchPayload(rawMatch)
        val paths = resolveApplyPaths(api, intent, payloadJson)
        if (paths.isEmpty()) {
            _state.update { it.copy(running = false, error = "No audio paths to apply") }
            return
        }

        val coverBytes = downloadAndDownscaleCover(intent.getStringExtra(EXTRA_COVER_URL))
        val coverPy = coverBytes?.let {
            Python.getInstance().getModule("builtins").callAttr("bytes", it)
        }
        val progressCallback = object : ProgressCallback {
            override fun onProgress(done: Int, total: Int, path: String) {
                _state.update { state ->
                    state.copy(progress = ProgressInfo(done, total, path))
                }
            }
        }
        val cancelCheck = object : CancelCheck {
            override fun isCancelled(): Boolean = cancelRequested.get()
        }

        _state.update { it.copy(progress = ProgressInfo(0, paths.size, "Applying tags")) }
        val result = api.callAttr(
            "apply_match",
            paths.toTypedArray(),
            payloadJson,
            coverPy,
            false,
            progressCallback,
            cancelCheck,
        ).toString()
        notifyMediaStore(result)
        _state.update {
            it.copy(
                running = false,
                progress = null,
                lastJson = result,
                lastRunJson = result,
            )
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

    private fun downloadAndDownscaleCover(urlRaw: String?): ByteArray? {
        val url = urlRaw?.trim().orEmpty()
        if (url.isEmpty() || (!url.startsWith("https://") && !url.startsWith("http://"))) {
            return null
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
            if (conn.responseCode !in 200..299) {
                null
            } else {
                val raw = conn.inputStream.use { it.readBytes() }
                if (raw.isEmpty()) null else CoverDownscaler.downscaleToJpeg(raw)
            }
        } catch (_: Throwable) {
            null
        } finally {
            connection?.disconnect()
        }
    }

    private fun notifyMediaStore(resultJson: String) {
        try {
            val tagged = JSONObject(resultJson).optJSONArray("tagged") ?: return
            val paths = ArrayList<String>(tagged.length())
            for (index in 0 until tagged.length()) {
                val path = tagged.optString(index)
                if (path.isNotEmpty()) {
                    paths.add(path)
                }
            }
            if (paths.isNotEmpty()) {
                MediaStoreNotifier.scanPaths(applicationContext, paths)
            }
        } catch (t: Throwable) {
            Log.w(TAG, "MediaStore notify failed", t)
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
        private const val WAKE_LOCK_TIMEOUT_MS = 15L * 60L * 1000L
        private val UUID_REGEX = Regex(
            "[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}",
        )

        private val _state = MutableStateFlow(ServiceState())
        val state: StateFlow<ServiceState> = _state.asStateFlow()
    }
}
