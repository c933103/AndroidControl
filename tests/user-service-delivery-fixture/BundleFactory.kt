package androidx.core.os

import android.os.Bundle

fun bundleOf(vararg entries: Pair<String, Any>): Bundle = Bundle().apply {
    entries.forEach { putParcelable(it.first, it.second) }
}
