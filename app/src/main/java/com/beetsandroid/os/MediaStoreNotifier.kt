package com.beetsandroid.os

import android.content.Context
import android.media.MediaScannerConnection

object MediaStoreNotifier {
    fun scanPaths(context: Context, paths: List<String>) {
        if (paths.isEmpty()) {
            return
        }
        MediaScannerConnection.scanFile(
            context.applicationContext,
            paths.toTypedArray(),
            null,
            null,
        )
    }
}
