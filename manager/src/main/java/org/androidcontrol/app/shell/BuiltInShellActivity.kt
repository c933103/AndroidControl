package org.androidcontrol.app.shell

import android.os.Bundle
import android.view.KeyEvent
import android.view.inputmethod.EditorInfo
import androidx.lifecycle.ViewModelProvider
import org.androidcontrol.app.R
import org.androidcontrol.app.app.AppBarActivity
import org.androidcontrol.app.databinding.BuiltInShellActivityBinding

class BuiltInShellActivity : AppBarActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val binding = BuiltInShellActivityBinding.inflate(layoutInflater)
        setContentView(binding.root)
        supportActionBar?.setDisplayHomeAsUpEnabled(true)
        val model = ViewModelProvider(this)[BuiltInShellViewModel::class.java]

        fun send() {
            val line = binding.shellCommand.text.toString()
            if (line.isEmpty()) return
            if (model.send(line)) {
                binding.shellCommand.text?.clear()
                binding.shellCommand.error = null
            } else {
                binding.shellCommand.error = getString(R.string.built_in_shell_input_busy)
            }
        }
        binding.shellSend.setOnClickListener { send() }
        binding.shellCommand.setOnEditorActionListener { _, action, event ->
            when {
                action == EditorInfo.IME_ACTION_SEND -> { send(); true }
                event?.keyCode == KeyEvent.KEYCODE_ENTER -> {
                    if (event.action == KeyEvent.ACTION_UP) send()
                    true
                }
                else -> false
            }
        }
        binding.shellSessionAction.setOnClickListener {
            when (model.screen.value?.status) {
                BuiltInShellViewModel.Status.READY -> model.stop()
                BuiltInShellViewModel.Status.UNAVAILABLE, BuiltInShellViewModel.Status.ENDED,
                BuiltInShellViewModel.Status.STOP_FAILED -> model.start()
                else -> Unit
            }
        }
        model.screen.observe(this) { state ->
            val ready = state.status == BuiltInShellViewModel.Status.READY
            binding.shellStatus.setText(when (state.status) {
                BuiltInShellViewModel.Status.CONNECTING -> R.string.built_in_shell_connecting
                BuiltInShellViewModel.Status.READY -> R.string.built_in_shell_ready
                BuiltInShellViewModel.Status.STOPPING -> R.string.built_in_shell_stopping
                BuiltInShellViewModel.Status.STOP_FAILED -> R.string.built_in_shell_stop_failed
                BuiltInShellViewModel.Status.ENDED -> R.string.built_in_shell_ended
                BuiltInShellViewModel.Status.UNAVAILABLE -> R.string.built_in_shell_unavailable
            })
            binding.shellCommand.isEnabled = ready
            binding.shellSend.isEnabled = ready
            binding.shellSessionAction.isEnabled = state.status != BuiltInShellViewModel.Status.CONNECTING &&
                state.status != BuiltInShellViewModel.Status.STOPPING
            binding.shellSessionAction.setText(if (ready) R.string.built_in_shell_stop else R.string.built_in_shell_new)
            if (state.transcript != binding.shellOutput.text.toString()) {
                val follow = !binding.shellScroll.canScrollVertically(1) && !binding.shellOutput.hasSelection()
                binding.shellOutput.text = state.transcript
                if (follow) binding.shellScroll.post { binding.shellScroll.scrollTo(0, binding.shellOutput.bottom) }
            }
        }
    }
}
