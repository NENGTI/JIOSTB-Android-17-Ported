package com.jhsc200.bootfix;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

public class BootReceiver extends BroadcastReceiver {
    @Override public void onReceive(Context c, Intent i) {
        final PendingResult pr = goAsync();
        new Thread(() -> { try { Fix.run(false); } finally { pr.finish(); } }, "bootfix").start();
    }
}
