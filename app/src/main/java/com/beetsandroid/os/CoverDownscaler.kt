package com.beetsandroid.os

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import java.io.ByteArrayOutputStream
import kotlin.math.max
import kotlin.math.roundToInt

object CoverDownscaler {
    fun computeSampleSize(width: Int, height: Int, maxDim: Int = 1200): Int {
        if (width <= 0 || height <= 0 || maxDim <= 0) {
            return 1
        }
        val longest = max(width, height)
        var sample = 1
        while (longest / (sample * 2) >= maxDim) {
            sample *= 2
        }
        return sample
    }

    fun downscaleToJpeg(rawBytes: ByteArray, maxDim: Int = 1200, quality: Int = 88): ByteArray? {
        if (rawBytes.isEmpty()) {
            return null
        }

        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeByteArray(rawBytes, 0, rawBytes.size, bounds)
        if (bounds.outWidth <= 0 || bounds.outHeight <= 0) {
            return null
        }

        val decodeOptions = BitmapFactory.Options().apply {
            inSampleSize = computeSampleSize(bounds.outWidth, bounds.outHeight, maxDim)
            inPreferredConfig = Bitmap.Config.RGB_565
        }
        val decoded = BitmapFactory.decodeByteArray(rawBytes, 0, rawBytes.size, decodeOptions)
            ?: return null

        var scaled: Bitmap? = null
        try {
            val longest = max(decoded.width, decoded.height)
            val finalBitmap: Bitmap = if (longest > maxDim) {
                val scale = maxDim.toFloat() / longest.toFloat()
                val targetWidth = max(1, (decoded.width * scale).roundToInt())
                val targetHeight = max(1, (decoded.height * scale).roundToInt())
                Bitmap.createScaledBitmap(decoded, targetWidth, targetHeight, true).also { bitmap ->
                    if (bitmap !== decoded) {
                        scaled = bitmap
                    }
                }
            } else {
                decoded
            }

            val output = ByteArrayOutputStream()
            finalBitmap.compress(Bitmap.CompressFormat.JPEG, quality.coerceIn(1, 100), output)
            return output.toByteArray()
        } finally {
            scaled?.recycle()
            decoded.recycle()
        }
    }
}
