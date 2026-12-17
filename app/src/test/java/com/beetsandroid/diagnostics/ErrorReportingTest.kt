package com.beetsandroid.diagnostics

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class ErrorReportingTest {
    @Test
    fun coverFailureIncludesPrefixAndStackTrace() {
        val failure = ErrorReporting.coverFailure(
            "download/downscale failed: SSLHandshakeException: Trust anchor not found",
            "javax.net.ssl.SSLHandshakeException: ...",
        )
        assertEquals(
            "Cover failed: download/downscale failed: " +
                "SSLHandshakeException: Trust anchor not found",
            failure.message,
        )
        assertEquals("javax.net.ssl.SSLHandshakeException: ...", failure.stackTrace)
    }

    @Test
    fun coverFailureNormalizesBlankInputs() {
        val failure = ErrorReporting.coverFailure("   ", "  ")
        assertEquals("Cover failed: unknown error", failure.message)
        assertNull(failure.stackTrace)
    }

    @Test
    fun combineMessagesAndStackTracesKeepNonBlankValues() {
        assertEquals(
            "first\nsecond",
            ErrorReporting.combineMessages(" first ", " second "),
        )
        assertEquals("first", ErrorReporting.combineMessages(null, "first"))
        assertEquals("second", ErrorReporting.combineMessages("second", "  "))
        assertEquals(
            "trace1\n\ntrace2",
            ErrorReporting.combineStackTraces("trace1", "trace2"),
        )
        assertEquals("trace1", ErrorReporting.combineStackTraces("trace1", null))
        assertEquals("trace2", ErrorReporting.combineStackTraces(" ", "trace2"))
    }

    @Test
    fun applyFailuresSummarizesDetailAndTaggedCount() {
        val failure = ErrorReporting.applyFailures(
            7,
            listOf(
                "/music/a.mp3: PermissionError: denied",
                "/music/b.mp3: ReadError: bad",
            ),
            "Traceback A\n\nTraceback B",
        )
        assertEquals(
            "Apply failed for 2 path(s) after tagging 7 file(s): " +
                "/music/a.mp3: PermissionError: denied; " +
                "/music/b.mp3: ReadError: bad",
            failure?.message,
        )
        assertEquals("Traceback A\n\nTraceback B", failure?.stackTrace)
        assertNull(ErrorReporting.applyFailures(9, emptyList(), "ignored"))
    }

    @Test
    fun selfTestFailureOnlyReportedWhenNotOk() {
        assertNull(ErrorReporting.selfTestFailure(true, "ignored", "ignored"))
        val failure = ErrorReporting.selfTestFailure(
            false,
            "import numpy: boom",
            "Traceback (most recent call last): ...",
        )
        assertEquals("Self-test failed: import numpy: boom", failure?.message)
        assertEquals("Traceback (most recent call last): ...", failure?.stackTrace)
        val noDetail = ErrorReporting.selfTestFailure(false, null, null)
        assertEquals("Self-test failed", noDetail?.message)
        assertNull(noDetail?.stackTrace)
    }

    @Test
    fun findMatchesFailureRequiresErrorOrStack() {
        assertNull(ErrorReporting.findMatchesFailure(null, "  "))
        val failure = ErrorReporting.findMatchesFailure(
            "MusicBrainz timeout",
            "Traceback ...",
        )
        assertEquals("Find Matches failed: MusicBrainz timeout", failure?.message)
        assertEquals("Traceback ...", failure?.stackTrace)
        val stackOnly = ErrorReporting.findMatchesFailure(null, "Traceback ...")
        assertEquals("Find Matches failed", stackOnly?.message)
        assertEquals("Traceback ...", stackOnly?.stackTrace)
    }
}
