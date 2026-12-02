package org.androidcontrol.app.shell;

import android.os.IBinder;
import android.os.ParcelFileDescriptor;

interface IBuiltInShell {
    void destroy() = 16777114;
    void openSession(IBinder owner, in ParcelFileDescriptor shellInput, in ParcelFileDescriptor shellOutput) = 1;
}
