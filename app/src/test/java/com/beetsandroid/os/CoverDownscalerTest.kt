package com.beetsandroid.os

import org.junit.Assert.assertEquals
import org.junit.Test

class CoverDownscalerTest {
    @Test
    fun computeSampleSizeUsesPowerOfTwoDownToMaxDim() {
        assertEquals(2, CoverDownscaler.computeSampleSize(2850, 2825, 1200))
        assertEquals(1, CoverDownscaler.computeSampleSize(1200, 1196, 1200))
        assertEquals(4, CoverDownscaler.computeSampleSize(4800, 4800, 1200))
        assertEquals(1, CoverDownscaler.computeSampleSize(0, 0, 1200))
    }
}
