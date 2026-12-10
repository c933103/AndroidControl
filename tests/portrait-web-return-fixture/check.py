#!/usr/bin/env python3
"""Exercise the actual service transitions using a controlled input dispatcher."""
from argparse import ArgumentParser
from pathlib import Path
import subprocess
import tempfile

parser = ArgumentParser()
parser.add_argument('--lib', type=Path, required=True)
lib = parser.parse_args().lib.resolve()
stdlib = lib / 'kotlin-stdlib-2.0.21.jar'
root = Path(__file__).resolve().parents[2]
prod = root / 'manager/src/main/java/org/androidcontrol/app/control'
service = (prod/'AndroidControlService.kt').read_text()
readiness = service[service.index('    private fun portraitSessionStateLocked('):
                    service.index('    override fun sendTargetBack(')]
visibility = service[service.index('    override fun setTargetBrowserVisible('):
                     service.index('    override fun handoffTargetToPhone(')]
methods = (readiness + visibility).replace('    override fun ', '    fun ')
template = Path(__file__).with_name('harness.kt').read_text()
host_src = (prod/'TargetPortraitDisplayActivity.kt').read_text()
host_methods = (host_src[host_src.index('    private fun closeWebLink('):
                         host_src.index('    private fun handoffToPhone(')]
                + host_src[host_src.index('    private fun scheduleSessionPoll('):
                           host_src.index('    private fun showFailure(')])
host_template = Path(__file__).with_name('ui.kt').read_text()

with tempfile.TemporaryDirectory() as work:
    path = Path(work)
    classes = path/'classes'
    classes.mkdir()
    subprocess.run(['javac', '-d', str(classes), str(prod/'PortraitWebInputReadiness.java')], check=True)
    (path/'Harness.kt').write_text(template.replace('    /* ACTUAL_SERVICE_METHODS */', methods))
    (path/'Ui.kt').write_text(host_template.replace('    /* ACTUAL_HOST_METHODS */', host_methods))
    (path/'InputMethod.kt').write_text('package android.view.inputmethod\n'
                                     'class InputMethodManager { fun hideSoftInputFromWindow(token: Any, flags: Int) = Unit }')
    (path/'View.kt').write_text('package android.view\nopen class View { var visibility=0; '
                               'fun requestApplyInsets()=Unit; companion object { const val VISIBLE=0; '
                               'const val INVISIBLE=4; const val GONE=8 } }')

    (path/'Binder.kt').write_text('package android.os\ninterface IBinder\n'
                                  'object Build { object VERSION { var SDK_INT = 33 } }')
    (path/'BuildConfig.kt').write_text('package org.androidcontrol.app\n'
                                       'object BuildConfig { const val APPLICATION_ID = "org.androidcontrol.app" }')
    jar = path/'test.jar'
    subprocess.run(['java', '-cp', str(lib/'*'), 'org.jetbrains.kotlin.cli.jvm.K2JVMCompiler',
                    '-no-stdlib', '-no-reflect', '-classpath', f'{stdlib}:{classes}',
                    '-d', str(jar), *map(str,path.glob('*.kt'))], check=True)
    subprocess.run(['java', '-cp', f'{jar}:{stdlib}:{classes}',
                    'org.androidcontrol.app.control.HarnessKt'], check=True)
