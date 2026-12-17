package com.beetsandroid.diagnostics

data class FailureInfo(
    val message: String,
    val stackTrace: String?,
)

object ErrorReporting {
    fun coverFailure(status: String, stackTrace: String?): FailureInfo {
        val detail = status.trim().ifEmpty { "unknown error" }
        return FailureInfo("Cover failed: $detail", stackTrace.normalized())
    }

    fun combineMessages(first: String?, second: String?): String? =
        combine(first, second, "\n")

    fun combineStackTraces(first: String?, second: String?): String? =
        combine(first, second, "\n\n")

    private fun combine(
        first: String?,
        second: String?,
        separator: String,
    ): String? {
        val parts = ArrayList<String>(2)
        first.normalized()?.let { parts.add(it) }
        second.normalized()?.let { candidate ->
            if (parts.isEmpty() || parts.last() != candidate) {
                parts.add(candidate)
            }
        }
        return parts.takeIf { it.isNotEmpty() }?.joinToString(separator)
    }

    fun applyFailures(
        taggedCount: Int,
        details: List<String>,
        stackTrace: String?,
    ): FailureInfo? {
        val normalizedDetails = details.mapNotNull { it.normalized() }
        if (normalizedDetails.isEmpty()) {
            return null
        }
        val suffix = if (taggedCount > 0) {
            " after tagging $taggedCount file(s)"
        } else {
            ""
        }
        return FailureInfo(
            "Apply failed for ${normalizedDetails.size} path(s)$suffix: " +
                normalizedDetails.joinToString("; "),
            stackTrace.normalized(),
        )
    }

    fun selfTestFailure(
        ok: Boolean,
        error: String?,
        stackTrace: String?,
    ): FailureInfo? {
        if (ok) {
            return null
        }
        val detail = error.normalized()
        return FailureInfo(
            if (detail != null) "Self-test failed: $detail" else "Self-test failed",
            stackTrace.normalized(),
        )
    }

    fun findMatchesFailure(error: String?, stackTrace: String?): FailureInfo? {
        val detail = error.normalized()
        val stack = stackTrace.normalized()
        if (detail == null && stack == null) {
            return null
        }
        return FailureInfo(
            if (detail != null) {
                "Find Matches failed: $detail"
            } else {
                "Find Matches failed"
            },
            stack,
        )
    }

    private fun String?.normalized(): String? =
        this?.trim()?.takeIf { it.isNotEmpty() }
}
