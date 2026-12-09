package org.androidcontrol.app.home

import android.content.Intent
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import org.androidcontrol.app.R
import org.androidcontrol.app.databinding.HomeItemContainerBinding
import org.androidcontrol.app.databinding.HomeTerminalBinding
import org.androidcontrol.app.model.ServiceStatus
import org.androidcontrol.app.shell.BuiltInShellActivity
import org.androidcontrol.app.shell.ShellTutorialActivity
import rikka.recyclerview.BaseViewHolder
import rikka.recyclerview.BaseViewHolder.Creator

class TerminalViewHolder(
    private val binding: HomeTerminalBinding,
    private val root: View,
    private val builtIn: Boolean,
) :
    BaseViewHolder<ServiceStatus>(root),
    View.OnClickListener {

    companion object {
        val CREATOR = creator(false)
        val BUILT_IN_CREATOR = creator(true)

        private fun creator(builtIn: Boolean) = Creator<ServiceStatus> { inflater: LayoutInflater, parent: ViewGroup? ->
            val outer = HomeItemContainerBinding.inflate(inflater, parent, false)
            val inner = HomeTerminalBinding.inflate(inflater, outer.root, true)
            TerminalViewHolder(inner, outer.root, builtIn)
        }
    }

    init {
        if (builtIn) binding.text1.setText(R.string.built_in_shell_title)
        root.setOnClickListener(this)
    }

    private inline val summary get() = binding.text2

    override fun onBind() {
        val context = itemView.context
        if (!data.isRunning) {
            root.isEnabled = false
            summary.text =
                context.getString(R.string.home_status_service_not_running, context.getString(R.string.app_name))
        } else {
            root.isEnabled = true
            summary.setText(if (builtIn) R.string.built_in_shell_description else R.string.home_terminal_description)
        }
    }

    override fun onClick(v: View) {
        val activity = if (builtIn) BuiltInShellActivity::class.java else ShellTutorialActivity::class.java
        v.context.startActivity(Intent(v.context, activity))
    }
}
