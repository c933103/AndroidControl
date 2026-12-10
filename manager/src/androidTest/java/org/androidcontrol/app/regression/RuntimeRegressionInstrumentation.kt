package org.androidcontrol.app.regression

import android.app.Instrumentation
import android.app.Notification
import android.app.NotificationManager
import android.app.RemoteInput
import android.content.ComponentName
import android.content.ServiceConnection
import android.os.IBinder
import android.os.ParcelFileDescriptor
import android.content.Context
import android.content.ActivityNotFoundException
import android.content.Intent
import android.provider.Settings
import android.os.Bundle
import android.os.SystemClock
import android.view.ContextThemeWrapper
import android.view.LayoutInflater
import android.view.MotionEvent
import android.view.SurfaceView
import android.view.View
import android.widget.TextView
import org.androidcontrol.app.ShizukuSettings
import org.androidcontrol.app.MainActivity
import org.androidcontrol.app.databinding.HomeItemContainerBinding
import org.androidcontrol.app.databinding.HomeServerStatusBinding
import org.androidcontrol.app.databinding.HomeTerminalBinding
import org.androidcontrol.app.home.TerminalViewHolder
import org.androidcontrol.app.shell.BuiltInShellActivity
import org.androidcontrol.app.shell.ShellTutorialActivity
import android.widget.EditText
import org.androidcontrol.app.home.ServerStatusViewHolder
import org.androidcontrol.app.BuildConfig
import org.androidcontrol.app.control.AndroidControlService
import org.androidcontrol.app.control.IAndroidControlService
import org.androidcontrol.app.control.OrientationControlClient
import org.androidcontrol.app.control.PortraitTarget
import org.androidcontrol.app.R
import org.androidcontrol.app.adb.AdbPairingService
import org.androidcontrol.app.adb.AdbPairingTutorialActivity
import org.androidcontrol.app.adb.AdbKey
import org.androidcontrol.app.adb.AdbKeyStore
import org.androidcontrol.app.adb.PreferenceAdbKeyStore
import org.androidcontrol.app.control.TargetPortraitDisplayActivity
import java.security.MessageDigest
import java.security.KeyStore
import java.util.concurrent.Executors
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import rikka.shizuku.Shizuku

/** Runs in the installed app UID, with the real Android Keystore and display host. */
class RuntimeRegressionInstrumentation : Instrumentation() {
    private lateinit var args: Bundle

    override fun onCreate(arguments: Bundle) {
        super.onCreate(arguments)
        args = arguments
        start()
    }

    override fun onStart() {
        try {
            waitForIdleSync()
            when (args.getString("phase")) {
                "seed" -> savePairingIdentity()
                "reopen" -> check(fingerprint() == testPreferences().getString("publicFingerprint", null)) {
                    "Baseline app did not retain its ADB identity before updating; ${keyState()}"
                }
                "upgrade" -> checkPairingIdentity()
                "key-failure" -> checkKeyReadFailure()
                "fresh" -> saveFreshIdentity()
                "fresh-reopen" -> check(fingerprint(freshStore()) == testPreferences().getString("freshFingerprint", null)) {
                    "New pairing identity was not durable before returning to the caller"
                }
                "key-recovery" -> checkKeyRecovery()
                "display" -> {
                    PortraitTarget.save(fixturePackage)
                    val activity = checkDisplay()
                    checkPortraitToolbar(activity)
                    closeDisplay(activity)
                }
                "adb-settings" -> checkAdbSettingsShortcut()
                "built-in-terminal" -> checkBuiltInTerminal(2000)
                "built-in-terminal-root" -> checkBuiltInTerminal(0)
                "select-target" -> selectTarget()
                "separate-controls" -> checkSeparateControls()
                "appops" -> checkAppOps()
                "appops-user" -> checkAppOpsUserIsolation()
                "appops-caller" -> checkAppOpsCallerIsolation()
                "external-dialog" -> checkExternalDialog()
                "web-links" -> checkWebLinks()
                "interrupted-handoff" -> checkInterruptedHandoff()
                "lock-unlock" -> checkLockUnlock()
                "shutdown-control" -> runCatching { controlService().destroy() }
                "root-display" -> {
                    controlService()
                    check(Shizuku.getUid() == 0) { "Root regression did not start a root server" }
                    closeDisplay(checkDisplay())
                }
                else -> error("Unknown regression phase")
            }
            finish(-1, Bundle().apply { putString("regression", "PASS ${args.getString("phase")}") })
        } catch (t: Throwable) {
            // Capture BEFORE instrumentation finish removes the manager's windows.
            runCatching {
                java.io.File(targetContext.cacheDir, "regression-failure-windows.txt").writeText(shell("dumpsys window"))
                java.io.File(targetContext.cacheDir, "regression-failure-input.txt").writeText(shell("dumpsys input"))
                java.io.File(targetContext.cacheDir, "regression-failure-activities.txt").writeText(shell("dumpsys activity activities"))
                java.io.File(targetContext.cacheDir, "regression-failure-surfaces.txt").writeText(shell("dumpsys SurfaceFlinger"))
                uiAutomation.takeScreenshot()?.let { screenshot ->
                    java.io.File(targetContext.cacheDir, "regression-failure-screen.png").outputStream().use {
                        screenshot.compress(android.graphics.Bitmap.CompressFormat.PNG, 100, it)
                    }
                    screenshot.recycle()
                }
            }
            finish(0, Bundle().apply { putString("regression", "FAIL ${args.getString("phase")}: ${t.stackTraceToString()}") })
        }
    }

    private fun fingerprint(store: AdbKeyStore = PreferenceAdbKeyStore(ShizukuSettings.getPreferences())): String {
        val key = AdbKey(store, "shizuku")
        return MessageDigest.getInstance("SHA-256").digest(key.adbPublicKey)
            .joinToString("") { "%02x".format(it) }
    }

    private fun testPreferences() = targetContext.createDeviceProtectedStorageContext()
        .getSharedPreferences("runtime_regression", Context.MODE_PRIVATE)

    /** Exercise the installed APK's actual Android resource configuration, not fixture stubs. */
    private fun checkAppOpsLocaleResources() {
        val translations = listOf(
            Triple("ja", R.string.appops_allow, "許可"),
            Triple("ko", R.string.appops_ignore, "무시"),
            Triple("ko", R.string.appops_deny, "거부"),
            Triple("de", R.string.appops_allow, "Zulassen"),
            Triple("fr", R.string.appops_default, "Par défaut"),
            Triple("ar", R.string.appops_ignore, "تجاهل"),
            Triple("zh-TW", R.string.appops_allow, "允許"),
            Triple("zh-CN", R.string.appops_allow, "允许")
        )
        for ((tag, resource, expected) in translations) {
            val configuration = android.content.res.Configuration(targetContext.resources.configuration)
            configuration.setLocale(java.util.Locale.forLanguageTag(tag))
            val localized = targetContext.createConfigurationContext(configuration)
            val actual = localized.getString(resource)
            check(actual == expected) {
                "AppOps resource lookup in $tag returned '$actual' instead of '$expected'"
            }
        }
    }

    private fun checkAppOps() {
        checkAppOpsLocaleResources()
        controlService()
        val client = org.androidcontrol.app.appops.AppOpsClient
        val user = android.os.Process.myUid() / 100000
        val name = "android:read_clipboard"
        val ops = client.request("ops", user, fixturePackage) as org.json.JSONArray
        check((0 until ops.length()).all { ops.getJSONObject(it).getString("name").isNotBlank() }) { "Placeholder operation exposed" }
        val clipboard = (0 until ops.length()).map { ops.getJSONObject(it) }.first { it.getString("name") == name }
        val original = clipboard.getInt("mode")
        try {
            val denied = client.request("set", user, fixturePackage) { it.put("op", name).put("mode", 1) } as org.json.JSONObject
            check(denied.getInt("stored") == 1 && denied.getInt("effective") == 1) { "Ignore did not take effect" }
            val shellValue = shell("cmd appops get --user $user $fixturePackage READ_CLIPBOARD")
            check(shellValue.contains("ignore")) { "Independent AppOps read disagrees: $shellValue" }
            val native = org.json.JSONObject().put("format", "androidcontrol-appops").put("version", 2)
                .put("apps", org.json.JSONArray().put(client.request("snapshot", user, fixturePackage)))
            check(org.androidcontrol.app.appops.AppOpsBackup.parse(native.toString(), ops).any { it.name == name && it.mode == 1 }) { "Native backup did not round-trip" }
            client.request("reset", user, fixturePackage)
            check(shell("cmd appops get --user $user $fixturePackage READ_CLIPBOARD").contains("allow")) { "Reset readback failed" }
            client.request("set", user, fixturePackage) { it.put("op", name).put("mode", 0) }
            check(runCatching { client.request("set", user, fixturePackage) { it.put("op", name).put("mode", 99) } }.isFailure) { "Invalid mode accepted" }
            check(runCatching { client.request("set", user, "missing.fixture.package") { it.put("op", name).put("mode", 1) } }.isFailure) { "Missing package accepted" }
            val legacy = """{"v":1,"opbacks":[{"pkg":"$fixturePackage","ops":"26,27"}]}"""
            val parsed = org.androidcontrol.app.appops.AppOpsBackup.parse(legacy, ops)
            check(parsed.any { it.name == "android:camera" && it.mode == 1 }) { "Legacy backup camera mapping failed" }
            val duplicate = """{"v":1,"opbacks":[{"pkg":"$fixturePackage","ops":"26,26"}]}"""
            check(runCatching { org.androidcontrol.app.appops.AppOpsBackup.parse(duplicate, ops) }.isFailure) { "Duplicate import accepted" }
            val invalid = """{"v":1,"opbacks":[{"pkg":"$fixturePackage","ops":"999"}]}"""
            check(runCatching { org.androidcontrol.app.appops.AppOpsBackup.parse(invalid, ops) }.isFailure) { "Unknown legacy operation accepted" }
            // Verify UID rules are observed but not overwritten by a package write.
            shell("cmd appops set --uid --user $user $fixturePackage READ_CLIPBOARD ignore")
            val masked = client.request("set", user, fixturePackage) { it.put("op", name).put("mode", 0) } as org.json.JSONObject
            check(masked.getInt("stored") == 0 && masked.getInt("effective") == 1) { "UID masking was not reported" }
            // Some Android 15 permission services ignore package camera writes.
            // Such writes must fail verification instead of claiming success.
            val camera = (0 until ops.length()).map { ops.getJSONObject(it) }.first { it.getString("name") == "android:camera" }
            val cameraWrite = runCatching { client.request("set", user, fixturePackage) { it.put("op", "android:camera").put("mode", 1) } }
            if (cameraWrite.isSuccess) {
                client.request("set", user, fixturePackage) { it.put("op", "android:camera").put("mode", camera.getInt("mode")) }
            } else {
                check(cameraWrite.exceptionOrNull()?.message?.contains("did not retain") == true) { "Unexpected camera write error: ${cameraWrite.exceptionOrNull()}" }
            }
        } finally {
            shell("cmd appops set --uid --user $user $fixturePackage READ_CLIPBOARD default")
            client.request("set", user, fixturePackage) { it.put("op", name).put("mode", original) }
        }
    }

    private fun checkAppOpsUserIsolation() {
        controlService()
        val client = org.androidcontrol.app.appops.AppOpsClient
        val user = android.os.Process.myUid() / 100000
        val savedRules = client.request("rules", user) as org.json.JSONObject
        val output = shell("pm create-user AndroidControlRegression")
        val otherUser = Regex("created user id (\\d+)").find(output)?.groupValues?.get(1)?.toInt()
            ?: error("Could not create second Android user: $output")
        try {
            shell("am start-user -w $otherUser")
            val rules = org.json.JSONObject().put("user", otherUser).put("enabled", true)
                .put("ops", org.json.JSONArray().put("android:read_clipboard"))
            client.request("saveRules", otherUser) { it.put("rules", rules) }
            shell("cmd package install-existing --user $otherUser $fixturePackage")
            val deadline = SystemClock.uptimeMillis() + 20000
            var installedMode = -1
            while (SystemClock.uptimeMillis() < deadline && installedMode != 1) {
                val ops = client.request("ops", otherUser, fixturePackage) as org.json.JSONArray
                installedMode = (0 until ops.length()).map { ops.getJSONObject(it) }
                    .first { it.getString("name") == "android:read_clipboard" }.getInt("mode")
                if (installedMode != 1) SystemClock.sleep(100)
            }
            check(installedMode == 1) { "New-install rule did not apply in selected user: ${client.request("rules", otherUser)}" }
            client.request("set", otherUser, fixturePackage) { it.put("op", "android:read_clipboard").put("mode", 0) }
            // Existing installs and updates must retain a manual change.
            shell("cmd package install-existing --user $otherUser $fixturePackage")
            SystemClock.sleep(5500)
            check(!shell("cmd appops get --user $otherUser $fixturePackage READ_CLIPBOARD").contains("ignore")) { "Existing installation was restricted again" }
            client.request("set", otherUser, fixturePackage) { it.put("op", "android:read_clipboard").put("mode", 1) }
            check(shell("cmd appops get --user $otherUser $fixturePackage READ_CLIPBOARD").contains("ignore"))
            check(!shell("cmd appops get --user $user $fixturePackage READ_CLIPBOARD").contains("ignore")) { "Write leaked to primary user" }
            shell("cmd package install-existing --user $otherUser ${BuildConfig.APPLICATION_ID}")
            shell("cmd package install-existing --user $otherUser ${BuildConfig.APPLICATION_ID}.test")
            val callerResult = shell("am instrument --user $otherUser -w -e phase appops-caller " +
                "-e forbiddenUser $user ${BuildConfig.APPLICATION_ID}.test/" +
                "org.androidcontrol.app.regression.RuntimeRegressionInstrumentation")
            check(callerResult.contains("regression=PASS appops-caller")) { "Secondary caller regression failed: $callerResult" }
            val retained = client.request("rules", otherUser) as org.json.JSONObject
            check(retained.getBoolean("enabled") && retained.getInt("user") == otherUser) {
                "Secondary manager replaced the administrator's automatic rules"
            }
            check(!shell("cmd appops get --user $user $fixturePackage READ_CLIPBOARD").contains("ignore")) {
                "Secondary manager changed primary-user AppOps"
            }
        } finally {
            try { client.request("saveRules", savedRules.getInt("user")) { it.put("rules", savedRules) } }
            finally { shell("pm remove-user $otherUser") }
        }
    }

    private fun checkAppOpsCallerIsolation() {
        val user = android.os.Process.myUid() / 100000
        val forbidden = args.getString("forbiddenUser")!!.toInt()
        check(user != forbidden) { "Caller test did not run as a secondary user" }
        val deadline = SystemClock.uptimeMillis() + 15000
        while (!Shizuku.pingBinder() && SystemClock.uptimeMillis() < deadline) SystemClock.sleep(100)
        check(Shizuku.pingBinder()) { "Secondary manager did not receive the server binder" }
        val client = org.androidcontrol.app.appops.AppOpsClient
        val users = client.request("users", user) as org.json.JSONArray
        check(users.length() == 1 && users.getJSONObject(0).getInt("id") == user) {
            "Non-administrator could enumerate other users"
        }
        val implicit = org.json.JSONObject(client.connect().execute(org.json.JSONObject().put("action", "apps").toString()))
        check(implicit.getBoolean("ok")) { "Default user request failed: $implicit" }
        val apps = implicit.getJSONArray("data")
        check(apps.length() > 0 && (0 until apps.length()).all { apps.getJSONObject(it).getInt("uid") / 100000 == user }) {
            "Default request used the privileged process's user"
        }
        for (action in listOf("apps", "ops", "appsForOp", "set", "snapshot", "reset", "restrict", "saveRules")) {
            val failure = runCatching { client.request(action, forbidden, fixturePackage) {
                it.put("op", "android:read_clipboard").put("mode", 1).put("ops", org.json.JSONArray())
            } }.exceptionOrNull()
            check(failure?.message?.contains("administrator") == true) { "Cross-user $action was not denied: $failure" }
        }
        val saved = client.request("rules", user) as org.json.JSONObject
        check(saved.getInt("user") == user && !saved.getBoolean("enabled")) { "Administrator's rules leaked into this profile" }
        client.request("saveRules", user) { it.put("rules", saved) }
        check(runCatching { client.request("saveRules", user) {
            it.put("rules", org.json.JSONObject().put("user", forbidden).put("enabled", false).put("ops", org.json.JSONArray()))
        } }.exceptionOrNull()?.message?.contains("administrator") == true) { "Nested rule user bypassed caller scope" }
        client.request("set", user, fixturePackage) { it.put("op", "android:read_clipboard").put("mode", 0) }
        client.request("set", user, fixturePackage) { it.put("op", "android:read_clipboard").put("mode", 1) }

        // Request the administrator's known service tag explicitly. A tag is not
        // authority: even a borrowed Binder must reject this profile's UID.
        var privileged: org.androidcontrol.app.appops.IAppOpsControlService? = null
        val ready = CountDownLatch(1)
        val connection = object : ServiceConnection {
            override fun onServiceConnected(name: ComponentName, binder: IBinder) {
                privileged = org.androidcontrol.app.appops.IAppOpsControlService.Stub.asInterface(binder)
                ready.countDown()
            }
            override fun onServiceDisconnected(name: ComponentName) {}
        }
        runOnMainSync {
            Shizuku.bindUserService(Shizuku.UserServiceArgs(ComponentName(BuildConfig.APPLICATION_ID,
                org.androidcontrol.app.appops.AppOpsService::class.java.name))
                .tag(if (forbidden == 0) org.androidcontrol.app.appops.AppOpsService::class.java.name else "appops-user-$forbidden")
                .daemon(true).processNameSuffix("appops").version(BuildConfig.VERSION_CODE), connection)
        }
        check(ready.await(15, TimeUnit.SECONDS) && privileged != null) { "Could not obtain administrator service for caller test" }
        val denied = runCatching { privileged!!.execute(org.json.JSONObject().put("action", "apps").put("user", forbidden).toString()) }
        check(denied.exceptionOrNull() is SecurityException) { "Borrowed service accepted secondary manager: $denied" }
    }

    private fun savePairingIdentity() {
        val identity = fingerprint()
        // The baseline uses asynchronous apply(); establish a durably saved
        // identity before killing its process to test the APK replacement.
        check(ShizukuSettings.getPreferences().edit().commit())
        check(testPreferences().edit().putString("publicFingerprint", identity)
            .putString("keyState", keyState()).commit())
    }

    private fun freshStore() = PreferenceAdbKeyStore(targetContext.createDeviceProtectedStorageContext()
        .getSharedPreferences("pairing_write_regression", Context.MODE_PRIVATE))

    private fun saveFreshIdentity() {
        val executor = Executors.newFixedThreadPool(4)
        val identity: String
        try {
            val identities = (1..8).map { executor.submit<String> { fingerprint(freshStore()) } }.map { it.get() }
            check(identities.toSet().size == 1) { "Concurrent callers created different pairing identities" }
            identity = identities.first()
        } finally {
            executor.shutdownNow()
        }
        check(testPreferences().edit().putString("freshFingerprint", identity).commit())
        // Do not flush the key preferences here: production must save before use.
    }

    private fun keyState(): String {
        val preferences = ShizukuSettings.getPreferences()
        val encrypted = preferences.getString("adbkey", null)
        val digest = encrypted?.let {
            MessageDigest.getInstance("SHA-256").digest(it.toByteArray())
                .joinToString("") { byte -> "%02x".format(byte) }
        }
        return "preferences=${preferences.javaClass.simpleName}; saved=${preferences.contains("adbkey")}; encryptedDigest=$digest"
    }

    private fun checkPairingIdentity() {
        val expected = testPreferences().getString("publicFingerprint", null)
            ?: error("Baseline identity was not saved")
        val executor = Executors.newFixedThreadPool(4)
        try {
            val identities = (1..8).map { executor.submit<String> { fingerprint() } }
            identities.forEach { check(it.get() == expected) {
                "ADB identity changed across APK update; before=${testPreferences().getString("keyState", null)}; after=${keyState()}"
            } }
        } finally {
            executor.shutdownNow()
        }
    }

    private fun checkKeyReadFailure() {
        var writes = 0
        val corruptStore = object : AdbKeyStore {
            override fun get() = byteArrayOf(1, 2, 3)
            override fun put(bytes: ByteArray) { writes++ }
        }
        var failed = false
        try { AdbKey(corruptStore, "test") } catch (_: IllegalStateException) { failed = true }
        check(failed && writes == 0) { "Unreadable ADB key was silently replaced" }
        checkPairingIdentity()
    }

    private fun checkKeyRecovery() {
        val preferences = ShizukuSettings.getPreferences()
        val encrypted = preferences.getString("adbkey", null)
        val oldFingerprint = fingerprint()
        check(preferences.edit().putInt("regression_sentinel", 42).commit())
        // Simulate the permanent error in this isolated emulator app's namespace.
        KeyStore.getInstance("AndroidKeyStore").apply {
            load(null)
            deleteEntry("_adbkey_encryption_key_")
        }
        check(runCatching { fingerprint() }.isFailure)
        check(preferences.getString("adbkey", null) == encrypted)

        startActivitySync(Intent(targetContext, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        val reply = Intent(targetContext, AdbPairingService::class.java)
            .setAction("reply").putExtra("paring_code", 1)
        RemoteInput.addResultsToIntent(arrayOf(RemoteInput.Builder("paring_code").build()), reply,
            Bundle().apply { putCharSequence("paring_code", "123456") })
        targetContext.startForegroundService(reply)
        val notifications = targetContext.getSystemService(NotificationManager::class.java)
        var failure: Notification? = null
        val deadline = SystemClock.uptimeMillis() + 10000
        while (SystemClock.uptimeMillis() < deadline) {
            failure = notifications.activeNotifications.firstOrNull {
                it.notification.extras.getCharSequence(Notification.EXTRA_TEXT)?.toString() ==
                    targetContext.getString(R.string.adb_error_key_store)
            }?.notification
            if (failure != null) break
            SystemClock.sleep(100)
        }
        check(failure != null) { "Key failure left pairing stuck on working notification" }
        check(failure!!.flags and Notification.FLAG_FOREGROUND_SERVICE == 0)
        check(failure!!.contentIntent != null) { "No route to pairing-key recovery" }
        check(preferences.getString("adbkey", null) == encrypted) { "Failure silently reset the pairing key" }

        // Only an explicit user-confirmed reset invokes this operation.
        AdbKey.resetPairing(preferences)
        check(!preferences.contains("adbkey"))
        check(preferences.getInt("regression_sentinel", 0) == 42)
        check(fingerprint() != oldFingerprint) { "Explicit reset did not create a usable new identity" }
    }

    private val fixturePackage = "org.androidcontrol.regression.target"
    private val otherPackage = "org.androidcontrol.regression.other"

    private fun shell(command: String): String = ParcelFileDescriptor.AutoCloseInputStream(
        uiAutomation.executeShellCommand(command)).bufferedReader().use { it.readText().trim() }

    private fun controlRecordExists(name: String): Boolean = shell("ls /data/local/tmp")
        .lineSequence().any { it.trim() == name }

    private fun openManager() {
        // NEW_TASK can reuse the current activity, so startActivitySync would
        // wait forever for an onCreate callback that Android will not send.
        runOnMainSync {
            targetContext.startActivity(Intent(targetContext, MainActivity::class.java)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        }
    }

    private fun checkpoint(message: String) {
        sendStatus(0, Bundle().apply { putString("checkpoint", message) })
    }

    private fun controlService(): IAndroidControlService {
        // A live raw binder can precede Shizuku's application-attach callback.
        // Wait for API readiness before attempting the service bind.
        val attached = CountDownLatch(1)
        val received = Shizuku.OnBinderReceivedListener { attached.countDown() }
        try {
            Shizuku.addBinderReceivedListenerSticky(received)
            openManager()
            val deadline = SystemClock.uptimeMillis() + 10000
            while (attached.count != 0L) {
                val remaining = deadline - SystemClock.uptimeMillis()
                check(remaining > 0) { "Shizuku application attach timed out" }
                if (attached.await(minOf(remaining, 100L), TimeUnit.MILLISECONDS)) break
                check(SystemClock.uptimeMillis() < deadline) { "Shizuku application attach timed out" }
                // The pinned API checks sticky readiness before adding its listener.
                // Re-register within the same deadline if attach crossed that gap.
                // Never retry bindUserService: it registers connection state first.
                Shizuku.removeBinderReceivedListener(received)
                Shizuku.addBinderReceivedListenerSticky(received)
            }
        } finally {
            Shizuku.removeBinderReceivedListener(received)
        }
        var service: IAndroidControlService? = null
        val ready = CountDownLatch(1)
        val connection = object : ServiceConnection {
            override fun onServiceConnected(name: ComponentName, binder: IBinder) {
                service = IAndroidControlService.Stub.asInterface(binder)
                ready.countDown()
            }
            override fun onServiceDisconnected(name: ComponentName) {}
        }
        // runOnMainSync does not move a main-thread exception to onStart's catch.
        // Return it to the instrumentation thread so normal failure dumps survive.
        var bindFailure: Throwable? = null
        runOnMainSync {
            try {
                Shizuku.bindUserService(Shizuku.UserServiceArgs(ComponentName(BuildConfig.APPLICATION_ID,
                    AndroidControlService::class.java.name)).daemon(true).processNameSuffix("android_control")
                    .debuggable(BuildConfig.DEBUG).version(BuildConfig.VERSION_CODE), connection)
            } catch (failure: Throwable) {
                bindFailure = failure
            }
        }
        bindFailure?.let { throw it }
        check(ready.await(15, TimeUnit.SECONDS)) { "Control service bind timed out" }
        return service!!
    }

    private fun selectTarget() {
        val service = controlService()
        check(runCatching { service.validateTargetPackage("bad;package") }.isFailure)
        check(runCatching { service.validateTargetPackage(BuildConfig.APPLICATION_ID) }.isFailure)
        check(runCatching { service.validateTargetPackage("org.androidcontrol.missing.app") }.isFailure)
        runOnMainSync { OrientationControlClient.connect() }
        val deadline = SystemClock.uptimeMillis() + 15000
        while (!OrientationControlClient.state.available && SystemClock.uptimeMillis() < deadline) SystemClock.sleep(100)
        val saved = CountDownLatch(1)
        var failure: String? = "No callback"
        OrientationControlClient.saveTargetPackage(otherPackage) { error -> failure = error; saved.countDown() }
        check(saved.await(10, TimeUnit.SECONDS))
        check(failure == null) { "Target selection failed: $failure" }
        check(PortraitTarget.get() == otherPackage)
    }

    private fun rotationSnapshot(): String = listOf(
        "wm user-rotation -d 0", "wm fixed-to-user-rotation -d 0",
        "wm get-ignore-orientation-request -d 0", "settings get system user_rotation"
    ).joinToString("\n") { shell(it) }

    private fun awaitUserRotation(mode: String, angle: Int) {
        awaitStableRotation("Test rotation baseline did not settle") {
            shell("wm user-rotation -d 0") == mode &&
                shell("settings get system user_rotation") == angle.toString()
        }
    }

    private fun awaitStableRotation(message: String, ready: () -> Boolean) {
        val deadline = SystemClock.uptimeMillis() + 10000
        var matchingSince = 0L
        while (SystemClock.uptimeMillis() < deadline) {
            val now = SystemClock.uptimeMillis()
            if (ready()) {
                if (matchingSince == 0L) matchingSince = now
                if (now - matchingSince >= 500) return
            } else matchingSince = 0L
            SystemClock.sleep(100)
        }
        error("$message: ${rotationSnapshot()}")
    }

    private fun lockTestRotation(angle: Int) {
        shell("wm user-rotation -d 0 lock")
        awaitStableRotation("Manual rotation baseline did not lock") {
            val mode = shell("wm user-rotation -d 0")
            Regex("lock [0-3]").matches(mode) &&
                shell("settings get system accelerometer_rotation") == "0" &&
                shell("settings get system user_rotation") == mode.last().toString()
        }
        var nextWrite = 0L
        awaitStableRotation("Manual rotation baseline did not retain its angle") {
            val ready = shell("wm user-rotation -d 0") == "lock $angle" &&
                shell("settings get system user_rotation") == angle.toString() &&
                shell("settings get system accelerometer_rotation") == "0"
            if (!ready && SystemClock.uptimeMillis() >= nextWrite) {
                // Android can asynchronously rewrite the angle when the lock
                // mode changes. Reapply only this test precondition; assertions
                // of the app's apply/restore behavior remain read-only.
                shell("wm user-rotation -d 0 lock $angle")
                nextWrite = SystemClock.uptimeMillis() + 1000
            }
            ready
        }
    }

    private fun checkSeparateControls() {
        // This phase runs in a fresh manager process after selection was saved.
        check(PortraitTarget.get() == otherPackage) { "Target selection did not survive a restart" }
        var service = controlService()
        check(service.isSystemPortraitSupported)
        shell("wm fixed-to-user-rotation -d 0 disabled")
        shell("wm set-ignore-orientation-request -d 0 false")
        // Establish the locked mode before changing its angle. Android writes
        // accelerometer mode and user angle separately, with asynchronous observers.
        lockTestRotation(1)
        val previous = rotationSnapshot()
        check(service.setForcePortrait(true))
        val forced = rotationSnapshot()
        check(service.hasSystemPortraitOverride())
        check(!controlRecordExists("androidcontrol-target-compat")) {
            "System-wide mode applied target compatibility flags"
        }
        checkpoint("system enabled; restarting daemon")
        // Remove the server's service record as well as the process. Binding
        // during asynchronous death cleanup can otherwise attach to a dead record.
        runOnMainSync {
            Shizuku.unbindUserService(Shizuku.UserServiceArgs(ComponentName(BuildConfig.APPLICATION_ID,
                AndroidControlService::class.java.name)), null, true)
        }
        val restartDeadline = SystemClock.uptimeMillis() + 5000
        while (service.asBinder().pingBinder() && SystemClock.uptimeMillis() < restartDeadline) SystemClock.sleep(100)
        check(!service.asBinder().pingBinder())
        service = controlService()
        check(service.hasSystemPortraitOverride() && service.isForcePortraitEnabled)
        checkpoint("snapshot retained after daemon restart; launching selected target")
        val activity = checkDisplay()
        check(rotationSnapshot() == forced) { "Target launch changed the system-wide override" }
        check(shell("cat /data/local/tmp/androidcontrol-portrait-target-package") == otherPackage)
        check(shell("run-as $otherPackage cat files/touches").contains("touch"))
        // Changing the next selection must not retarget this session's cleanup.
        PortraitTarget.save(fixturePackage)
        checkpoint("selected target received touch; closing session")
        closeDisplay(activity)
        check(rotationSnapshot() == forced) { "Target restoration disabled the global mode" }
        check(!controlRecordExists("androidcontrol-portrait-target-package"))
        check(shell("dumpsys activity activities").contains(otherPackage)) { "Back did not reopen the session's original target" }
        service.setForcePortrait(false)
        check(!service.hasSystemPortraitOverride())
        check(rotationSnapshot() == previous) { "Previous manual rotation policy was not restored; expected=$previous; actual=${rotationSnapshot()}" }
        checkpoint("manual rotation restored")
        // Also verify an automatically rotating display restores its remembered angle.
        shell("wm user-rotation -d 0 free")
        awaitUserRotation("free", 1)
        val automatic = rotationSnapshot()
        service.setForcePortrait(true)
        service.setForcePortrait(false)
        check(rotationSnapshot() == automatic) { "Automatic rotation was not restored; expected=$automatic; actual=${rotationSnapshot()}" }
        checkpoint("automatic rotation restored")
        // Upgrade from a pre-journal version must still offer an explicit way out.
        lockTestRotation(0)
        shell("wm fixed-to-user-rotation -d 0 enabled")
        shell("wm set-ignore-orientation-request -d 0 true")
        val forcedDeadline = SystemClock.uptimeMillis() + 5000
        while (!service.isForcePortraitEnabled && SystemClock.uptimeMillis() < forcedDeadline) SystemClock.sleep(100)
        check(service.isForcePortraitEnabled && !service.hasSystemPortraitOverride()) {
            "Pre-journal test setup did not establish portrait; state=${rotationSnapshot()}; " +
                "saved=${service.hasSystemPortraitOverride()}"
        }
        check(!service.toggleForcePortrait()) { "Existing pre-journal portrait policy could not be cleared" }
        check(!service.hasSystemPortraitOverride())
        check(shell("wm user-rotation -d 0") == "free") { "Cleared policy is not free: ${rotationSnapshot()}" }
        check(shell("wm fixed-to-user-rotation -d 0") == "default") { "Cleared fixed policy is not default: ${rotationSnapshot()}" }
    }

    private fun awaitState(message: String, ready: () -> Boolean) {
        val deadline = SystemClock.uptimeMillis() + 15000
        while (SystemClock.uptimeMillis() < deadline) {
            if (ready()) return
            SystemClock.sleep(250)
        }
        error(message)
    }

    private fun fixtureFile(name: String): String =
        shell("run-as ${fixturePackage} cat files/$name")

    private fun tapScene(activity: TargetPortraitDisplayActivity) {
        val field = activity.javaClass.getDeclaredField("surfaceView").apply { isAccessible = true }
        val point = IntArray(2)
        runOnMainSync {
            val surface = field.get(activity) as SurfaceView
            surface.getLocationOnScreen(point)
            point[0] += surface.width / 2
            point[1] += surface.height / 2
        }
        val now = SystemClock.uptimeMillis()
        val down = MotionEvent.obtain(now, now, MotionEvent.ACTION_DOWN, point[0].toFloat(), point[1].toFloat(), 0)
        val up = MotionEvent.obtain(now, now + 50, MotionEvent.ACTION_UP, point[0].toFloat(), point[1].toFloat(), 0)
        try { sendPointerSync(down); sendPointerSync(up) } finally { down.recycle(); up.recycle() }
    }

    private fun checkWebLinks() {
        PortraitTarget.save(fixturePackage)
        val server = java.net.ServerSocket(0, 8, java.net.InetAddress.getByName("127.0.0.1"))
        val serving = Thread {
            while (!server.isClosed) {
                try { server.accept().use { socket ->
                    socket.soTimeout = 3000
                    val reader = socket.getInputStream().bufferedReader()
                    val path = reader.readLine()?.split(' ')?.getOrNull(1) ?: "/"
                    while (!reader.readLine().isNullOrEmpty()) { }
                    val body = "<html><head><meta name='viewport' content='width=device-width, initial-scale=1'>" +
                        "<title>$path</title></head><body><h1>$path</h1>" +
                        "<a id='next' href='/two'>Next</a><br><br>" +
                        "<a id='popup' target='_blank' href='/popup'>Popup</a></body></html>"
                    val response = if (path == "/redirect") "HTTP/1.1 302 Found\r\nLocation: /one\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
                        else "HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\nContent-Length: ${body.toByteArray().size}\r\nConnection: close\r\n\r\n$body"
                    socket.getOutputStream().write(response.toByteArray())
                } } catch (_: java.io.IOException) { }
            }
        }.apply { isDaemon = true; start() }
        val activity = checkDisplay()
        val pid = shell("pidof ${fixturePackage}")
        val displayField = activity.javaClass.getDeclaredField("displayId").apply { isAccessible = true }
        val originalDisplay = displayField.getInt(activity)
        val panelField = activity.javaClass.getDeclaredField("webPanel").apply { isAccessible = true }
        fun page(): android.webkit.WebView? {
            fun find(view: View): android.webkit.WebView? {
                if (view.visibility != View.VISIBLE) return null
                if (view is android.webkit.WebView) return view
                if (view is android.view.ViewGroup) for (i in 0 until view.childCount) {
                    find(view.getChildAt(i))?.let { return it }
                }
                return null
            }
            var web: android.webkit.WebView? = null
            if (android.os.Looper.myLooper() == android.os.Looper.getMainLooper()) {
                web = (panelField.get(activity) as? View)?.let { find(it) }
            } else runOnMainSync { web = (panelField.get(activity) as? View)?.let { find(it) } }
            return web
        }
        fun url(): String? {
            var value: String? = null
            runOnMainSync { value = page()?.takeIf { it.progress == 100 }?.url }
            return value
        }
        fun script(js: String): String {
            val latch = CountDownLatch(1)
            var result = ""
            val web = checkNotNull(page())
            runOnMainSync { web.evaluateJavascript(js) { result = it; latch.countDown() } }
            check(latch.await(5, TimeUnit.SECONDS)) { "WebView script did not complete" }
            return result
        }
        fun tapLink(id: String) {
            // Chromium intentionally skips history entries without user activation.
            // Exercise an actual tap, not element.click() from injected JavaScript.
            val xy = script("(function(){var r=document.getElementById('$id').getBoundingClientRect();return [Math.round((r.x+r.width/2)*devicePixelRatio),Math.round((r.y+r.height/2)*devicePixelRatio)];})()")
                .removeSurrounding("[", "]").split(',').map { it.toInt() }
            val location = IntArray(2)
            runOnMainSync { page()!!.getLocationOnScreen(location) }
            shell("input -d 0 tap ${location[0] + xy[0]} ${location[1] + xy[1]}")
        }
        var passed = false
        try {
            for (newTask in listOf(true, false)) {
                shell("am broadcast -a org.androidcontrol.regression.WEB_LINK -p ${fixturePackage} --es url http://127.0.0.1:${server.localPort}/redirect --ez new_task $newTask")
                awaitState("Target web link did not open in the portrait WebView (newTask=$newTask)") {
                    url()?.endsWith("/one") == true
                }
                tapLink("next")
                awaitState("Web link escaped the embedded view") { url()?.endsWith("/two") == true }
                runOnMainSync { activity.onBackPressed() }
                awaitState("Web Back did not retain page history") { url()?.endsWith("/one") == true }
                if (newTask) {
                    script("document.body.dataset.survived='yes'")
                    shell("input keyevent KEYCODE_SLEEP")
                    SystemClock.sleep(700)
                    shell("input keyevent KEYCODE_WAKEUP")
                    shell("wm dismiss-keyguard")
                    awaitState("Web page did not regain focus after unlocking") {
                        shell("dumpsys window").lineSequence().any {
                            it.contains("mCurrentFocus=") && it.contains("TargetPortraitDisplayActivity")
                        }
                    }
                    check(script("document.body.dataset.survived") == "\"yes\"") { "Unlock recreated the web page" }
                    var inputReadySince = 0L
                    awaitState("Wake animation still blocks web input") {
                        val input = shell("dumpsys input")
                        val touchable = input.lineSequence().any { line ->
                            Regex("^\\s*\\d+: name=").containsMatchIn(line) &&
                                line.contains("TargetPortraitDisplayActivity") && line.contains("displayId=0,") &&
                                line.contains("touchableRegion=[") &&
                                listOf("NOT_VISIBLE", "NOT_TOUCHABLE", "NO_INPUT_CHANNEL").none { line.contains(it) }
                        }
                        val ready = touchable && !input.contains("ColorFade") &&
                            Regex("DispatchEnabled:\\s*(?:true|1)\\b").containsMatchIn(input) &&
                            Regex("DispatchFrozen:\\s*(?:false|0)\\b").containsMatchIn(input)
                        val now = SystemClock.uptimeMillis()
                        if (!ready) inputReadySince = 0L else if (inputReadySince == 0L) inputReadySince = now
                        ready && now - inputReadySince >= 500
                    }
                    // A real tap supplies the gesture needed for target=_blank.
                    tapLink("popup")
                    awaitState("New-window web link escaped the panel") { url()?.endsWith("/popup") == true }
                    runOnMainSync { activity.onBackPressed() }
                    awaitState("Closing web popup did not return to its parent") { url()?.endsWith("/one") == true }
                }
                val route = if (newTask) "NEW_TASK" else "SAME_TASK"
                fun traceWebReturn(stage: String) {
                    android.util.Log.i("PortraitWebReturnTest", "$route $originalDisplay $stage")
                }
                traceWebReturn("CLOSE")
                var returned = false
                try {
                    runOnMainSync { (panelField.get(activity) as org.androidcontrol.app.control.PortraitWebPanel).back() }
                    awaitState("Closing the web page did not restore the game's focus") {
                        fixtureFile("window-focus").trim() == "true" && panelField.get(activity) == null
                    }
                    check(!activity.isFinishing && displayField.getInt(activity) == originalDisplay)
                    check(shell("pidof ${fixturePackage}") == pid) { "Opening a link restarted the game" }
                    val before = fixtureFile("touches")
                    traceWebReturn("TAP")
                    tapScene(activity)
                    awaitState("Game input failed after returning from WebView") { fixtureFile("touches").length > before.length }
                    returned = true
                } finally {
                    traceWebReturn(if (returned) "FIRST_TAP_DELIVERED" else "CASE_FAILED")
                }
            }
            checkpoint("WebView kept redirects, history, popups and lock/unlock; both browser launch modes returned to the same live game")
            passed = true
        } finally {
            server.close()
            serving.join(1000)
            // On failure, preserve the live UI for onStart's screenshot/dumps.
            // Instrumentation finish subsequently kills the host and its session.
            if (passed) closeDisplay(activity)
        }
    }

    private fun checkExternalDialog() {
        PortraitTarget.save(fixturePackage)
        val activity = checkDisplay()
        val pid = shell("pidof ${fixturePackage}")
        shell("run-as ${fixturePackage} rm -f files/dialog-dismissed")
        shell("am broadcast -a org.androidcontrol.regression.DIALOG -p ${fixturePackage}")
        SystemClock.sleep(500)
        if (android.os.Build.VERSION.SDK_INT >= 35) {
            shell("input -d 0 keyevent KEYCODE_BACK")
        } else {
            // One global focus on older Android: exercise the always-visible
            // host Back button while the target retains rendering focus.
            val point = IntArray(2)
            runOnMainSync {
                fun find(view: View): android.widget.Button? {
                    if (view is android.widget.Button && view.text == targetContext.getString(R.string.target_portrait_back)) return view
                    if (view is android.view.ViewGroup) for (i in 0 until view.childCount) {
                        find(view.getChildAt(i))?.let { return it }
                    }
                    return null
                }
                val button = checkNotNull(find(activity.window.decorView))
                button.getLocationOnScreen(point)
                point[0] += button.width / 2
                point[1] += button.height / 2
            }
            shell("input -d 0 tap ${point[0]} ${point[1]}")
        }
        awaitState("Back did not dismiss the target's own dialog") { fixtureFile("dialog-dismissed").contains("dismissed") }
        check(!activity.isFinishing) { "Back closed the portrait host while dismissing a dialog" }
        shell("run-as ${fixturePackage} rm -f files/checkout-returned")
        shell("run-as org.androidcontrol.regression.checkout rm -f files/ready")
        shell("am broadcast -a org.androidcontrol.regression.CHECKOUT -p ${fixturePackage}")
        awaitState("External dialog did not reach the native display with its button visible") {
            val ready = shell("run-as org.androidcontrol.regression.checkout cat files/ready")
            ready.contains("display=0;") && ready.contains("buttonVisible=true")
        }
        awaitState("Portrait host remained over the native transaction screen") { activity.isFinishing }
        // Accept one fresh geometry generation after rotation/layout has settled.
        // The retained tuple, rather than a later unchecked read, owns the tap.
        val readiness = CheckoutReadiness()
        var tapSnapshot: CheckoutReadySnapshot? = null
        var tapInput: CheckoutInputState? = null
        var lastReadinessEvidence = "no sample"
        try {
            awaitState("Native transaction window did not finish its display transition") {
                val sample = CheckoutReadySnapshot.parse(shell("run-as org.androidcontrol.regression.checkout cat files/ready"))
                val inputDump = shell("dumpsys input")
                val input = CheckoutInputState.parse(inputDump)
                lastReadinessEvidence = "${sample?.evidence() ?: "ready-parse-failed"};${CheckoutInputState.numericEvidence(inputDump)}"
                readiness.observe(sample, input, SystemClock.uptimeMillis()).also { accepted ->
                    if (accepted) { tapSnapshot = sample; tapInput = input }
                }
            }
        } finally {
            if (tapSnapshot == null) checkpoint("checkout-readiness-last: $lastReadinessEvidence")
        }
        checkpoint("secure external dialog and its bottom button are visible on the phone display")
        // Exercise the actual bottom control instead of invoking host Back, which
        // must not own/destroy this external activity or its result callback.
        val ready = checkNotNull(tapSnapshot)
        checkpoint("checkout-tap-ready: $lastReadinessEvidence;${checkNotNull(tapInput).evidence()}")
        val x = ready.x
        val y = ready.y
        shell("input -d 0 tap $x $y")
        awaitState("Dismissing the external dialog did not return its result to the target") {
            fixtureFile("checkout-returned").contains("returned")
        }
        check(shell("pidof ${fixturePackage}") == pid) { "Native handoff restarted the game process" }
        val before = fixtureFile("touches")
        awaitState("Returned game did not finish its display transition") {
            fixtureFile("window-focus").trim() == "true" &&
                Regex("DispatchFrozen:\\s*(?:false|0)\\b").containsMatchIn(shell("dumpsys input"))
        }
        val screenshot = uiAutomation.takeScreenshot()
        val width = screenshot.width
        val height = screenshot.height
        screenshot.recycle()
        shell("input -d 0 tap ${width / 2} ${height / 2}")
        awaitState("Target no longer receives input after dialog dismissal") { fixtureFile("touches").length > before.length }
        check(!controlRecordExists("androidcontrol-portrait-target-package"))
        check(!controlRecordExists("androidcontrol-portrait-native-handoff"))
    }

    private fun checkInterruptedHandoff() {
        PortraitTarget.save(fixturePackage)
        val service = controlService()
        val activity = checkDisplay()
        val id = activity.javaClass.getDeclaredField("displayId").apply { isAccessible = true }.getInt(activity)
        val pid = shell("pidof ${fixturePackage}")
        check(pid.isNotEmpty())
        // Fault injection: a handoff record that cannot be read must fail closed,
        // retaining the live process even when the host is then closed.
        shell("cp /proc/version /data/local/tmp/androidcontrol-portrait-native-handoff")
        check(controlRecordExists("androidcontrol-portrait-native-handoff")) { "Fault injection failed" }
        try {
            check(runCatching { service.stopTargetPortraitDisplay(id, false) }.isFailure) {
                "Invalid handoff did not report restoration failure"
            }
            runOnMainSync { activity.finish() }
            SystemClock.sleep(1500)
            check(shell("pidof ${fixturePackage}") == pid) {
                "Interrupted handoff cleanup killed the preserved game"
            }
            check(controlRecordExists("androidcontrol-portrait-native-handoff")) {
                "Interrupted handoff discarded its retry record"
            }
        } finally {
            // Remove only this test's injected record. The next fixture launch
            // owns normal restoration of the remaining target/task journal.
            shell("rm /data/local/tmp/androidcontrol-portrait-native-handoff")
        }
    }

    private fun checkLockUnlock() {
        PortraitTarget.save(fixturePackage)
        val activity = checkDisplay()
        val before = fixtureFile("frame").trim().toLong()
        shell("input keyevent KEYCODE_SLEEP")
        SystemClock.sleep(700)
        shell("input keyevent KEYCODE_WAKEUP")
        shell("wm dismiss-keyguard")
        awaitState("Target did not resume after unlocking") {
            (fixtureFile("frame").trim().toLongOrNull() ?: 0) > before + 700
        }
        val field = activity.javaClass.getDeclaredField("surfaceView").apply { isAccessible = true }
        val sample = IntArray(2)
        awaitState("Portrait surface was not reattached after unlocking") {
            var valid = false
            runOnMainSync {
                val surface = field.get(activity) as SurfaceView
                valid = surface.holder.surface.isValid
                surface.getLocationOnScreen(sample)
                sample[0] += surface.width / 4
                sample[1] += surface.height / 4
            }
            valid
        }
        awaitState("Target host is blank or obscured after unlocking") {
            val screenshot = uiAutomation.takeScreenshot()
            try { screenshot.getPixel(sample[0], sample[1]) == 0xff164f37.toInt() }
            finally { screenshot.recycle() }
        }
        val touches = fixtureFile("touches")
        tapScene(activity)
        awaitState("Target input froze after unlocking") { fixtureFile("touches").length > touches.length }
        awaitState("Target lost rendering focus after unlocking") { fixtureFile("window-focus").trim() == "true" }
        val home = shell("cmd package resolve-activity --brief -a android.intent.action.MAIN -c android.intent.category.HOME")
            .lineSequence().last { it.contains('/') }.substringBefore('/')
        // System navigation on the physical phone supplies display 0. An
        // unspecified CLI display routes Home to the focused virtual display on 13.
        shell("input -d 0 keyevent KEYCODE_HOME")
        awaitState("Home cannot leave the portrait host after unlocking") {
            shell("dumpsys window").lineSequence().any { it.contains("mCurrentFocus=") && it.contains("$home/") }
        }
        checkpoint("lock/unlock restored frames and input; Home remained usable")
        // Cleanup through the retained host instance, without waiting for another Activity onCreate.
        closeDisplay(activity)
    }

    private fun checkBuiltInTerminal(expectedUid: Int) {
        // The home entries must lead to different explicit activities; tapping the
        // built-in entry never invokes the file picker or an external terminal.
        val opened = mutableListOf<String?>()
        val context = object : ContextThemeWrapper(targetContext, R.style.AppTheme) {
            override fun startActivity(intent: Intent) { opened.add(intent.component?.className) }
        }
        runOnMainSync {
            val inflater = LayoutInflater.from(context)
            for (builtIn in listOf(true, false)) {
                val outer = HomeItemContainerBinding.inflate(inflater, null, false)
                val inner = HomeTerminalBinding.inflate(inflater, outer.root, true)
                TerminalViewHolder(inner, outer.root, builtIn)
                check(outer.root.performClick())
            }
        }
        check(opened == listOf(BuiltInShellActivity::class.java.name, ShellTutorialActivity::class.java.name))

        // Wait for the real installed service, not a prepared rish file or fixture.
        openManager()
        val attachDeadline = SystemClock.uptimeMillis() + 10_000
        while (!Shizuku.pingBinder() || runCatching { Shizuku.getUid() }.getOrDefault(-1) != expectedUid) {
            check(SystemClock.uptimeMillis() < attachDeadline) { "Terminal backend did not attach (UID $expectedUid)" }
            SystemClock.sleep(100)
        }
        val activity = startActivitySync(Intent(targetContext, BuiltInShellActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        fun await(message: String, predicate: () -> Boolean) {
            val deadline = SystemClock.uptimeMillis() + 12_000
            while (true) {
                var satisfied = false
                runOnMainSync { satisfied = predicate() }
                if (satisfied) return
                check(SystemClock.uptimeMillis() < deadline) { message }
                SystemClock.sleep(80)
            }
        }
        fun enabled() = activity.findViewById<View>(R.id.shell_send).isEnabled
        fun transcript() = activity.findViewById<TextView>(R.id.shell_output).text.toString()
        fun command(line: String) = runOnMainSync {
            activity.findViewById<EditText>(R.id.shell_command).setText(line)
            check(activity.findViewById<View>(R.id.shell_send).performClick())
        }
        try {
            await("First open needs no follow-up setup", ::enabled)
            command("id -u; cd /system; terminal_check=retained")
            await("Shell did not run under the selected UID") {
                transcript().lineSequence().any { it.trim() == expectedUid.toString() }
            }
            command("pwd; printf '%s\\n' \"\$terminal_check\"; printf 'stderr-✓\\n' >&2")
            await("The same shell must retain cwd/variables and show UTF-8 stderr") {
                val lines = transcript().lineSequence().map(String::trim).toList()
                listOf("/system", "retained", "stderr-✓").all(lines::contains)
            }
            // A normal foreground child is NOT an exec replacement for the shell.
            val probeName = "androidcontrol-terminal-observer-$expectedUid"
            val probe = "/data/local/tmp/$probeName"
            shell("rm -f $probe")
            check(!controlRecordExists(probeName)) { "Observer marker already existed" }
            // UiAutomation executes one program with arguments; it does not
            // evaluate shell operators. Prove the plain directory read detects
            // a marker written through this actual terminal/selected backend.
            command("touch $probe; echo observer-probe-done")
            await("Observer positive control did not finish") {
                transcript().lineSequence().any { it.trim() == "observer-probe-done" }
            }
            check(controlRecordExists(probeName)) { "Device observer could not see the terminal's marker" }
            shell("rm -f $probe")
            check(!controlRecordExists(probeName)) { "Device observer did not see probe removal" }
            val markerName = "androidcontrol-terminal-fork-$expectedUid"
            val marker = "/data/local/tmp/$markerName"
            shell("rm -f $marker")
            check(!controlRecordExists(markerName)) { "End-session marker already existed" }
            command("sh -c 'echo started-forked-command; sleep 4; echo leaked > $marker; sleep 30'")
            await("The forked command did not start") {
                transcript().lineSequence().any { it.trim() == "started-forked-command" }
            }
            runOnMainSync { check(activity.findViewById<View>(R.id.shell_session_action).performClick()) }
            await("End must confirm shutdown, not merely disable input") {
                !enabled() && activity.findViewById<TextView>(R.id.shell_status).text.toString() ==
                    targetContext.getString(R.string.built_in_shell_ended)
            }
            SystemClock.sleep(4600)
            check(!controlRecordExists(markerName)) {
                "A normal forked privileged command survived End session"
            }
            runOnMainSync { check(activity.findViewById<View>(R.id.shell_session_action).performClick()) }
            await("New session did not reopen") { enabled() }
            command("pwd; exit")
            await("New shell should use its default directory and report EOF on exit") {
                !enabled() && transcript().lineSequence().any { it.trim() == "/data/local/tmp" }
            }

            // Force actual back-pressure by filling pipes while a foreground
            // child keeps the shell from reading. Then leave using Finish/Back.
            runOnMainSync { check(activity.findViewById<View>(R.id.shell_session_action).performClick()) }
            await("Could not reopen for back-pressure test") { enabled() }
            val exitMarkerName = "androidcontrol-terminal-dismiss-$expectedUid"
            val exitMarker = "/data/local/tmp/$exitMarkerName"
            val releaseName = "androidcontrol-terminal-release-$expectedUid"
            val release = "/data/local/tmp/$releaseName"
            shell("rm -f $exitMarker $release")
            check(!controlRecordExists(exitMarkerName) && !controlRecordExists(releaseName)) {
                "Dismissal marker or release gate already existed"
            }
            // Keep the foreground child from reading input until the observer
            // releases it, independently of how quickly this emulator fills pipes.
            // The finite loop also bounds a failed fixture that never releases it.
            command("sh -c 'echo ready-to-fill-pipe; n=0; while [ \$n -lt 40 ]; do if [ -e $release ]; then echo leaked > $exitMarker; exit; fi; n=\$((n+1)); sleep 1; done'")
            await("Blocking command did not start") {
                transcript().lineSequence().any { it.trim() == "ready-to-fill-pipe" }
            }
            val filler = "#" + "x".repeat(4078)
            var saturated = false
            val fillDeadline = SystemClock.uptimeMillis() + 12_000
            var accepted = 0
            while (!saturated && SystemClock.uptimeMillis() < fillDeadline) {
                runOnMainSync {
                    val field = activity.findViewById<EditText>(R.id.shell_command)
                    field.setText(filler)
                    activity.findViewById<View>(R.id.shell_send).performClick()
                    if (field.text.isEmpty()) accepted++
                    saturated = field.error != null && accepted >= 16
                }
                // Let the worker drain to the occupied backend between writes.
                SystemClock.sleep(22)
            }
            check(saturated) { "Could not fill the input path while the shell was occupied (accepted $accepted)" }
            runOnMainSync { activity.finish() }
            await("Terminal Activity did not finish") { activity.isDestroyed }
            // Allow the service's bounded shutdown time before offering the
            // child its opportunity to write; it must already be gone.
            SystemClock.sleep(3_200)
            shell("touch $release")
            check(controlRecordExists(releaseName)) { "Could not release the dismissal-test gate" }
            try {
                SystemClock.sleep(2_200)
                check(!controlRecordExists(exitMarkerName)) {
                    "A command with backed-up input survived closing the terminal screen"
                }
            } finally {
                shell("rm -f $release $exitMarker")
            }
        } finally {
            runOnMainSync { activity.finish() }
        }
    }

    private fun checkAdbSettingsShortcut() {
        // Exercise the production home-card view holder and its actual button
        // callback. Android's background-activity restrictions make launching
        // the full home task from a headless instrumentation phase unreliable.
        // A recording themed Context verifies the requested system destination
        // without granting/toggling ADB or depending on OEM Settings UI.
        fun click(denyDeveloperOptions: Boolean): List<String?> {
            val actions = mutableListOf<String?>()
            val recordingContext = object : ContextThemeWrapper(targetContext, R.style.AppTheme) {
                override fun startActivity(intent: Intent) {
                    actions.add(intent.action)
                    if (denyDeveloperOptions &&
                        intent.action == Settings.ACTION_APPLICATION_DEVELOPMENT_SETTINGS) {
                        throw ActivityNotFoundException("Developer options unavailable in test")
                    }
                }
            }
            runOnMainSync {
                val inflater = LayoutInflater.from(recordingContext)
                val outer = HomeItemContainerBinding.inflate(inflater, null, false)
                val inner = HomeServerStatusBinding.inflate(inflater, outer.root, true)
                ServerStatusViewHolder(inner, outer.root)
                check(inner.openAdbSettings.visibility == View.VISIBLE) {
                    "ADB settings button missing from the home status card"
                }
                check(inner.openAdbSettings.performClick()) {
                    "ADB settings shortcut was not clickable"
                }
            }
            return actions
        }

        check(click(false) == listOf(Settings.ACTION_APPLICATION_DEVELOPMENT_SETTINGS)) {
            "ADB settings did not open Developer options"
        }
        check(click(true) == listOf(
            Settings.ACTION_APPLICATION_DEVELOPMENT_SETTINGS,
            Settings.ACTION_SETTINGS
        )) { "Missing Developer options did not fall back to system settings" }
    }

    private fun checkPortraitToolbar(activity: TargetPortraitDisplayActivity) {
        val controls = activity.findViewById<View>(R.id.target_portrait_controls_bar)
        val hide = activity.findViewById<View>(R.id.target_portrait_hide_controls)
        val show = activity.findViewById<View>(R.id.target_portrait_show_controls)
        val surface = activity.javaClass.getDeclaredField("surfaceView").apply { isAccessible = true }
            .get(activity) as SurfaceView
        val ready = activity.javaClass.getDeclaredField("surfaceReady").apply { isAccessible = true }
        val pid = shell("pidof $fixturePackage")
        var originalHeight = 0

        var collapsedAt = 0L
        runOnMainSync {
            check(controls.visibility == View.VISIBLE && show.visibility == View.GONE)
            originalHeight = surface.height
            check(originalHeight > 0)
            collapsedAt = SystemClock.uptimeMillis()
            hide.performClick()
            check(controls.visibility == View.GONE && show.visibility == View.VISIBLE &&
                show.alpha == 1f && show.isClickable)
        }
        awaitState("Collapsing the toolbar did not release display space and reattach the surface") {
            var expanded = false
            runOnMainSync {
                expanded = surface.height > originalHeight && surface.holder.surface.isValid &&
                    ready.getBoolean(activity)
            }
            expanded
        }
        val beforeHiddenTap = fixtureFile("touches")
        tapScene(activity)
        awaitState("Target stopped receiving touches with controls hidden") {
            fixtureFile("touches").length > beforeHiddenTap.length
        }

        // The handle is fully opaque at first and becomes precisely transparent
        // after five seconds, without changing visibility or hit-testing.
        val earlyRemaining = collapsedAt + 3_000L - SystemClock.uptimeMillis()
        if (earlyRemaining > 0) SystemClock.sleep(earlyRemaining)
        runOnMainSync {
            if (SystemClock.uptimeMillis() < collapsedAt + 4_000L) {
                check(show.alpha == 1f) { "Restore handle became transparent before timeout" }
            }
        }
        awaitState("Restore handle did not become fully transparent") {
            var transparent = false
            runOnMainSync {
                transparent = show.visibility == View.VISIBLE && show.alpha == 0f && show.isClickable
            }
            transparent
        }
        check(SystemClock.uptimeMillis() - collapsedAt >= 5_000L) {
            "Restore handle disappeared before five seconds"
        }
        // Exercise the real invisible touch area, not performClick(), to ensure
        // its transparent rendering does not make the toolbar inaccessible.
        val point = IntArray(2)
        runOnMainSync {
            show.getLocationOnScreen(point)
            point[0] += show.width / 2
            point[1] += show.height / 2
        }
        shell("input -d 0 tap ${point[0]} ${point[1]}")
        awaitState("Transparent handle did not restore the controls when tapped") {
            var restored = false
            runOnMainSync {
                restored = controls.visibility == View.VISIBLE && show.visibility == View.GONE &&
                    show.alpha == 1f
            }
            restored
        }
        awaitState("Restoring the toolbar did not restore display geometry") {
            var restored = false
            runOnMainSync {
                restored = surface.height == originalHeight && surface.holder.surface.isValid &&
                    ready.getBoolean(activity)
            }
            restored
        }
        val beforeRestoredTap = fixtureFile("touches")
        tapScene(activity)
        awaitState("Target stopped receiving touches after controls returned") {
            fixtureFile("touches").length > beforeRestoredTap.length
        }
        check(shell("pidof $fixturePackage") == pid) { "Toolbar toggle restarted the target app" }
        check(!activity.isFinishing) { "Toolbar toggle ended the portrait session" }
    }

    private fun closeDisplay(activity: TargetPortraitDisplayActivity) {
        runOnMainSync {
            activity.javaClass.getDeclaredMethod("stopAndFinish").apply { isAccessible = true }.invoke(activity)
        }
        val deadline = SystemClock.uptimeMillis() + 30000
        while (!activity.isFinishing && SystemClock.uptimeMillis() < deadline) SystemClock.sleep(100)
        check(activity.isFinishing) { "Target session did not finish restoration" }
        awaitState("Target cleanup did not finish") {
            !controlRecordExists("androidcontrol-portrait-target-package")
        }
    }

    private fun checkDisplay(): TargetPortraitDisplayActivity {
        openManager()
        val binderDeadline = SystemClock.uptimeMillis() + 10000
        while (!Shizuku.pingBinder() && SystemClock.uptimeMillis() < binderDeadline) {
            SystemClock.sleep(100)
        }
        check(Shizuku.pingBinder()) { "Test server did not connect to the manager" }
        val activity = startActivitySync(Intent(targetContext, TargetPortraitDisplayActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) as TargetPortraitDisplayActivity
        val launchedField = activity.javaClass.getDeclaredField("launched").apply { isAccessible = true }
        val statusField = activity.javaClass.getDeclaredField("statusView").apply { isAccessible = true }
        var launched = false
        var status = ""
        val deadline = SystemClock.uptimeMillis() + 30000
        while (SystemClock.uptimeMillis() < deadline) {
            runOnMainSync {
                launched = launchedField.getBoolean(activity)
                status = (statusField.get(activity) as TextView).text.toString()
            }
            if (launched) break
            SystemClock.sleep(250)
        }
        check(launched) { "Portrait host stopped launch: $status" }
        // Covers the reported delayed obstruction and at least two monitor ticks.
        SystemClock.sleep(5000)
        var width = 0
        var height = 0
        runOnMainSync {
            check(launchedField.getBoolean(activity)) { "Launch was revoked after appearing" }
            check((statusField.get(activity) as TextView).visibility != View.VISIBLE) {
                "Technical status is covering the game"
            }
            width = activity.window.decorView.width
            height = activity.window.decorView.height
        }
        check(width > 0 && height > width)
        val time = SystemClock.uptimeMillis()
        val down = MotionEvent.obtain(time, time, MotionEvent.ACTION_DOWN, width / 2f, height / 2f, 0)
        val up = MotionEvent.obtain(time, time + 50, MotionEvent.ACTION_UP, width / 2f, height / 2f, 0)
        try { sendPointerSync(down); sendPointerSync(up) } finally { down.recycle(); up.recycle() }
        SystemClock.sleep(500)
        // The shell harness checks the fixture's persistent touch counter before cleanup.
        return activity
    }
}
