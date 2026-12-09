package android.os

class Bundle {
    var classLoader: ClassLoader? = null
    private val values = mutableMapOf<String, Any>()
    fun putParcelable(key: String, value: Any) { values[key] = value }
    fun getString(key: String): String? = values[key] as? String
    @Suppress("UNCHECKED_CAST")
    fun <T> getParcelable(key: String): T? = values[key] as? T
}
