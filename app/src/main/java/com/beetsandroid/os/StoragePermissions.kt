package com.beetsandroid.os

import android.Manifest
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.provider.Settings

enum class StorageMode {
    LEGACY_RUNTIME,
    ALL_FILES_ACCESS,
}

object StoragePermissions {
    private const val LEGACY_MAX_SDK = 29

    fun requiredMode(sdkInt: Int): StorageMode =
        if (sdkInt <= LEGACY_MAX_SDK) StorageMode.LEGACY_RUNTIME else StorageMode.ALL_FILES_ACCESS

    fun hasAccess(context: Context): Boolean =
        when (requiredMode(Build.VERSION.SDK_INT)) {
            StorageMode.LEGACY_RUNTIME ->
                context.checkSelfPermission(Manifest.permission.WRITE_EXTERNAL_STORAGE) ==
                    PackageManager.PERMISSION_GRANTED

            StorageMode.ALL_FILES_ACCESS -> Environment.isExternalStorageManager()
        }

    fun allFilesSettingsIntent(packageName: String): Intent =
        Intent(
            Settings.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION,
            Uri.parse("package:$packageName"),
        )
}
