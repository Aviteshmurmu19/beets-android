package com.beetsandroid.diagnostics

data class FailureInfo(
    val message: String,
    val stackTrace: String?,
)

object ErrorReporting {
    fun coverFailure(status: String, stackTrace: String?): FailureInfo =
        FailureInfo("", null)

    fun combineMessages(first: String?, second: String?): String? = null

    fun combineStackTraces(first: String?, second: String?): String? = null

    fun applyFailures(
        taggedCount: Int,
        details: List<String>,
        stackTrace: String?,
    ): FailureInfo? = null

    fun selfTestFailure(ok: Boolean, error: String?, stackTrace: String?): FailureInfo? =
        null

    fun findMatchesFailure(error: String?, stackTrace: String?): FailureInfo? = null
}
