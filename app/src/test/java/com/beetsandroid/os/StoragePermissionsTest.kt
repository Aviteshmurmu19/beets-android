package com.beetsandroid.os

import org.junit.Assert.assertEquals
import org.junit.Test

class StoragePermissionsTest {
    @Test
    fun api24UsesLegacyRuntimePermissions() {
        assertEquals(StorageMode.LEGACY_RUNTIME, StoragePermissions.requiredMode(24))
    }

    @Test
    fun api29UsesLegacyRuntimePermissions() {
        assertEquals(StorageMode.LEGACY_RUNTIME, StoragePermissions.requiredMode(29))
    }

    @Test
    fun api30UsesAllFilesAccess() {
        assertEquals(StorageMode.ALL_FILES_ACCESS, StoragePermissions.requiredMode(30))
    }

    @Test
    fun api35UsesAllFilesAccess() {
        assertEquals(StorageMode.ALL_FILES_ACCESS, StoragePermissions.requiredMode(35))
    }

    @Test
    fun api36UsesAllFilesAccess() {
        assertEquals(StorageMode.ALL_FILES_ACCESS, StoragePermissions.requiredMode(36))
    }
}
